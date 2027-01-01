#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a bat-style file viewer CLI named pybat that renders text files or stdin with Pygments syntax highlighting, line numbers, a rounded header box, grid rules and git-diff change markers, with optional paging.

## Goal
Display one or more files (default stdin) like the Rust bat crate: pick a lexer by explicit language, filename or content guess; render with a 256-color or truecolor formatter using the chosen theme; optionally restrict to a line range, highlight specific lines, strip decoration, choose decoration subsets, and page long output through the pager. Termux-friendly.

## Interface
- Constants: RESET is the SGR reset sequence (ESC[0m); GRID_COLOR, HEADER_COLOR, LINE_NUM_COLOR, ADDED_COLOR, MODIFIED_COLOR, REMOVED_COLOR are 256-color foreground sequences using codes 238, 81, 244, 150, 222, 203; HIGHLIGHT_BG is a 256-color background sequence using code 236; BOX_H and BOX_V are the horizontal and vertical rule glyphs; BOX_TL, BOX_TR, BOX_BL, BOX_BR are the rounded corner glyphs; ANSI_RE matches any SGR escape sequence.
- dataclass BatConfig (slots): files list, language (None), theme "monokai", show_numbers, show_grid, show_header, show_changes all True, plain False, line_range (tuple of int and optional int, or None), highlight_lines set of ints, paging "auto", tab_width 4, color "auto"; method apply_plain() turns all four show flags off when plain is set.
- GitDiffCalculator(path): builds added and modified line sets and a removed_before mapping (new line number to count of removed lines immediately preceding); methods _compute(), _parse_hunks(diff_text), status_for(line_no) returning added, modified or None, removed_marker(line_no) returning int.
- Printer(config): print_file(path, content) -> str; helpers _get_lexer, _get_formatter, _highlight_lines, _resolve_range, _print_header, _print_line.
- parse_line_range(value) -> tuple[int, int or None]: "30:40" to (30, 40); "30:" to (30, None); ":40" to (1, 40); "50" to (50, 50).
- read_input(path) -> (Path or None, str): a dash reads stdin; a NUL byte within the first 8192 bytes means a binary file, refused with exit 1 and a hint to force plain display; decode utf-8 then retry with replacement on failure; OSError prints a pybat error and exits 1.
- list_languages() and list_themes() print the pygments inventories (lexers sorted case-insensitively with aliases; styles sorted).
- build_arg_parser() (prog "pybat"), config_from_args(args) -> BatConfig, should_page(config, line_count) -> bool, page_output(text), main(argv) -> int.
- CLI: files nargs="*"; -l/--language; -t/--theme default monokai; -p/--plain; -s/--style choices full, plain, numbers, grid, header, changes, default full; -r/--line-range; -H/--highlight-line append, int, default []; -P/--paging choices auto, always, never, default auto; -c/--color choices auto, always, never, default auto; -T/--tabs int with dest tab_width default 4; -L/--list-languages; -i/--list-themes.

## Behavior & Invariants
- Style selection: plain sets plain; numbers, grid, header or changes first clear all four show flags then enable the chosen one; full leaves all on; apply_plain runs after style selection so -p wins.
- Lexers come lazily from pygments with stripnl False and the configured tab size, tried in order: by -l name, by filename with content, by content guess, falling back to the plain text lexer; class-not-found errors are swallowed at each step.
- Formatter: color never disables all coloring (no formatter, no highlighting, and a final pass strips every SGR sequence from the combined output); otherwise load the theme by name with fallback to the default style, choosing the truecolor formatter when COLORTERM contains truecolor or 24bit, else the 256-color formatter.
- Per file: split content into lines; with the header on draw the rounded box header naming the path or STDIN; with only the grid on (header off) draw a full-width horizontal rule; grid mode also draws closing rules. Each rendered line carries: a change-marker column when show_changes (plus for added lines in color 150, tilde for modified in 222, an above-line marker for removed runs in 203, blank otherwise), a right-aligned width-4 line number in color 244 when show_numbers, a vertical bar in color 238 when show_grid, then the highlighted text with background 236 applied for -H lines. The range is clamped to at least 1 and at most the line count.
- Git integration: only when show_changes and a real file; run git -C parent rev-parse --show-toplevel then git -C parent diff --no-color -U0 -- basename, both captured, text mode, 5 second timeout, any failure ignored silently; hunks with both sides map to modified lines, deletions accumulate a removed-run count keyed by the line after the run, pure additions map to added lines.
- Highlighting joins the lines with a trailing newline, runs pygments highlight, and re-splits dropping the empty tail; plain mode or a missing formatter returns the lines unchanged.
- Paging: always always pages, never never; auto pages only when stdout is a tty and the newline count exceeds the terminal height (fallback 100x24). page_output runs PAGER (default less) with -R feeding utf-8 bytes; a missing pager falls back to writing stdout directly.
- No files means stdin; multiple files are rendered sequentially and concatenated. Exit code 0, including for the listing modes.

## Constraints
- Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`.
- Stdlib: argparse, dataclasses, io, os, pathlib, re, shutil, subprocess, sys, typing.
- Third-party (pinned): pygments, using get_lexer_by_name, get_lexer_for_filename, guess_lexer, TextLexer, Terminal256Formatter, TerminalTrueColorFormatter, get_style_by_name, get_all_lexers, get_all_styles, ClassNotFound and highlight; all pygments imports are lazy inside methods.
- Keep the render-into-StringIO design, the ANSI constants as a module-level contract, and the timeout-bounded git probing.
"""

from __future__ import annotations
import argparse
from dataclasses import dataclass, field
import io
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any, TextIO


RESET: str = "\x1b[0m"
GRID_COLOR: str = "\x1b[38;5;238m"
HEADER_COLOR: str = "\x1b[38;5;81m"
LINE_NUM_COLOR: str = "\x1b[38;5;244m"
ADDED_COLOR: str = "\x1b[38;5;150m"
MODIFIED_COLOR: str = "\x1b[38;5;222m"
REMOVED_COLOR: str = "\x1b[38;5;203m"
HIGHLIGHT_BG: str = "\x1b[48;5;236m"

BOX_H, BOX_V = "─", "│"
BOX_TL, BOX_TR, BOX_BL, BOX_BR = "╭", "╮", "╰", "╯"

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


@dataclass(slots=True)
class BatConfig:
    files: list[str] = field(default_factory=list)
    language: str | None = None
    theme: str = "monokai"
    show_numbers: bool = True
    show_grid: bool = True
    show_header: bool = True
    show_changes: bool = True
    plain: bool = False
    line_range: tuple[int, int | None] | None = None
    highlight_lines: set[int] = field(default_factory=set)
    paging: str = "auto"
    tab_width: int = 4
    color: str = "auto"

    def apply_plain(self) -> None:
        if self.plain:
            self.show_numbers = False
            self.show_grid = False
            self.show_header = False
            self.show_changes = False


class GitDiffCalculator:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.added: set[int] = set()
        self.modified: set[int] = set()
        self.removed_before: dict[int, int] = {}
        self._compute()

    def _compute(self) -> None:

        if not shutil.which("git"):
            return

        try:
            top = subprocess.run(
                ["git", "-C", str(self.path.parent), "rev-parse", "--show-toplevel"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if top.returncode != 0:
                return

            result = subprocess.run(
                ["git", "-C", str(self.path.parent), "diff", "--no-color", "-U0", "--", self.path.name],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.stdout:
                self._parse_hunks(result.stdout)
        except Exception:
            pass

    def _parse_hunks(self, diff_text: str) -> None:
        for line in diff_text.splitlines():
            if not line.startswith("@@"):
                continue

            try:
                parts = line.split()
                old_part = parts[1].lstrip("-")
                new_part = parts[2].lstrip("+")

                old_count = int(old_part.split(",")[1]) if "," in old_part else 1
                new_start_s, *rest = new_part.split(",")
                new_start = int(new_start_s)
                new_count = int(rest[0]) if rest else 1
            except (IndexError, ValueError):
                continue

            if old_count > 0 and new_count > 0:
                for i in range(new_count):
                    self.modified.add(new_start + i)
            elif old_count > 0 and new_count == 0:
                key = new_start + 1
                self.removed_before[key] = self.removed_before.get(key, 0) + old_count
            elif old_count == 0 and new_count > 0:
                for i in range(new_count):
                    self.added.add(new_start + i)

    def status_for(self, line_no: int) -> str | None:
        if line_no in self.added:
            return "added"
        if line_no in self.modified:
            return "modified"
        return None

    def removed_marker(self, line_no: int) -> int:
        return self.removed_before.get(line_no, 0)


class Printer:
    def __init__(self, config: BatConfig) -> None:
        self.config = config

    def print_file(self, path: Path | None, content: str) -> str:

        lines = content.splitlines()
        total = len(lines)
        lexer = self._get_lexer(path, content)
        formatter = self._get_formatter()
        git = GitDiffCalculator(path) if path is not None and self.config.show_changes else None
        start, end = self._resolve_range(total)
        width = shutil.get_terminal_size((100, 24)).columns
        out = io.StringIO()

        if self.config.show_header:
            self._print_header(out, path, width)
        elif self.config.show_grid:
            out.write(f"{GRID_COLOR}{BOX_H * width}{RESET}\n")

        highlighted = self._highlight_lines(lines, lexer, formatter)
        for idx in range(start, end + 1):
            if 1 <= idx <= total:
                text = highlighted[idx - 1] if idx - 1 < len(highlighted) else ""
                self._print_line(out, idx, text, git)

        if self.config.show_grid:
            out.write(f"{GRID_COLOR}{BOX_H * width}{RESET}\n")

        return out.getvalue()

    def _get_lexer(self, path: Path | None, content: str) -> Any:

        from pygments.lexers import get_lexer_by_name, get_lexer_for_filename, guess_lexer
        from pygments.lexers.special import TextLexer
        from pygments.util import ClassNotFound

        if self.config.language:
            try:
                return get_lexer_by_name(self.config.language, stripnl=False, tabsize=self.config.tab_width)
            except ClassNotFound:
                pass

        if path is not None:
            try:
                return get_lexer_for_filename(str(path), content, stripnl=False, tabsize=self.config.tab_width)
            except ClassNotFound:
                pass

        try:
            return guess_lexer(content, stripnl=False)
        except ClassNotFound:
            return TextLexer(stripnl=False)

    def _get_formatter(self) -> Any:

        from pygments.formatters.terminal256 import Terminal256Formatter, TerminalTrueColorFormatter
        from pygments.styles import get_style_by_name
        from pygments.util import ClassNotFound

        if self.config.color == "never":
            return None

        try:
            style = get_style_by_name(self.config.theme)
        except ClassNotFound:
            style = get_style_by_name("default")

        colorterm = os.environ.get("COLORTERM", "")
        if "truecolor" in colorterm or "24bit" in colorterm:
            return TerminalTrueColorFormatter(style=style)

        return Terminal256Formatter(style=style)

    def _highlight_lines(self, lines: list[str], lexer: Any, formatter: Any) -> list[str]:

        from pygments import highlight as pyg_highlight

        if self.config.plain or formatter is None:
            return lines

        code = "\n".join(lines) + "\n"
        highlighted = pyg_highlight(code, lexer, formatter).split("\n")
        if highlighted and highlighted[-1] == "":
            highlighted.pop()

        return highlighted

    def _resolve_range(self, total: int) -> tuple[int, int]:
        if self.config.line_range:
            start, end = self.config.line_range
            resolved_end = end if end is not None else total
            return max(1, start), min(total, resolved_end)

        return 1, total

    def _print_header(self, out: TextIO, path: Path | None, width: int) -> None:
        name = str(path) if path is not None else "STDIN"
        title = f" {name} "
        left = BOX_H * 2
        right = BOX_H * max(width - len(left) - len(title) - 2, 0)

        out.write(f"{GRID_COLOR}{BOX_TL}{left}{RESET}{HEADER_COLOR}{title}{RESET}{GRID_COLOR}{right}{BOX_TR}{RESET}\n")

    def _print_line(self, out: TextIO, line_no: int, text: str, git: GitDiffCalculator | None) -> None:
        prefix_parts: list[str] = []

        if self.config.show_changes:
            marker, color = " ", ""
            if git is not None:
                if git.removed_marker(line_no):
                    marker, color = "‾", REMOVED_COLOR
                else:
                    status = git.status_for(line_no)
                    if status == "added":
                        marker, color = "+", ADDED_COLOR
                    elif status == "modified":
                        marker, color = "~", MODIFIED_COLOR

            prefix_parts.append(f"{color}{marker}{RESET}" if color else marker)

        if self.config.show_numbers:
            prefix_parts.append(f"{LINE_NUM_COLOR}{line_no:>4}{RESET}")

        if self.config.show_grid:
            prefix_parts.append(f"{GRID_COLOR}{BOX_V}{RESET}")

        prefix = " ".join(prefix_parts)
        line_out = f"{HIGHLIGHT_BG}{text}{RESET}" if line_no in self.config.highlight_lines else text

        if prefix:
            out.write(f"{prefix} {line_out}\n")
        else:
            out.write(f"{line_out}\n")


def parse_line_range(value: str) -> tuple[int, int | None]:
    if ":" in value:
        start, end = value.split(":", 1)
        return (int(start) if start else 1, int(end) if end else None)

    line = int(value)
    return line, line


def read_input(path: str) -> tuple[Path | None, str]:

    if path == "-":
        return None, sys.stdin.read()

    file_path = Path(path)
    try:
        data = file_path.read_bytes()
    except OSError as error:
        print(f"pybat: {path}: {error}", file=sys.stderr)
        raise SystemExit(1) from error

    if b"\x00" in data[:8192]:
        print(f"pybat: {path}: binary file detected, use --plain to force display", file=sys.stderr)
        raise SystemExit(1)

    try:
        return file_path, data.decode("utf-8")
    except UnicodeDecodeError:
        return file_path, data.decode("utf-8", errors="replace")


def list_languages() -> None:

    from pygments.lexers import get_all_lexers

    for name, aliases, _, _ in sorted(get_all_lexers(), key=lambda item: item[0].lower()):
        print(f"{name:30} {', '.join(aliases)}")


def list_themes() -> None:

    from pygments.styles import get_all_styles

    for style in sorted(get_all_styles()):
        print(style)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pybat", description=("A Python port of the Rust `bat` crate — cat clone with syntax highlighting.")
    )
    parser.add_argument("files", nargs="*", help="Files to display (use '-' for stdin)")
    parser.add_argument("-l", "--language", help="Set the language for syntax highlighting")
    parser.add_argument("-t", "--theme", default="monokai", help="Color theme (see --list-themes)")
    parser.add_argument(
        "-p", "--plain", action="store_true", help="Plain output: no line numbers, header, grid or git markers"
    )
    parser.add_argument(
        "-s",
        "--style",
        default="full",
        choices=["full", "plain", "numbers", "grid", "header", "changes"],
        help="Output style",
    )
    parser.add_argument("-r", "--line-range", help="Only show given line range, e.g. '30:40', '30:', ':40'")
    parser.add_argument(
        "-H", "--highlight-line", action="append", default=[], type=int, help="Highlight a specific line (repeatable)"
    )
    parser.add_argument("-P", "--paging", default="auto", choices=["auto", "always", "never"])
    parser.add_argument("-c", "--color", default="auto", choices=["auto", "always", "never"])
    parser.add_argument("-T", "--tabs", type=int, default=4, dest="tab_width")
    parser.add_argument("-L", "--list-languages", action="store_true")
    parser.add_argument("-i", "--list-themes", action="store_true")

    return parser


def config_from_args(args: argparse.Namespace) -> BatConfig:
    config = BatConfig(
        files=args.files,
        language=args.language,
        theme=args.theme,
        paging=args.paging,
        tab_width=args.tab_width,
        color=args.color,
        plain=args.plain,
        highlight_lines=set(args.highlight_line),
    )

    style_reset = {"show_numbers": False, "show_grid": False, "show_header": False, "show_changes": False}

    if args.style == "plain":
        config.plain = True
    elif args.style in ("numbers", "grid", "header", "changes"):
        for name, value in style_reset.items():
            setattr(config, name, value)
        setattr(config, f"show_{args.style}", True)

    config.apply_plain()

    if args.line_range:
        config.line_range = parse_line_range(args.line_range)

    return config


def should_page(config: BatConfig, line_count: int) -> bool:

    if config.paging == "always":
        return True
    if config.paging == "never":
        return False
    if not sys.stdout.isatty():
        return False

    return line_count > shutil.get_terminal_size((100, 24)).lines


def page_output(text: str) -> None:

    pager = os.environ.get("PAGER", "less")
    try:
        process = subprocess.Popen([pager, "-R"], stdin=subprocess.PIPE)
        process.communicate(text.encode("utf-8"))
    except FileNotFoundError:
        sys.stdout.write(text)


def main(argv: list[str] | None = None) -> int:

    args = build_arg_parser().parse_args(argv)

    if args.list_languages:
        list_languages()
        return 0
    if args.list_themes:
        list_themes()
        return 0

    if not args.files:
        args.files = ["-"]

    config = config_from_args(args)
    printer = Printer(config)

    chunks: list[str] = []
    for file_name in config.files:
        path, content = read_input(file_name)
        chunks.append(printer.print_file(path, content))

    final_text = "".join(chunks)
    if config.color == "never":
        final_text = ANSI_RE.sub("", final_text)

    if should_page(config, final_text.count("\n")):
        page_output(final_text)
    else:
        sys.stdout.write(final_text)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
