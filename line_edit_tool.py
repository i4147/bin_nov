#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a twelve-subcommand line-oriented text editing CLI for Termux that prefixes, appends, escapes, wraps, slices, joins, moves, sorts, strips, tab-expands and spaces-out file content, either in place, to another file, or to stdout.

## Goal
A Swiss-army knife for quick text surgery on single files or whole trees: `line_edit_tool {prefix,append,unescape-nl,escape-nl,wrap,get-range,join,move-range,sort-length,strip-ws,tabs,space-out} [options]`. All writes are atomic (temp file plus rename) so edits never leave partial files. `main(argv: Sequence[str] | None = None) -> int` returns 0 on success, 1 when a handler raises OSError (printed to stderr as "Error: ..."); entry `raise SystemExit(main())`.

## Interface
Constants: DEFAULT_APPEND_TEXT is a three-line string: an empty line, the comment "#migrate from logging with print and standard logging module to loguru", and an empty line (i.e. the comment text surrounded by newlines). DEFAULT_TAB_WIDTH = 4; DEFAULT_BLANKS = 4. `_RGLIB_SKIP_DIRS` is the standard heavy-dir skip set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

Functions:
- `rglob(root, pattern="*", skip_dirs=None)` — os.scandir-based recursive fnmatch walker; skips symlinks (never followed) and skip_dirs (default the constant); unscannable dirs ignored; slashed patterns delegate to pathlib rglob.
- `read_lines(path: Path) -> list[str]` — full text read as UTF-8 with errors="replace", split keeping line endings.
- `emit(text: str, source: Path, output: Path | None, to_stdout: bool) -> None` — stdout mode prints text (appending one newline only when text is non-empty and does not already end with a newline); output mode atomic_writes to output and prints "Wrote <output>"; default mode atomic_writes over the source and prints "<source> updated".
- `collect_text_files(inputs: Sequence[Path], glob: str = "*") -> list[Path]` — roots default to the current working directory when inputs is empty; a directory root is walked with rglob(root, glob), a file root is taken as-is; drop non-files, any path with a component in dh.SKIP_DIRS, and binary files (a NUL byte within the first 8192 bytes); unreadable files are skipped silently; returns a sorted, deduplicated list.
- `transform_files(inputs, fn: Callable[[str, ], str], label: str, glob: str = "*") -> int` — for each collected file, read text, apply fn, and atomic_write only when the result differs, printing "<name> (<label>)"; ends with "<n> file(s) changed."; always returns 0.
- `add_io(child: argparse.ArgumentParser) -> None` — adds `-o/--output` (Path, default None, "Write here instead of in place") and `-s/--stdout` (store_true, "Print the result") to a subparser.
- `build_parser() -> argparse.ArgumentParser` — description "Line-oriented file editing operations."; required subparsers with dest "command"; each subparser sets a handler attribute (cmd_* functions below) and defines exactly the flags listed under Behavior. `main` dispatches to args.handler.

## Behavior and Invariants
Subcommand contracts (positionals in order, then flags):
- prefix: file (Path), text (str), `-n/--no-space` (no space after the prefix), plus io flags. Non-empty lines become text + joiner + line (joiner is a single space unless -n); blank lines pass through unchanged. Always returns 0.
- append: paths (nargs "*", Path), `-t/--text` default DEFAULT_APPEND_TEXT, `-T/--text-file` (Path, append that file's contents instead), `-g/--glob` default "*.py". Content added is the text-file text when -T is given else --text. Files: collect_text_files(paths, glob) when any path is given, else sorted *.py files in the current directory. Each file is appended atomically with "Updated: <name>"; per-file OSError prints "Error: <name> - <reason>" to stderr and continues. Returns 0.
- unescape-nl: paths (nargs "*", Path), tree-wide transform replacing every two-character sequence backslash followed by the letter n with a real newline character, label "unescaped".
- escape-nl: file, io flags. Replaces every real newline with the literal two-character backslash-plus-n sequence and emits.
- wrap: file, `-w/--width` int default None (terminal width when None), `-i/--inplace` store_true, `-S/--stdout` store_true. Effective width is max(requested or shutil.get_terminal_size().columns, 20). Content is split on blank-line boundaries into paragraphs; within a paragraph every non-blank line is filled with textwrap.fill using width, break_long_words=False, break_on_hyphens=False, replace_whitespace=False, blank lines stay empty; paragraphs are rejoined separated by two newlines with one trailing newline. Output: stdout with -S; in place with -i; otherwise a sibling <stem>_wrapped<suffix> file. All three modes print a message including the column width. Returns 0.
- get-range: file, start (int), end (int, nargs "?" default None), `-o/--output` (Path), `-a/--auto-name` store_true. Selects 1-based inclusive lines start..end (end defaults to end of file). With -a writes START.suffix, or START_END.suffix when end was given, into the current directory; with -o writes that path; otherwise prints the selection. Prints where it saved.
- join: file, `-e/--sep` default "" (no separator), io flags. Non-blank lines with newlines stripped, joined by the separator, plus one trailing newline; emitted.
- move-range: src (Path), start (int), end (int), dest (Path), `-c/--copy` (keep lines in the source), `-A/--append` (append to dest instead of overwriting). Lines start..end are extracted; without -c the source is atomically rewritten without them; dest is opened in append or write mode and receives the extracted lines; prints "Copied"/"Moved N line(s) from src to dest". Returns 0.
- sort-length: file, `-r/--reverse` (longest first), io flags. Lines sorted by length of the line without its newline, stable, then emitted.
- strip-ws: file, io flags. Every line replaced by its stripped content plus one newline; emitted.
- tabs: paths (nargs "*", Path), `-W/--width` int default DEFAULT_TAB_WIDTH. Tree-wide transform replacing every tab character with width spaces, label "tabs expanded".
- space-out: file, `-b/--blanks` int default DEFAULT_BLANKS, io flags. Lines (without endings) are joined by blanks+1 newline characters each (so exactly blanks blank lines between consecutive lines) with one final newline; emitted.

## Constraints
- Stdlib: argparse, collections.abc (Callable, Sequence), fnmatch (fnmatchcase), os, pathlib, shutil, sys, textwrap, typing (TYPE_CHECKING).
- External `dh` (device-side helper lib): `SKIP_DIRS` (collection of directory names to prune during tree collection) and `atomic_write(path, text, encoding=...)` (temp file plus rename). No other third parties.
- Style: shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`; module docstring listing subcommands, usage and examples; reads always use UTF-8 (errors="replace" for line-based reads).
"""

from __future__ import annotations
import argparse
from collections.abc import Callable, Sequence
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
import sys
import textwrap
from typing import TYPE_CHECKING

from dh import SKIP_DIRS, atomic_write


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


DEFAULT_APPEND_TEXT: str = "\n#migrate from logging with print and standard logging module to loguru\n"
DEFAULT_TAB_WIDTH: int = 4
DEFAULT_BLANKS: int = 4


def read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)


def emit(text: str, source: Path, output: Path | None, to_stdout: bool) -> None:

    if to_stdout:
        print(text, end="" if text.endswith("\n") or not text else "\n")
    elif output is not None:
        atomic_write(output, text, encoding="utf-8")
        print(f"Wrote {output}")
    else:
        atomic_write(source, text, encoding="utf-8")
        print(f"{source} updated")


def collect_text_files(inputs: Sequence[Path], glob: str = "*") -> list[Path]:

    roots: list[Path] = list(inputs) or [Path.cwd()]
    found: set[Path] = set()
    for root in roots:
        candidates = rglob(root, glob) if root.is_dir() else iter((root,))
        for path in candidates:
            if not path.is_file() or any(part in SKIP_DIRS for part in path.parts):
                continue
            try:
                if b"\x00" in path.read_bytes()[:8192]:
                    continue
            except OSError:
                continue
            found.add(path)
    return sorted(found)


def transform_files(inputs: Sequence[Path], fn: Callable[[str], str], label: str, glob: str = "*") -> int:

    changed: int = 0
    for path in collect_text_files(inputs, glob):
        original: str = path.read_text(encoding="utf-8", errors="replace")
        updated: str = fn(original)
        if updated != original:
            atomic_write(path, updated, encoding="utf-8")
            changed += 1
            print(f"{path.name} ({label})")
    print(f"{changed} file(s) changed.")
    return 0


def cmd_prefix(args: argparse.Namespace) -> int:
    lines: list[str] = read_lines(args.file)
    joiner: str = "" if args.no_space else " "
    out: str = "".join(f"{args.text}{joiner}{line}" if line.strip() else line for line in lines)
    emit(out, args.file, args.output, args.stdout)
    return 0


def cmd_append(args: argparse.Namespace) -> int:

    addition: str = args.text_file.read_text(encoding="utf-8") if args.text_file else args.text
    files: list[Path] = (
        collect_text_files(args.paths, glob=args.glob) if args.paths else sorted(Path.cwd().glob("*.py"))
    )
    for path in files:
        try:
            atomic_write(path, path.read_text(encoding="utf-8") + addition, encoding="utf-8")
            print(f"Updated: {path.name}")
        except OSError as exc:
            print(f"Error: {path.name} - {exc}", file=sys.stderr)
    return 0


def cmd_unescape_nl(args: argparse.Namespace) -> int:
    return transform_files(args.paths, lambda t: t.replace("\\n", "\n"), "unescaped")


def cmd_escape_nl(args: argparse.Namespace) -> int:
    text: str = args.file.read_text(encoding="utf-8")
    emit(text.replace("\n", "\\n"), args.file, args.output, args.stdout)
    return 0


def cmd_wrap(args: argparse.Namespace) -> int:

    width: int = max(args.width or shutil.get_terminal_size().columns, 20)
    content: str = args.file.read_text(encoding="utf-8")
    wrapped: list[str] = []
    for paragraph in content.split("\n\n"):
        block_lines: list[str] = []
        for line in paragraph.splitlines():
            if line.strip():
                block_lines.append(
                    textwrap.fill(
                        line, width=width, break_long_words=False, break_on_hyphens=False, replace_whitespace=False
                    )
                )
            else:
                block_lines.append("")
        wrapped.append("\n".join(block_lines))
    result: str = "\n\n".join(wrapped) + "\n"
    if args.stdout:
        print(result, end="")
    elif args.inplace:
        atomic_write(args.file, result, encoding="utf-8")
        print(f"Wrapped ({width} cols) in place: {args.file}")
    else:
        dest: Path = args.file.with_name(f"{args.file.stem}_wrapped{args.file.suffix}")
        atomic_write(dest, result, encoding="utf-8")
        print(f"Wrote wrapped text ({width} cols) to {dest}")
    return 0


def cmd_get_range(args: argparse.Namespace) -> int:

    lines: list[str] = read_lines(args.file)
    end: int = len(lines) if args.end is None else args.end
    selected: str = "".join(lines[args.start - 1 : end])
    if args.auto_name:
        name: str = (
            f"{args.start}{args.file.suffix}" if args.end is None else f"{args.start}_{args.end}{args.file.suffix}"
        )
        atomic_write(Path(name), selected, encoding="utf-8")
        print(f"Saved to {name}")
    elif args.output is not None:
        atomic_write(args.output, selected, encoding="utf-8")
        print(f"Saved to {args.output}")
    else:
        print(selected, end="")
    return 0


def cmd_join(args: argparse.Namespace) -> int:
    lines: list[str] = read_lines(args.file)
    joined: str = args.sep.join(line.rstrip("\n") for line in lines if line.strip()) + "\n"
    emit(joined, args.file, args.output, args.stdout)
    return 0


def cmd_move_range(args: argparse.Namespace) -> int:

    lines: list[str] = read_lines(args.src)
    moved: list[str] = lines[args.start - 1 : args.end]
    kept: list[str] = lines[: args.start - 1] + lines[args.end :]
    if args.copy:
        kept = lines
    else:
        atomic_write(args.src, "".join(kept), encoding="utf-8")
    mode: str = "a" if args.append else "w"
    with args.dest.open(mode, encoding="utf-8") as sink:
        sink.writelines(moved)
    verb: str = "Copied" if args.copy else "Moved"
    print(f"{verb} {len(moved)} line(s) from {args.src} to {args.dest}")
    return 0


def cmd_sort_length(args: argparse.Namespace) -> int:
    lines: list[str] = read_lines(args.file)
    ordered: list[str] = sorted(lines, key=lambda ln: len(ln.rstrip("\n")), reverse=args.reverse)
    emit("".join(ordered), args.file, args.output, args.stdout)
    return 0


def cmd_strip_ws(args: argparse.Namespace) -> int:
    lines: list[str] = read_lines(args.file)
    cleaned: str = "".join(line.strip() + "\n" for line in lines)
    emit(cleaned, args.file, args.output, args.stdout)
    return 0


def cmd_tabs(args: argparse.Namespace) -> int:
    spaces: str = " " * args.width
    return transform_files(args.paths, lambda t: t.replace("\t", spaces), "tabs expanded")


def cmd_space_out(args: argparse.Namespace) -> int:
    lines: list[str] = args.file.read_text(encoding="utf-8").splitlines()
    separator: str = "\n" * (args.blanks + 1)
    emit(separator.join(lines) + "\n", args.file, args.output, args.stdout)
    return 0


def add_io(child: argparse.ArgumentParser) -> None:

    child.add_argument("-o", "--output", type=Path, default=None, help="Write here instead of in place")
    child.add_argument("-s", "--stdout", action="store_true", help="Print the result")


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(description="Line-oriented file editing operations.")
    sub = parser.add_subparsers(dest="command", required=True)

    pr = sub.add_parser("prefix", help="Prefix non-empty lines")
    pr.add_argument("file", type=Path)
    pr.add_argument("text")
    pr.add_argument("-n", "--no-space", action="store_true", help="No space after the prefix")
    add_io(pr)
    pr.set_defaults(handler=cmd_prefix)

    ap = sub.add_parser("append", help="Append text to files (default: *.py in .)")
    ap.add_argument("paths", nargs="*", type=Path)
    ap.add_argument("-t", "--text", default=DEFAULT_APPEND_TEXT, help="Text to append")
    ap.add_argument("-T", "--text-file", type=Path, default=None, help="Append this file's contents")
    ap.add_argument("-g", "--glob", default="*.py", help="Glob when paths are dirs (default: *.py)")
    ap.set_defaults(handler=cmd_append)

    un = sub.add_parser("unescape-nl", help=r"Literal \n -> newlines (tree)")
    un.add_argument("paths", nargs="*", type=Path)
    un.set_defaults(handler=cmd_unescape_nl)

    es = sub.add_parser("escape-nl", help=r"Newlines -> literal \n")
    es.add_argument("file", type=Path)
    add_io(es)
    es.set_defaults(handler=cmd_escape_nl)

    wr = sub.add_parser("wrap", help="Wrap text to a width")
    wr.add_argument("file", type=Path)
    wr.add_argument("-w", "--width", type=int, default=None, help="Default: terminal width")
    wr.add_argument("-i", "--inplace", action="store_true")
    wr.add_argument("-S", "--stdout", action="store_true")
    wr.set_defaults(handler=cmd_wrap)

    gr = sub.add_parser("get-range", help="Extract lines START..END")
    gr.add_argument("file", type=Path)
    gr.add_argument("start", type=int)
    gr.add_argument("end", nargs="?", type=int, default=None)
    gr.add_argument("-o", "--output", type=Path, default=None)
    gr.add_argument("-a", "--auto-name", action="store_true", help="Write to START[_END].ext (original)")
    gr.set_defaults(handler=cmd_get_range)

    jo = sub.add_parser("join", help="Join non-empty lines into one line")
    jo.add_argument("file", type=Path)
    jo.add_argument("-e", "--sep", default="", help="Separator (original default: none)")
    add_io(jo)
    jo.set_defaults(handler=cmd_join)

    mv = sub.add_parser("move-range", help="Move lines START..END to another file")
    mv.add_argument("src", type=Path)
    mv.add_argument("start", type=int)
    mv.add_argument("end", type=int)
    mv.add_argument("dest", type=Path)
    mv.add_argument("-c", "--copy", action="store_true", help="Keep lines in the source")
    mv.add_argument("-A", "--append", action="store_true", help="Append to dest instead of overwriting")
    mv.set_defaults(handler=cmd_move_range)

    so = sub.add_parser("sort-length", help="Sort lines by length")
    so.add_argument("file", type=Path)
    so.add_argument("-r", "--reverse", action="store_true", help="Longest first")
    add_io(so)
    so.set_defaults(handler=cmd_sort_length)

    st = sub.add_parser("strip-ws", help="Strip whitespace from each line")
    st.add_argument("file", type=Path)
    add_io(st)
    st.set_defaults(handler=cmd_strip_ws)

    ta = sub.add_parser("tabs", help="Tabs -> spaces (tree)")
    ta.add_argument("paths", nargs="*", type=Path)
    ta.add_argument("-W", "--width", type=int, default=DEFAULT_TAB_WIDTH)
    ta.set_defaults(handler=cmd_tabs)

    sp = sub.add_parser("space-out", help="Blank lines between every line")
    sp.add_argument("file", type=Path)
    sp.add_argument("-b", "--blanks", type=int, default=DEFAULT_BLANKS, help="Blank lines (original: 4)")
    add_io(sp)
    sp.set_defaults(handler=cmd_space_out)
    return parser


def main(argv: Sequence[str] | None = None) -> int:

    args: argparse.Namespace = build_parser().parse_args(argv)
    try:
        return int(args.handler(args))
    except OSError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
