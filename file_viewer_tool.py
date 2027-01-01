#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux terminal file viewer with three subcommands: a bat-like viewer with line numbers, headers, ranges, and optional Pygments highlighting; a head-like first-lines/bytes printer; and a directory browser that either pages every file or runs a curses navigator.

## Goal
Consolidates several one-off viewers. view prints one or more files (default stdin) decorated with a header line, right-aligned line numbers, tab expansion, a line range, and highlighted-line backgrounds, with syntax highlighting when Pygments is available. head prints the first N lines or bytes of one file. browse lists and displays all files of a directory tree, either through the pager (one block per file) or an interactive curses browser with j/k navigation and q/Escape quit.

## Interface
Constants: RESET (ESC [ 0 m), NUM_COLOR (grey 256-color foreground ESC [ 38;5;244 m), HEADER_COLOR (ESC [ 38;5;81 m), HIGHLIGHT_BG (256-color background ESC [ 48;5;236 m), DEFAULT_BYTES = 1024, PREVIEW_LINES = 20. _RGLIB_SKIP_DIRS is the standard prune-set.

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive matcher (no symlink following, prune-set, fnmatchcase, slashed patterns delegate to Path.rglob).
- parse_range(spec: str | None) -> tuple[int | None, int | None]: splits on the first colon; each side is an integer when it is all digits, else None; empty spec yields two Nones.
- highlight_text(text: str, filename: str, language: str | None, theme: str) -> str: lazily imports Pygments; when unavailable returns the text unchanged; picks a lexer by name when language is given, else by filename; on ClassNotFound guesses from content, then falls back to the plain TextLexer; highlights with Terminal256Formatter(style=theme); any failure returns the original text.
- render(name: str, text: str, args: argparse.Namespace, color: bool) -> str: splits lines, applies the 1-based inclusive range (start defaults to 1, end defaults to the last line, clamped), optionally highlights the body, prints a header "--- NAME (total lines)" in HEADER_COLOR when color and not plain, then per line: tabs expanded to args.tabs; plain mode emits bare expanded lines; otherwise a right-aligned line number gutter matching the width of the largest shown number, " | " separator, and HIGHLIGHT_BG around lines listed in args.highlight_line; result ends with a newline.
- read_source(target: str) -> tuple[str, str]: a dash target reads stdin labeled "stdin"; otherwise the path is read UTF-8 with replacement of bad bytes; the display name is the path string.
- emit(text: str, paging: str) -> None: pager via pydoc.pager when paging is "always" or ("auto" and stdout is a TTY), else a plain print with no added newline.
- cmd_view / cmd_head / cmd_browse (each takes argparse.Namespace, returns int); collect(root: Path, recursive: bool) -> list[Path]: rglob when recursive else iterdir, files only, sorted case-insensitively by path string.
- browse_interactive(files: list[Path], preview_lines: int) -> None: curses.wrapper browser.
- build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int dispatching to args.handler.

CLI: description "Terminal file viewer / pager."; required subparsers (dest command). view: files (nargs="*", dash means stdin); -l/--language (lexer override); -t/--theme (default monokai); -p/--plain (no numbers/header/highlighting); -r/--line-range ("e.g. '30:40', '30:', ':40'"); -H/--highlight-line (append, int, metavar N, repeatable); -P/--paging (choices auto, always, never; default auto); -C/--color (choices auto, always, never; default auto); -T/--tabs (int, default 4); -L/--list-themes; -I/--list-languages. head: file (Path positional); -n/--lines (int, default 10); -c/--bytes (int). browse: root (nargs="?", type=Path, default cwd); -r/--recursive; -i/--interactive ("Curses browser (j/k/q)"); -R/--preview-lines (int, default 20). Exit codes: 0 normally; 1 for view read errors, and 1 for the listing subcommands when Pygments is missing (install hint on stderr).

## Behavior & Invariants
- view color policy: color when --color always, or auto with a TTY and no NO_COLOR environment variable; never disables it.
- view reads each target in order, printing "Error: cannot read TARGET: EXC" to stderr and continuing with exit status 1 on failures; all rendered chunks are joined with newlines and emitted once through the paging policy; with no file arguments stdin is read.
- -L/--list-themes prints sorted Pygments style names; -I/--list-languages prints the sorted set of all lexer aliases; both return 0 on success.
- head byte mode decodes the first N bytes with replacement and guarantees exactly one trailing newline; line mode joins the first N lines keeping their endings.
- browse paging is forced to "always" on a TTY and "never" otherwise; each file renders as a blank line, a 40-equals bar, "FILE: relative-label" (relative to root when the file is inside it, else the full path), another bar, and the content; unreadable files render "[Could not read file: EXC]" in place of content; empty result prints "No files found.".
- The curses browser lists files at the top (bounded by terminal height minus the preview area), a greater-than marker on the cursor row, a dashed divider (at most 60 columns), and up to preview_lines minus one lines of the selected file below; j or Down moves down, k or Up moves up, q or Escape exits; file contents are read with error replacement.

## Constraints
Stdlib: argparse, collections.abc, curses, fnmatch, os, pathlib, pydoc, sys, typing. Third-party: Pygments, imported lazily only inside highlight_text and the listing command; plain operation must not require it. from __future__ import annotations required. Shebang: #!/data/data/com.termux/files/usr/bin/env python. Keep the render pipeline (range slice, highlight, gutter assembly) and the scandir walker. Entry point under a __main__ guard calling SystemExit(main()).

## Known Issues
- The listing command imports get_all_lexers and get_all_styles at the top of cmd_view, outside the try/except that handles ImportError, so a missing Pygments crashes every view invocation even though plain viewing is supposed to work without it. Required behavior: perform those imports inside the guarded listing block so plain viewing needs no Pygments, while --list-themes and --list-languages print "Pygments not installed: pip install Pygments" to stderr and return 1 when it is absent.
- highlight_text contains a try/pass/except ImportError around nothing (the real imports happen earlier), so an unguarded Pygments absence would raise there as well; the required contract is a guard that returns the input text unchanged when Pygments is unavailable.
- DEFAULT_BYTES is defined but never used (head defaults to line counting); keep it only as a documented constant.
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
import curses
from fnmatch import fnmatchcase
import os
from pathlib import Path
import pydoc
import sys
from typing import TYPE_CHECKING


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


RESET: str = "\x1b[0m"
NUM_COLOR: str = "\x1b[38;5;244m"
HEADER_COLOR: str = "\x1b[38;5;81m"
HIGHLIGHT_BG: str = "\x1b[48;5;236m"
DEFAULT_BYTES: int = 1024
PREVIEW_LINES: int = 20


def parse_range(spec: str | None) -> tuple[int | None, int | None]:
    """Parse ``START:END`` (either side optional) into 1-based bounds."""
    if not spec:
        return None, None
    left, _, right = spec.partition(":")
    start: int | None = int(left) if left.strip().isdigit() else None
    end: int | None = int(right) if right.strip().isdigit() else None
    return start, end


def highlight_text(text: str, filename: str, language: str | None, theme: str) -> str:
    """Syntax-highlight *text* with Pygments; fall back to plain text."""
    from pygments import highlight
    from pygments.formatters.terminal256 import Terminal256Formatter
    from pygments.lexers import get_lexer_by_name, get_lexer_for_filename, guess_lexer
    from pygments.lexers.special import TextLexer
    from pygments.util import ClassNotFound

    try:
        pass
    except ImportError:
        return text
    try:
        lexer = get_lexer_by_name(language) if language else get_lexer_for_filename(filename, text)
    except ClassNotFound:
        try:
            lexer = guess_lexer(text)
        except ClassNotFound:
            lexer = TextLexer()
    try:
        return str(highlight(text, lexer, Terminal256Formatter(style=theme)))
    except Exception:
        return text


def render(name: str, text: str, args: argparse.Namespace, color: bool) -> str:
    """Render one file: optional header, numbers, range and highlights."""
    lines: list[str] = text.splitlines()
    start, end = parse_range(args.line_range)
    lo: int = start or 1
    hi: int = len(lines) if end is None else min(end, len(lines))
    body: str = "\n".join(lines[lo - 1 : hi])
    if color and not args.plain:
        body = highlight_text(body + "\n", name, args.language, args.theme).rstrip("\n")
    shown: list[str] = body.splitlines()
    width: int = len(str(hi))
    highlighted: set[int] = set(args.highlight_line)
    out: list[str] = []
    if not args.plain:
        out.append(f"{HEADER_COLOR if color else ''}--- {name} ({len(lines)} lines){RESET if color else ''}")
    for offset, line in enumerate(shown):
        lineno: int = lo + offset
        expanded: str = line.expandtabs(args.tabs)
        if args.plain:
            out.append(expanded)
            continue
        gutter: str = f"{NUM_COLOR}{lineno:>{width}}{RESET} | " if color else f"{lineno:>{width}} | "
        bg: str = HIGHLIGHT_BG if color and lineno in highlighted else ""
        out.append(f"{gutter}{bg}{expanded}{RESET if bg else ''}")
    return "\n".join(out) + "\n"


def read_source(target: str) -> tuple[str, str]:
    """Return (display name, text) for a path or ``-`` (stdin)."""

    if target == "-":
        return "stdin", sys.stdin.read()
    path: Path = Path(target)
    return str(path), path.read_text(encoding="utf-8", errors="replace")


def emit(text: str, paging: str) -> None:
    """Print *text* directly or through a pager."""

    use_pager: bool = paging == "always" or (paging == "auto" and sys.stdout.isatty())
    if use_pager:
        pydoc.pager(text)
    else:
        print(text, end="")


def cmd_view(args: argparse.Namespace) -> int:
    """View one or more files (default: stdin)."""

    from pygments.lexers import get_all_lexers
    from pygments.styles import get_all_styles

    if args.list_themes or args.list_languages:
        try:
            if args.list_themes:
                print("\n".join(sorted(get_all_styles())))
            if args.list_languages:
                print("\n".join(sorted({alias for lexer in get_all_lexers() for alias in lexer[1]})))
            return 0
        except ImportError:
            print("Pygments not installed: pip install Pygments", file=sys.stderr)
            return 1
    color: bool = args.color == "always" or (
        args.color == "auto" and sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
    )
    chunks: list[str] = []
    status: int = 0
    for target in args.files or ["-"]:
        try:
            name, text = read_source(target)
        except OSError as exc:
            print(f"Error: cannot read {target}: {exc}", file=sys.stderr)
            status = 1
            continue
        chunks.append(render(name, text, args, color))
    emit("\n".join(chunks), args.paging)
    return status


def cmd_head(args: argparse.Namespace) -> int:
    """Print the first N lines (or bytes) of a file."""

    path: Path = args.file
    if args.bytes is not None:
        try:
            text: str = path.read_bytes()[: args.bytes].decode("utf-8", errors="replace")
        except OSError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        print(text, end="" if text.endswith("\n") else "\n")
        return 0
    try:
        lines: list[str] = path.read_text(encoding="utf-8", errors="replace").splitlines(True)
    except OSError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print("".join(lines[: args.lines]), end="")
    return 0


def collect(root: Path, recursive: bool) -> list[Path]:
    """Collect files in *root* sorted case-insensitively."""
    paths = rglob(root, "*") if recursive else root.iterdir()
    return sorted((p for p in paths if p.is_file()), key=lambda p: str(p).lower())


def browse_interactive(files: list[Path], preview_lines: int) -> None:
    """Curses file browser (quickview-style): j/k move, q quits."""

    def draw(stdscr: curses.window, index: int) -> None:
        stdscr.clear()
        height, width = stdscr.getmaxyx()
        for row, path in enumerate(files[: height - preview_lines - 2]):
            marker: str = ">" if row == index else " "
            stdscr.addstr(row, 0, f"{marker} {path.name}"[: width - 1])
        if files:
            head: list[str] = files[index].read_text(errors="replace").splitlines()[:preview_lines]
            top: int = max(0, height - preview_lines - 1)
            stdscr.addstr(top, 0, "-" * min(width - 1, 60))
            for i, line in enumerate(head[: preview_lines - 1]):
                stdscr.addstr(top + 1 + i, 0, line[: width - 1])
        stdscr.refresh()

    def run(stdscr: curses.window) -> None:
        index: int = 0
        while True:
            draw(stdscr, index)
            key: int = stdscr.getch()
            if key in (ord("q"), 27):
                return
            if key in (ord("j"), curses.KEY_DOWN):
                index = min(index + 1, len(files) - 1)
            if key in (ord("k"), curses.KEY_UP):
                index = max(index - 1, 0)

    curses.wrapper(run)


def cmd_browse(args: argparse.Namespace) -> int:
    """Page every file in a directory, or open the curses browser."""

    files: list[Path] = collect(args.root, args.recursive)
    if not files:
        print("No files found.")
        return 0
    if args.interactive:
        browse_interactive(files, args.preview_lines)
        return 0
    chunks: list[str] = []
    for path in files:
        try:
            content: str = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            content = f"[Could not read file: {exc}]"
        label: Path = path.relative_to(args.root) if args.root in path.parents else path
        chunks.append(f"\n{'=' * 40}\nFILE: {label}\n{'=' * 40}\n{content}")
    emit("\n".join(chunks), "always" if sys.stdout.isatty() else "never")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="Terminal file viewer / pager.")
    sub = parser.add_subparsers(dest="command", required=True)
    vw = sub.add_parser("view", help="View files with numbers/highlighting")
    vw.add_argument("files", nargs="*", help="Files to view ('-' = stdin)")
    vw.add_argument("-l", "--language", default=None, help="Pygments lexer override")
    vw.add_argument("-t", "--theme", default="monokai", help="Pygments style (default: monokai)")
    vw.add_argument("-p", "--plain", action="store_true", help="No numbers/header/highlighting")
    vw.add_argument("-r", "--line-range", default=None, help="e.g. '30:40', '30:', ':40'")
    vw.add_argument("-H", "--highlight-line", action="append", default=[], type=int, metavar="N")
    vw.add_argument("-P", "--paging", choices=("auto", "always", "never"), default="auto")
    vw.add_argument("-C", "--color", choices=("auto", "always", "never"), default="auto")
    vw.add_argument("-T", "--tabs", type=int, default=4, help="Tab width (default: 4)")
    vw.add_argument("-L", "--list-themes", action="store_true")
    vw.add_argument("-I", "--list-languages", action="store_true")
    vw.set_defaults(handler=cmd_view)
    hd = sub.add_parser("head", help="Print the start of a file")
    hd.add_argument("file", type=Path)
    hd.add_argument("-n", "--lines", type=int, default=10, help="Lines (default: 10)")
    hd.add_argument("-c", "--bytes", type=int, default=None, help="Bytes instead of lines")
    hd.set_defaults(handler=cmd_head)
    br = sub.add_parser("browse", help="Page/browse all files in a directory")
    br.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    br.add_argument("-r", "--recursive", action="store_true")
    br.add_argument("-i", "--interactive", action="store_true", help="Curses browser (j/k/q)")
    br.add_argument("-R", "--preview-lines", type=int, default=PREVIEW_LINES, help="Curses preview lines (default: 20)")
    br.set_defaults(handler=cmd_browse)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
