#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations
import argparse
from dataclasses import dataclass, field
from pathlib import Path
import re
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
        import shutil
        import subprocess

        if not shutil.which("git"):
            return

        try:
            top = subprocess.run(
                [
                    "git",
                    "-C",
                    str(self.path.parent),
                    "rev-parse",
                    "--show-toplevel",
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if top.returncode != 0:
                return

            result = subprocess.run(
                [
                    "git",
                    "-C",
                    str(self.path.parent),
                    "diff",
                    "--no-color",
                    "-U0",
                    "--",
                    self.path.name,
                ],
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
        import io
        import shutil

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
                return get_lexer_by_name(
                    self.config.language,
                    stripnl=False,
                    tabsize=self.config.tab_width,
                )
            except ClassNotFound:
                pass

        if path is not None:
            try:
                return get_lexer_for_filename(
                    str(path),
                    content,
                    stripnl=False,
                    tabsize=self.config.tab_width,
                )
            except ClassNotFound:
                pass

        try:
            return guess_lexer(content, stripnl=False)
        except ClassNotFound:
            return TextLexer(stripnl=False)

    def _get_formatter(self) -> Any:
        import os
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

    def _highlight_lines(
        self,
        lines: list[str],
        lexer: Any,
        formatter: Any,
    ) -> list[str]:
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

    def _print_header(
        self,
        out: TextIO,
        path: Path | None,
        width: int,
    ) -> None:
        name = str(path) if path is not None else "STDIN"
        title = f" {name} "
        left = BOX_H * 2
        right = BOX_H * max(width - len(left) - len(title) - 2, 0)

        out.write(f"{GRID_COLOR}{BOX_TL}{left}{RESET}{HEADER_COLOR}{title}{RESET}{GRID_COLOR}{right}{BOX_TR}{RESET}\n")

    def _print_line(
        self,
        out: TextIO,
        line_no: int,
        text: str,
        git: GitDiffCalculator | None,
    ) -> None:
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
    import sys

    if path == "-":
        return None, sys.stdin.read()

    file_path = Path(path)
    try:
        data = file_path.read_bytes()
    except OSError as error:
        print(f"pybat: {path}: {error}", file=sys.stderr)
        raise SystemExit(1) from error

    if b"\x00" in data[:8192]:
        print(
            f"pybat: {path}: binary file detected, use --plain to force display",
            file=sys.stderr,
        )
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
        prog="pybat",
        description=("A Python port of the Rust `bat` crate — cat clone with syntax highlighting."),
    )
    parser.add_argument("files", nargs="*", help="Files to display (use '-' for stdin)")
    parser.add_argument("-l", "--language", help="Set the language for syntax highlighting")
    parser.add_argument("-t", "--theme", default="monokai", help="Color theme (see --list-themes)")
    parser.add_argument(
        "-p",
        "--plain",
        action="store_true",
        help="Plain output: no line numbers, header, grid or git markers",
    )
    parser.add_argument(
        "-s",
        "--style",
        default="full",
        choices=["full", "plain", "numbers", "grid", "header", "changes"],
        help="Output style",
    )
    parser.add_argument(
        "-r",
        "--line-range",
        help="Only show given line range, e.g. '30:40', '30:', ':40'",
    )
    parser.add_argument(
        "-H",
        "--highlight-line",
        action="append",
        default=[],
        type=int,
        help="Highlight a specific line (repeatable)",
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

    style_reset = {
        "show_numbers": False,
        "show_grid": False,
        "show_header": False,
        "show_changes": False,
    }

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
    import shutil
    import sys

    if config.paging == "always":
        return True
    if config.paging == "never":
        return False
    if not sys.stdout.isatty():
        return False

    return line_count > shutil.get_terminal_size((100, 24)).lines


def page_output(text: str) -> None:
    import os
    import subprocess
    import sys

    pager = os.environ.get("PAGER", "less")
    try:
        process = subprocess.Popen([pager, "-R"], stdin=subprocess.PIPE)
        process.communicate(text.encode("utf-8"))
    except FileNotFoundError:
        sys.stdout.write(text)


def main(argv: list[str] | None = None) -> int:
    import sys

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
