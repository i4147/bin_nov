#!/data/data/com.termux/files/usr/bin/env python
"""Convert .zsh files to .sh files.

By default, the script previews conversions without writing files. With --apply,
it converts only files containing fewer than --max-lines lines (default: 5).
Use --max-lines 0 to disable the line-count limit.
"""

from __future__ import annotations
import argparse
import codecs
from dataclasses import dataclass
import difflib
import multiprocessing as mp
import os
from pathlib import Path
import re
import shutil
import sys
from typing import Callable, Sequence


NEW_SHEBANG: str = "#!/data/data/com.termux/files/usr/bin/bash"
SKIP_DIRS: set[str] = {".git", ".venv", "node_modules"}
SUFFIX_IN: str = ".zsh"
SUFFIX_OUT: str = ".sh"

SHEBANG_RE = re.compile(
    r"^#!\s*(?:\S*/)?(?:env\s+(?:-\S+\s+)*)?zsh"
    r"(?=setopt|unsetopt|\s|$)(?P<rest>.*)$"
)
OPT_RE = re.compile(r"^\s*(?:un)?setopt(?=\s|$)")
HEREDOC_RE = re.compile(r"<<(-?)\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")
BLOCK_OPEN_RE = re.compile(r"(?:\b(?:then|do|else|in)|\{|\()\s*$")
BLOCK_CLOSE_RE = re.compile(r"^\s*(?:fi|done|esac|\}|\)|elif\b|else\b|;;)")

RED, GREEN, CYAN, BOLD, RESET = "\033[31m", "\033[32m", "\033[36m", "\033[1m", "\033[0m"

# Initialized separately in each worker process.
_GATE: tuple[object, object] | None = None


@dataclass
class Result:
    src: Path
    status: str  # "ok", "skipped", or "error"
    message: str = ""
    new_text: str | None = None
    diff: str = ""
    input_lines: int = 0


def _load_parsers() -> tuple[object, object] | None:
    """Load tree-sitter parsers when the optional bindings are installed."""
    try:
        from tree_sitter import Language, Parser
        import tree_sitter_bash
        import tree_sitter_zsh
    except ImportError:
        return None

    return (
        Parser(Language(tree_sitter_zsh.language())),
        Parser(Language(tree_sitter_bash.language())),
    )


def _error_lines(parser: object, data: bytes) -> list[int]:
    """Return 1-based line numbers containing ERROR or MISSING nodes."""
    tree = parser.parse(data)  # type: ignore[attr-defined]
    lines: list[int] = []
    stack = [tree.root_node]

    while stack:
        node = stack.pop()
        if node.type == "ERROR" or node.is_missing:
            lines.append(node.start_point[0] + 1)
        stack.extend(node.children)

    return lines


def _syntax_gate(original: str, converted: str) -> str | None:
    """Return an error if conversion increases parser-reported syntax errors."""
    if _GATE is None:
        return None

    zsh_parser, bash_parser = _GATE
    before = _error_lines(zsh_parser, original.encode("utf-8"))
    after = _error_lines(bash_parser, converted.encode("utf-8"))

    if len(after) > len(before):
        return f"syntax check failed: {len(after)} error(s) after vs {len(before)} before, first at lines {after[:5]}"
    return None


def _init_worker(use_gate: bool) -> None:
    global _GATE
    _GATE = _load_parsers() if use_gate else None


def _decode(data: bytes) -> str:
    """Decode supported text encodings; reject binary and invalid UTF-8 files."""
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16")
    if data.startswith(codecs.BOM_UTF8):
        return data.decode("utf-8-sig")
    if b"\x00" in data:
        raise ValueError("binary file")
    return data.decode("utf-8")


def _previous_significant(lines: list[str]) -> str:
    for line in reversed(lines):
        text = line.strip()
        if text and not text.startswith("#"):
            return text
    return ""


def _next_significant(lines: list[str], start: int) -> str:
    for line in lines[start:]:
        text = line.strip()
        if text and not text.startswith("#"):
            return text
    return ""


def convert(text: str) -> str:
    """Convert basic zsh script conventions while preserving other lines."""
    lines = text.splitlines(keepends=True)
    if not lines:
        return NEW_SHEBANG + "\n"

    eol = "\r\n" if lines[0].endswith("\r\n") else "\n"
    out: list[str] = []

    first = lines[0].rstrip("\r\n")
    shebang_match = SHEBANG_RE.match(first) if first.startswith("#!") else None

    if shebang_match:
        # Existing zsh flags and merged setopt text are not retained.
        out.append(NEW_SHEBANG + eol)
        i = 1
    elif first.startswith("#!"):
        out.append(lines[0])
        i = 1
    else:
        out.append(NEW_SHEBANG + eol)
        i = 0

    heredoc_end: str | None = None
    heredoc_strip = False

    while i < len(lines):
        raw = lines[i]
        body = raw.rstrip("\r\n")

        if heredoc_end is not None:
            out.append(raw)
            candidate = body.lstrip("\t") if heredoc_strip else body
            if candidate == heredoc_end:
                heredoc_end = None
            i += 1
            continue

        if OPT_RE.match(body):
            # Consume backslash-continued setopt/unsetopt statements.
            j = i
            while j + 1 < len(lines) and lines[j].rstrip("\r\n").endswith("\\"):
                j += 1

            previous = _previous_significant(out)
            following = _next_significant(lines, j + 1)
            needs_placeholder = bool(
                (previous and BLOCK_OPEN_RE.search(previous)) or (following and BLOCK_CLOSE_RE.match(following))
            )

            if needs_placeholder:
                indent = re.match(r"\s*", body)
                out.append(f"{indent.group(0) if indent else ''}:{eol}")

            i = j + 1
            continue

        heredoc_match = HEREDOC_RE.search(body)
        if heredoc_match:
            heredoc_strip = heredoc_match.group(1) == "-"
            heredoc_end = heredoc_match.group(3)

        out.append(raw)
        i += 1

    return "".join(out)


def _colorize(line: str, use_color: bool) -> str:
    if not use_color:
        return line
    if line.startswith(("+++", "---")):
        return f"{BOLD}{line}{RESET}"
    if line.startswith("@@"):
        return f"{CYAN}{line}{RESET}"
    if line.startswith("+"):
        return f"{GREEN}{line}{RESET}"
    if line.startswith("-"):
        return f"{RED}{line}{RESET}"
    return line


def process_file(src: Path) -> Result:
    """Read, convert, and validate one file without writing anything."""
    try:
        if src.is_symlink():
            return Result(src, "skipped", "symlink")

        dst = src.with_suffix(SUFFIX_OUT)
        if dst.exists():
            return Result(src, "skipped", f"{dst.name} already exists")

        if any(entry.name.lower() == dst.name.lower() for entry in os.scandir(src.parent)):
            return Result(src, "skipped", "name clashes with an existing file")

        original = _decode(src.read_bytes())
        converted = convert(original)
        input_lines = len(original.splitlines())

        problem = _syntax_gate(original, converted)
        if problem:
            return Result(src, "error", problem, input_lines=input_lines)

        diff = "".join(
            difflib.unified_diff(
                original.splitlines(keepends=True),
                converted.splitlines(keepends=True),
                fromfile=str(src),
                tofile=str(dst),
            )
        )

        return Result(
            src,
            "ok",
            new_text=converted,
            diff=diff,
            input_lines=input_lines,
        )

    except ValueError as exc:
        return Result(src, "skipped", str(exc))
    except OSError as exc:
        return Result(src, "error", f"read failed: {exc}")
    except Exception as exc:
        return Result(src, "error", f"unexpected: {exc!r}")


def write_result(result: Result, backup: bool) -> None:
    """Atomically write the converted file, then remove or back up the source."""
    if result.new_text is None:
        raise ValueError("result has no converted text")

    src = result.src
    dst = src.with_suffix(SUFFIX_OUT)
    tmp = dst.with_name(dst.name + ".tmp")

    try:
        if dst.exists():
            raise FileExistsError(f"{dst.name} appeared during the run")

        tmp.write_bytes(result.new_text.encode("utf-8"))
        shutil.copymode(src, tmp)
        os.replace(tmp, dst)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise

    if backup:
        os.replace(src, src.with_name(src.name + ".bak"))
    else:
        src.unlink()


def collect_files(root: Path) -> list[Path]:
    """Find .zsh files beneath root, excluding common generated directories."""
    files: list[Path] = []

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(name for name in dirnames if name not in SKIP_DIRS)
        files.extend(Path(dirpath) / name for name in filenames if name.endswith(SUFFIX_IN))

    return sorted(files)


def run_workers(files: list[Path], workers: int, use_gate: bool) -> list[Result]:
    """Process files in parallel when requested; fall back to serial on failure."""
    if workers > 1 and len(files) > 1:
        try:
            context = mp.get_context()
            with context.Pool(
                workers,
                initializer=_init_worker,
                initargs=(use_gate,),
            ) as pool:
                results = pool.imap_unordered(process_file, files, chunksize=4)
                return sorted(results, key=lambda result: str(result.src))
        except OSError:
            print(
                "note: multiprocessing unavailable, running serially",
                file=sys.stderr,
            )

    _init_worker(use_gate)
    return [process_file(path) for path in files]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Convert .zsh files to .sh files.")
    parser.add_argument(
        "root",
        nargs="?",
        default=".",
        help="directory to scan (default: current directory)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="exit non-zero if any file is convertible",
    )
    parser.add_argument(
        "--diff",
        action="store_true",
        help="print unified diffs for convertible files",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write converted files; otherwise only report or preview",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="report only; overrides --apply",
    )
    parser.add_argument(
        "--backup",
        action="store_true",
        help="keep originals as NAME.zsh.bak instead of deleting them",
    )
    parser.add_argument(
        "--max-lines",
        type=int,
        default=5,
        metavar="N",
        help="with --apply, convert only files with fewer than N lines (default: 5; use 0 to disable the limit)",
    )
    parser.add_argument(
        "--no-gate",
        action="store_true",
        help="skip the optional tree-sitter syntax check",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=os.cpu_count() or 1,
        help="number of worker processes",
    )
    return parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Convert .zsh files to .sh files. Paths may be files or directories; default is the current directory.",
        usage="%(prog)s [options] [PATH ...]",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="exit non-zero if any file is convertible",
    )
    parser.add_argument(
        "--diff",
        action="store_true",
        help="print unified diffs for convertible files",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write converted files; otherwise only report or preview",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="report only; overrides --apply",
    )
    parser.add_argument(
        "--backup",
        action="store_true",
        help="keep originals as NAME.zsh.bak instead of deleting them",
    )
    parser.add_argument(
        "--max-lines",
        type=int,
        default=5,
        metavar="N",
        help="with --apply, convert only files with fewer than N lines (default: 5; use 0 to disable the limit)",
    )
    parser.add_argument(
        "--no-gate",
        action="store_true",
        help="skip the optional tree-sitter syntax check",
    )
    return parser


def _report(results: list[Result], args: argparse.Namespace, apply_mode: bool, use_color: bool) -> int:
    n_ok = n_skipped = n_errors = n_written = 0

    for result in results:
        relative = os.path.relpath(result.src)

        if result.status == "skipped":
            n_skipped += 1
            print(f"skip   {relative}: {result.message}")
            continue

        if result.status == "error":
            n_errors += 1
            print(f"error  {relative}: {result.message}")
            continue

        n_ok += 1

        if args.diff and result.diff:
            for line in result.diff.splitlines():
                print(_colorize(line, use_color))

        if not apply_mode:
            print(f"would  {relative} -> {result.src.with_suffix(SUFFIX_OUT).name}")
            continue

        if args.max_lines > 0 and result.input_lines >= args.max_lines:
            n_skipped += 1
            print(f"skip   {relative}: {result.input_lines} lines (limit: fewer than {args.max_lines})")
            continue

        try:
            write_result(result, backup=args.backup)
            n_written += 1
            print(f"wrote  {relative} -> {result.src.with_suffix(SUFFIX_OUT).name}")
        except OSError as exc:
            n_errors += 1
            print(f"error  {relative}: write failed: {exc}")

    mode = "applied" if apply_mode else "dry run"
    print(f"\n{mode}: {n_ok} convertible, {n_written} written, {n_skipped} skipped, {n_errors} error(s)")

    if n_errors:
        return 1
    if args.check and n_ok:
        return 1
    return 0


def main() -> None:
    import sys

    from dh import get_files
    from pmap import mpf

    parser = build_parser()
    args, paths = parser.parse_known_args(sys.argv[1:])

    if args.max_lines < 0:
        parser.error("--max-lines must be zero or greater")

    files: list[Path] = []
    if paths:
        for arg in paths:
            p = Path(arg)
            if p.is_file():
                files.append(p)
            elif p.is_dir():
                files.extend(get_files(p))
    else:
        cwd = Path.cwd()
        files = get_files(cwd)

    files = sorted(f for f in files if f.name.endswith(SUFFIX_IN))
    files = sorted(files, key=lambda f: f.stat().st_size, reverse=True)
    if not files:
        print("No .zsh files found.")
        sys.exit(1)

    apply_mode = args.apply and not args.dry_run
    use_color = sys.stdout.isatty() and "NO_COLOR" not in os.environ

    _init_worker(not args.no_gate)
    results = mpf(process_file, files)
    results = sorted(results, key=lambda result: str(result.src))

    sys.exit(_report(results, args, apply_mode, use_color))


if __name__ == "__main__":
    mp.freeze_support()
    sys.exit(main())
