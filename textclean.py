#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement textclean.py, a stdlib-only text-file cleaning CLI with subcommands empty-lines, invisible, pattern, lines, header, and json-fields.

## Goal
One tool merging ten small Termux cleanup scripts: strip blank lines across file trees, strip non-printable characters from one file, remove a multi-line pattern from many files, delete lines matching substrings or regexes, remove header comment blocks by regex, and rename JSON object keys to positional field_N names. Every mutating subcommand honors --dry-run where documented, and directory walks share one traversal strategy.

## Interface
Constants:
- _RGLIB_SKIP_DIRS: the standard 23-entry heavy-directory set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).
- DEFAULT_PATTERN_FILE = Path("/sdcard/lic"); DEFAULT_JOBS = 8; DEFAULT_SKIP_DIRS = frozenset({".git", "__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache"}).
- DEFAULT_HEADER_REGEX: a multiline regex matching a three-line comment header of the form "# Author: ...", "# Email: ...", "# Time: ..." on consecutive lines, each matched from line start, optionally consuming one following blank line.
- HISTORICAL_LINE_PATTERNS = ("dist-info", ".so", ".py", ".pth", "__", ".zip").
- PRINTABLE_CHARS = frozenset(string.printable) plus carriage return, newline, and tab.
- _ANSI: blue, green, grey, red, reset mapped to their ANSI escape codes.

rglob(root, pattern="*", skip_dirs=None): recursive scandir walk returning list[Path]; skips symlinks and skip_dirs names, matches with fnmatchcase, silently ignores unreadable directories, delegates to Path.rglob for slashed patterns.

- cprint(msg, color=None, *, end set to a newline) -> None: writes to stdout; ANSI coloring applies only for a known color and when stdout is a tty.
- is_binary(path, chunk=8192) -> bool: a NUL byte in the first chunk marks binary; OSError counts as binary.
- iter_files(roots, *, recursive=True, skip_dirs=DEFAULT_SKIP_DIRS) -> Iterator[Path]: per root, a non-symlink file yields itself, a non-directory warns to stderr and is skipped; recursive walks use rglob else glob("*"); yields real non-symlink files with no path component in skip_dirs.
- iter_text_files(...): iter_files filtered through is_binary.
- read_text(path, *, errors="ignore") -> str and write_text(path, text) -> None: UTF-8 text IO helpers.
- human_size(n) -> str: divide by 1024 through B, KB, MB, GB, TB, values past that fall through to a PB label; integers for B, one decimal otherwise.
- _find_unprintable(text) -> list[tuple[int, int, str, int]]: 1-based row and column tracked across newlines; returns (row, col, char, code).
- _build_line_predicate(patterns, *, regex, multiline, ignore_case): returns a line predicate; regex mode compiles every pattern with the requested flags and searches; otherwise substring containment, lowercasing both sides in ignore-case mode.
- cmd_empty_lines, cmd_invisible, cmd_pattern, cmd_lines, cmd_header, cmd_json_fields (Namespace -> int), _add_common_walk_args(sp), build_parser(), main(argv=None) -> int.

CLI: prog "textclean.py", description equals the module docstring, RawDescriptionHelpFormatter; subcommand required (dest command, metavar COMMAND). Common walk args (paths positional nargs "*", type Path; --dry-run; --no-recursive) are added to empty-lines, pattern, lines, and header.
- empty-lines: plus -v/--verbose.
- invisible: positional path (type Path); --no-backup; --dry-run.
- pattern: --pattern-file (Path, default DEFAULT_PATTERN_FILE); --inline (default None); --write/--auto-remove (dest apply, store_true); -j/--jobs int default 8.
- lines: -p/--pattern append default []; -r/--regex; --multiline; -i/--ignore-case; --skip-name append default []; -v/--verbose.
- header: -p/--pattern default DEFAULT_HEADER_REGEX; --ext append default []; --count int default 1.
- json-fields: positional path; --dry-run.

Exit codes: 0 on success including no-ops; 1 for a missing or unreadable target file, missing pattern file, empty pattern, or JSON errors; 2 when lines gets no -p (the error message must hint the historical pattern list) or when the header regex is invalid. main catches KeyboardInterrupt, prints a cancellation note to stderr, and returns 130.

## Behavior & Invariants
empty-lines: roots default to the current directory. Files are read with errors "strict"; OSError or UnicodeDecodeError prints "name: skipped (reason)" and continues. Blank and whitespace-only lines are removed; the file is rewritten as the kept lines joined with newlines (no trailing newline is added). No-change files print "NO CHANGE" in grey only when verbose; per-file counts print the count in blue, prefixed with "would remove" under dry run. Dry run ends with the total that would be removed.

invisible: non-file -> stderr error, return 1. Unless --no-backup, a metadata-preserving copy "<path>.bak" is made before any reading. Unprintable characters are listed with 1-based line and column plus decimal and hex codes; "No unprintable characters found." covers the clean case. Dry run stops after listing; otherwise the file is rewritten with every character not in PRINTABLE_CHARS removed.

pattern: the pattern comes from --inline, else from --pattern-file (missing file -> stderr error, return 1; whitespace-only pattern -> stderr error, return 1). Prints the source, character count, and line count. Applying requires --write and no --dry-run. Without applying, it lists every text file containing the pattern (substring test, read errors skipped) plus a hint to use --apply. When applying: a thread pool of max(1, jobs) workers processes files, counting exact substring occurrences and rewriting each affected file with all occurrences removed; per-file lines report occurrences and bytes removed; read failures go to stderr and increment an error counter; a final PROCESSING REPORT block shows files processed, modified, total occurrences, bytes removed, and errors.

lines: at least one -p is mandatory (return 2 with the historical-pattern hint otherwise). Matching operates line by line with line terminators retained; regex mode searches each line with IGNORECASE and/or MULTILINE per the flags given. --skip-name skips files whose name contains any given substring before reading. Read errors skip with a stderr note. Matching lines are dropped and the file rewritten as the join of kept lines, preserving their terminators. Verbose prints NO CHANGE; dry-run prints the count plus sample dropped lines (right-stripped) per file; the summary line states removed-or-would-remove totals across modified files.

header: compiles -p with MULTILINE (invalid regex -> stderr, return 2). --ext filters by exact suffix. Strict reads skip OSError and UnicodeDecodeError with a "Skipped" note. The regex substitutes up to --count occurrences per file; unchanged files are skipped; dry-run prints "Would clean: <path>", otherwise writes and prints "Cleaned: <path>". A final line reports how many files were or would be modified.

json-fields: non-file -> return 1; JSON or read errors -> return 1; a non-list top level -> return 1. Every dict item with at least two entries is rewritten to {field_1: v1, field_2: v2, ...} preserving value order; other items pass through. Dry run prints the transformed JSON (indent 2, ensure_ascii False) without writing; a real run rewrites the file in place the same way and prints a success line.

## Constraints
- stdlib only: argparse, fnmatch, json, os, pathlib, re, shutil, string, sys, typing; concurrent.futures imported lazily inside pattern.
-  and from __future__ import annotations are required.
- Keep the shared scandir walker with skip tables, the thread-pool parallel pattern removal, and UTF-8 IO with the documented error modes.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import re
import shutil
import string
import sys
from typing import Iterable, Iterator, Sequence


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


DEFAULT_PATTERN_FILE: Path = Path("/sdcard/lic")
DEFAULT_JOBS: int = 8
DEFAULT_SKIP_DIRS: frozenset[str] = frozenset({".git", "__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache"})
DEFAULT_HEADER_REGEX: str = r"^# Author\s*:.*\n# Email\s*:.*\n# Time\s*:.*\n\n?"

HISTORICAL_LINE_PATTERNS: tuple[str, ...] = ("dist-info", ".so", ".py", ".pth", "__", ".zip")
PRINTABLE_CHARS: frozenset[str] = frozenset(string.printable) | {"\n", "\r", "\t"}

_ANSI = {"blue": "\033[34m", "green": "\033[32m", "grey": "\033[90m", "red": "\033[31m", "reset": "\033[0m"}


def cprint(msg: str, color: str | None = None, *, end: str = "\n") -> None:
    if color and color in _ANSI and sys.stdout.isatty():
        sys.stdout.write(f"{_ANSI[color]}{msg}{_ANSI['reset']}{end}")
    else:
        sys.stdout.write(f"{msg}{end}")


def is_binary(path: Path, chunk: int = 8192) -> bool:
    try:
        with open(path, "rb") as fh:
            return b"\x00" in fh.read(chunk)
    except OSError:
        return True


def iter_files(
    roots: Sequence[Path], *, recursive: bool = True, skip_dirs: frozenset[str] = DEFAULT_SKIP_DIRS
) -> Iterator[Path]:
    for root in roots:
        root = Path(root)
        if root.is_file() and not root.is_symlink():
            yield root
            continue
        if not root.is_dir():
            print(f"Warning: not a file or directory: {root}", file=sys.stderr)
            continue
        it = rglob(root, "*") if recursive else root.glob("*")
        for f in it:
            if not f.is_file() or f.is_symlink():
                continue
            if skip_dirs and any(part in skip_dirs for part in f.parts):
                continue
            yield f


def iter_text_files(
    roots: Sequence[Path], *, recursive: bool = True, skip_dirs: frozenset[str] = DEFAULT_SKIP_DIRS
) -> Iterator[Path]:
    for f in iter_files(roots, recursive=recursive, skip_dirs=skip_dirs):
        if not is_binary(f):
            yield f


def read_text(path: Path, *, errors: str = "ignore") -> str:
    return path.read_text(encoding="utf-8", errors=errors)


def write_text(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024  # type: ignore[assignment]
    return f"{n:.1f}PB"


def cmd_empty_lines(args: argparse.Namespace) -> int:
    roots = args.paths or [Path.cwd()]
    files = list(iter_text_files(roots, recursive=not args.no_recursive))

    total_removed = 0
    for f in files:
        try:
            text = read_text(f, errors="strict")
        except (OSError, UnicodeDecodeError) as e:
            print(f"{f}: skipped ({e})")
            continue

        lines = text.splitlines(keepends=False)
        kept = [ln for ln in lines if ln.strip()]
        removed = len(lines) - len(kept)

        if removed == 0:
            if args.verbose:
                cprint(f"{f.name} | ", end="")
                cprint("NO CHANGE", "grey")
            continue

        total_removed += removed
        if args.dry_run:
            cprint(f"{f.name} | would remove ", end="")
            cprint(str(removed), "blue")
        else:
            write_text(f, "\n".join(kept))
            cprint(f"{f.name} | ", end="")
            cprint(str(removed), "blue")

    if args.dry_run:
        print(f"\nTotal lines that would be removed: {total_removed}")
    return 0


def _find_unprintable(text: str) -> list[tuple[int, int, str, int]]:
    hits: list[tuple[int, int, str, int]] = []
    row, col = 1, 1
    for ch in text:
        if ch not in PRINTABLE_CHARS:
            hits.append((row, col, ch, ord(ch)))
        if ch == "\n":
            row += 1
            col = 1
        else:
            col += 1
    return hits


def cmd_invisible(args: argparse.Namespace) -> int:
    f: Path = args.path
    if not f.is_file():
        print(f"Error: '{f}' is not a file", file=sys.stderr)
        return 1

    if not args.no_backup:
        shutil.copy2(f, Path(str(f) + ".bak"))

    text = read_text(f, errors="ignore")
    hits = _find_unprintable(text)
    if hits:
        print(f"Found {len(hits)} unprintable character(s):")
        for line, col, _ch, code in hits:
            print(f"  Line {line}, Col {col}: char code {code} (0x{code:02X})")
    else:
        print("No unprintable characters found.")

    if args.dry_run:
        return 0

    cleaned = "".join(ch for ch in text if ch in PRINTABLE_CHARS)
    write_text(f, cleaned)
    return 0


def cmd_pattern(args: argparse.Namespace) -> int:

    from concurrent.futures import ThreadPoolExecutor

    if args.inline is not None:
        pattern = args.inline
        src_desc = "<inline>"
    else:
        pf: Path = args.pattern_file
        if not pf.exists():
            print(f"Error: pattern file not found: {pf}", file=sys.stderr)
            return 1
        pattern = read_text(pf)
        src_desc = str(pf)

    if not pattern.strip():
        print("Error: pattern is empty", file=sys.stderr)
        return 1

    print(f"Pattern loaded from {src_desc} ({len(pattern)} chars, {len(pattern.splitlines())} lines)")

    roots = args.paths or [Path.cwd()]
    files = list(iter_text_files(roots, recursive=not args.no_recursive))
    if not files:
        print("No text files found to process.")
        return 0
    print(f"Found {len(files)} text file(s) to process")

    apply_changes = args.write and not args.dry_run

    if not apply_changes:
        print("\nDRY RUN — files that contain the pattern:")
        for f in files:
            try:
                if pattern in read_text(f):
                    print(f"  {f}")
            except OSError:
                continue
        print("\nUse --apply (or --auto-remove) to actually remove the pattern.")
        return 0

    def _process(path: Path) -> tuple[Path, int, int, str | None]:
        try:
            text = read_text(path)
        except OSError as e:
            return path, 0, 0, str(e)
        count = text.count(pattern)
        if count == 0:
            return path, 0, 0, None
        write_text(path, text.replace(pattern, ""))
        return path, count, len(pattern) * count, None

    modified = 0
    total_hits = 0
    total_bytes = 0
    errors = 0

    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        for path, count, nbytes, err in pool.map(_process, files):
            if err:
                print(f"{path}: ERROR — {err}", file=sys.stderr)
                errors += 1
                continue
            if count:
                modified += 1
                total_hits += count
                total_bytes += nbytes
                print(f"{path}: removed {count} occurrence(s) ({nbytes:,} bytes)")

    print("\n" + "=" * 40)
    print("PROCESSING REPORT")
    print("=" * 40)
    print(f"Files processed : {len(files)}")
    print(f"Files modified  : {modified}")
    print(f"Occurrences     : {total_hits}")
    print(f"Bytes removed   : {total_bytes:,}")
    if errors:
        print(f"Errors          : {errors}")
    return 0


def _build_line_predicate(patterns: Sequence[str], *, regex: bool, multiline: bool, ignore_case: bool):
    if regex:
        flags = 0
        if ignore_case:
            flags |= re.IGNORECASE
        if multiline:
            flags |= re.MULTILINE
        compiled = [re.compile(p, flags) for p in patterns]

        def _pred_regex(line: str) -> bool:
            return any(m.search(line) for m in compiled)

        return _pred_regex

    if ignore_case:
        low = [p.lower() for p in patterns]

        def _pred_lower(line: str) -> bool:
            ll = line.lower()
            return any(p in ll for p in low)

        return _pred_lower

    def _pred_plain(line: str) -> bool:
        return any(p in line for p in patterns)

    return _pred_plain


def cmd_lines(args: argparse.Namespace) -> int:
    if not args.pattern:
        print(
            "Error: at least one -p/--pattern is required.\n"
            "For the old remove_lines_containing_str_from_files.py defaults use:\n"
            "  " + " ".join(f"-p {p!r}" for p in HISTORICAL_LINE_PATTERNS),
            file=sys.stderr,
        )
        return 2

    should_drop = _build_line_predicate(
        args.pattern, regex=args.regex, multiline=args.multiline, ignore_case=args.ignore_case
    )

    roots = args.paths or [Path.cwd()]
    files = list(iter_text_files(roots, recursive=not args.no_recursive))

    total_removed = 0
    modified_files = 0
    for f in files:
        if args.skip_name and any(s in f.name for s in args.skip_name):
            continue

        try:
            text = read_text(f)
        except OSError as e:
            print(f"{f}: skipped ({e})", file=sys.stderr)
            continue

        lines = text.splitlines(keepends=True)
        kept = [ln for ln in lines if not should_drop(ln)]
        removed = len(lines) - len(kept)

        if removed == 0:
            if args.verbose:
                cprint(f"{f.name} | ", end="")
                cprint("NO CHANGE", "grey")
            continue

        total_removed += removed
        modified_files += 1
        if args.dry_run:
            cprint(f"{f.name} | would remove ", end="")
            cprint(str(removed), "blue")
            print("    sample lines that would be removed:")
            for ln in lines:
                if should_drop(ln):
                    print(f"      - {ln.rstrip()}")
        else:
            write_text(f, "".join(kept))
            cprint(f"{f.name} | ", end="")
            cprint(str(removed), color="blue")

    print(f"\n{'Would remove' if args.dry_run else 'Removed'} {total_removed} line(s) from {modified_files} file(s).")
    return 0


def cmd_header(args: argparse.Namespace) -> int:
    try:
        pat = re.compile(args.pattern, re.MULTILINE)
    except re.error as e:
        print(f"Invalid regex: {e}", file=sys.stderr)
        return 2

    roots = args.paths or [Path.cwd()]
    files = list(iter_text_files(roots, recursive=not args.no_recursive))
    if args.ext:
        files = [f for f in files if f.suffix in set(args.ext)]

    modified = 0
    for f in files:
        try:
            text = read_text(f, errors="strict")
        except (OSError, UnicodeDecodeError) as e:
            print(f"Skipped {f}: {e}")
            continue

        new = pat.sub("", text, count=args.count)
        if new == text:
            continue

        modified += 1
        if args.dry_run:
            print(f"Would clean: {f}")
        else:
            write_text(f, new)
            print(f"Cleaned: {f}")

    verb = "would be" if args.dry_run else "were"
    print(f"\nDone. {modified} file(s) {verb} modified.")
    return 0


def cmd_json_fields(args: argparse.Namespace) -> int:
    fn: Path = args.path
    if not fn.is_file():
        print(f"Error: '{fn}' is not a file", file=sys.stderr)
        return 1

    try:
        with fn.open(encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as e:
        print(f"Error reading JSON: {e}", file=sys.stderr)
        return 1

    if not isinstance(data, list):
        print("Error: top-level JSON must be a list", file=sys.stderr)
        return 1

    out: list = []
    for item in data:
        if isinstance(item, dict) and len(item) >= 2:
            out.append({f"field_{i + 1}": v for i, v in enumerate(item.values())})
        else:
            out.append(item)

    if args.dry_run:
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    with fn.open("w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print(f"Successfully transformed {fn}")
    return 0


def _add_common_walk_args(sp: argparse.ArgumentParser) -> None:
    sp.add_argument("paths", nargs="*", type=Path, help="Files or directories to process (default: current directory).")
    sp.add_argument("--dry-run", action="store_true", help="Do not modify files.")
    sp.add_argument("--no-recursive", action="store_true", help="Do not descend into sub-directories.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="textclean.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    p = sub.add_parser("empty-lines", help="Remove blank/whitespace-only lines.")
    _add_common_walk_args(p)
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(func=cmd_empty_lines)

    p = sub.add_parser("invisible", help="Strip non-printable chars from a single file.")
    p.add_argument("path", type=Path, help="File to clean.")
    p.add_argument("--no-backup", action="store_true", help="Do not create <file>.bak before writing.")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_invisible)

    p = sub.add_parser("pattern", help="Remove a multi-line pattern (from a file) from many files.")
    _add_common_walk_args(p)
    p.add_argument(
        "--pattern-file",
        type=Path,
        default=DEFAULT_PATTERN_FILE,
        help=f"File whose contents are the pattern (default: {DEFAULT_PATTERN_FILE}).",
    )
    p.add_argument("--inline", default=None, help="Use this literal pattern instead of --pattern-file.")
    p.add_argument(
        "--write",
        "--auto-remove",
        dest="apply",
        action="store_true",
        help="Actually remove the pattern (default: list matches only).",
    )
    p.add_argument(
        "-j", "--jobs", type=int, default=DEFAULT_JOBS, help=f"Parallel worker threads (default: {DEFAULT_JOBS})."
    )
    p.set_defaults(func=cmd_pattern)

    p = sub.add_parser("lines", help="Remove lines matching substrings (or regexes).")
    _add_common_walk_args(p)
    p.add_argument("-p", "--pattern", action="append", default=[], help="Substring (or regex with -r). Repeatable.")
    p.add_argument("-r", "--regex", action="store_true", help="Treat patterns as regexes.")
    p.add_argument("--multiline", action="store_true", help="Compile regexes with re.MULTILINE (only with -r).")
    p.add_argument("-i", "--ignore-case", action="store_true", help="Case-insensitive match.")
    p.add_argument(
        "--skip-name", action="append", default=[], help="Skip files whose name contains this substring. Repeatable."
    )
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(func=cmd_lines)

    p = sub.add_parser("header", help="Remove a header block matching a regex.")
    _add_common_walk_args(p)
    p.add_argument(
        "-p", "--pattern", default=DEFAULT_HEADER_REGEX, help="Regex for the header block (default: Author/Email/Time)."
    )
    p.add_argument(
        "--ext", action="append", default=[], help="Only process files with this extension (e.g. .py). Repeatable."
    )
    p.add_argument("--count", type=int, default=1, help="Maximum number of substitutions per file (default: 1).")
    p.set_defaults(func=cmd_header)

    p = sub.add_parser("json-fields", help="Rewrite JSON list items so keys become field_1, field_2, ...")
    p.add_argument("path", type=Path, help="JSON file to rewrite.")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_json_fields)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\nOperation cancelled by user.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
