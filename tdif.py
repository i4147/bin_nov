#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Textual TUI diff viewer that compares two files and renders their differences side by side with line numbers, colored line types and simple search highlighting.

## Goal
Terminal app that reads two text files, computes a line diff with difflib, and shows both sides in two half-width scrollable panels: left = file1, right = file2. The output is an interactive TUI, not stdout.

## Interface
- class DiffLine(Static): __init__(self, text: str, line_type: str, line_num: int | None = None). Stores raw_text, line_type, line_num. Display text is a 4-character right-aligned line number (4 spaces when None) followed by a marker column: context lines get two spaces, minus/plus/question types get " - ", " + ", " ? ", anything else three spaces; every "[" in the text is escaped to "[]" so Textual markup stays literal. Styling via textual Color: context dark grey background with light grey text; minus dark red background with pink text; plus dark green background with light green text; question olive background with yellow text.
- class DiffPanel(ScrollableContainer): __init__(self, title: str, lines: list[tuple[str, str, int]]). compose yields a bold Label with the title (classes "panel-title") then one DiffLine per tuple; on_mount makes the panel and its children focusable.
- class DiffViewerApp(App): __init__(self, file1: str, file2: str). CSS must style the Screen with $surface, the panel title bar with $primary, DiffPanel at 50 percent width and full height with a solid $primary border (double $secondary when focused), one-line DiffLine rows, a Horizontal of height 1fr, tinted Header and Footer. BINDINGS: q and ctrl+c quit, f1 toggles panel focus, / opens search, n goes to the next result.
- read_file(path: Path) -> list[str]: utf-8 first, latin-1 fallback; any failure notifies with severity "error" and returns [].
- compute_diff() -> None: strip trailing newlines, run difflib.Differ().compare; per output line record (content, type, number): context increments both counters; minus lines increment only the left counter and append an empty placeholder tuple to the right; plus lines the reverse; question lines appear on both sides without numbers.
- compose(): Header, a Horizontal holding DiffPanel(str(file1), left_lines) and DiffPanel(str(file2), right_lines), Footer; compute_diff runs while composing, before the panels are built. on_mount focuses the first panel.
- action_toggle_panel: cycles focus between the two panels (wrapping); focuses the first panel when nothing is focused.
- action_search: pushes a screen registered under the name "input" whose callback stores a non-empty term and calls highlight_search_results, which clears previous highlights and paints every DiffLine whose raw_text contains the term case-insensitively with a blue-violet background.
- action_next_search: notify "Next search result (feature not fully implemented)".
- main() -> int: argparse, description "Compare two files and show their differences", RawDescriptionHelpFormatter, an examples epilog using %(prog)s; positionals file1 and file2 ("First file to compare" / "Second file to compare"). A missing file prints Error: File '<path>' does not exist and returns 1; otherwise run the app and return 0. Guard: raise SystemExit(main()).

## Behavior & Invariants
Unreadable files become empty sides rather than crashes (the error surfaces via notify). Rendering is deterministic for identical inputs.

## Known Issues
The original pushed a screen named "input" without ever registering one, so pressing / fails at runtime; an implementation must provide that screen (a modal with a text input, title "Search", instructions "Enter text to search for:") that invokes the callback with the submitted text.

## Constraints
; from __future__ import annotations. Stdlib: argparse, difflib, pathlib, typing. Third-party: textual (App, ComposeResult, containers Horizontal and ScrollableContainer, widgets Footer, Header, Label, Static, color Color).
"""

from __future__ import annotations
import argparse
import difflib
from pathlib import Path
from typing import ClassVar

from textual.app import App, ComposeResult
from textual.containers import Horizontal, ScrollableContainer
from textual.widgets import Footer, Header, Label, Static


class DiffLine(Static):
    def __init__(self, text: str, line_type: str, line_num: int | None = None) -> None:
        self.raw_text = text
        self.line_type = line_type
        self.line_num = line_num
        display_text = self._create_display_text()
        super().__init__(display_text)
        self._apply_styling()

    def _create_display_text(self) -> str:
        prefix = f"{self.line_num:4d}" if self.line_num is not None else "    "
        safe_text = self.raw_text.replace("[", "[]")
        if self.line_type == " ":
            return f"{prefix}  {safe_text}"
        if self.line_type == "-":
            return f"{prefix} - {safe_text}"
        if self.line_type == "+":
            return f"{prefix} + {safe_text}"
        if self.line_type == "?":
            return f"{prefix} ? {safe_text}"
        return f"{prefix}   {safe_text}"

    def _apply_styling(self) -> None:
        from textual.color import Color

        if self.line_type == " ":
            self.styles.background = Color(30, 30, 30)
            self.styles.color = Color(200, 200, 200)
        elif self.line_type == "-":
            self.styles.background = Color(80, 30, 30)
            self.styles.color = Color(255, 150, 150)
        elif self.line_type == "+":
            self.styles.background = Color(30, 80, 30)
            self.styles.color = Color(150, 255, 150)
        elif self.line_type == "?":
            self.styles.background = Color(60, 60, 30)
            self.styles.color = Color(255, 255, 150)


class DiffPanel(ScrollableContainer):
    def __init__(self, title: str, lines: list[tuple[str, str, int]]) -> None:
        super().__init__()
        self.panel_title = title
        self.lines = lines

    def compose(self) -> ComposeResult:
        yield Label(f"[bold]{self.panel_title}[/bold]", classes="panel-title")
        for text, line_type, line_num in self.lines:
            yield DiffLine(text, line_type, line_num)

    def on_mount(self) -> None:
        self.can_focus = True
        self.can_focus_children = True


class DiffViewerApp(App):
    CSS = """
    Screen {
        background: $surface;
    }
    .panel-title {
        padding: 1;
        text-align: center;
        background: $primary;
        color: $text;
        text-style: bold;
        width: 100%;
    }
    DiffPanel {
        border: solid $primary;
        height: 100%;
        width: 50%;
        overflow-y: auto;
    }
    DiffPanel:focus {
        border: double $secondary;
    }
    DiffLine {
        padding: 0 1;
        width: 100%;
        height: 1;
    }
    Horizontal {
        height: 1fr;
    }
    Header {
        background: $primary-lighten-1;
    }
    Footer {
        background: $primary-darken-1;
    }
    """
    BINDINGS: ClassVar = [
        ("q", "quit", "Quit"),
        ("f1", "toggle_panel", "Focus Next Panel"),
        ("ctrl+c", "quit", "Quit"),
        ("/", "search", "Search"),
        ("n", "next_search", "Next Result"),
    ]

    def __init__(self, file1: str, file2: str) -> None:
        super().__init__()
        self.file1 = Path(file1)
        self.file2 = Path(file2)
        self.left_lines = []
        self.right_lines = []
        self.search_term = ""
        self.search_results = []

    def read_file(self, path: Path) -> list[str]:
        try:
            with Path(path).open(encoding="utf-8") as f:
                return f.readlines()
        except UnicodeDecodeError:
            try:
                with Path(path).open(encoding="latin-1") as f:
                    return f.readlines()
            except Exception as e:
                self.notify(f"Error reading {path}: {e}", severity="error")
                return []
        except Exception as e:
            self.notify(f"Error reading {path}: {e}", severity="error")
            return []

    def compute_diff(self) -> None:
        lines1 = self.read_file(self.file1)
        lines2 = self.read_file(self.file2)
        lines1 = [line.rstrip("\n") for line in lines1]
        lines2 = [line.rstrip("\n") for line in lines2]
        differ = difflib.Differ()
        diff = list(differ.compare(lines1, lines2))
        left_line_num = 0
        right_line_num = 0
        for line in diff:
            line_type = line[0] if line else " "
            content = line[2:] if len(line) > 2 else ""
            if line_type == " ":
                left_line_num += 1
                right_line_num += 1
                self.left_lines.append((content, line_type, left_line_num))
                self.right_lines.append((content, line_type, right_line_num))
            elif line_type == "-":
                left_line_num += 1
                self.left_lines.append((content, line_type, left_line_num))
                self.right_lines.append(("", " ", None))
            elif line_type == "+":
                right_line_num += 1
                self.left_lines.append(("", " ", None))
                self.right_lines.append((content, line_type, right_line_num))
            elif line_type == "?":
                self.left_lines.append((content, line_type, None))
                self.right_lines.append((content, line_type, None))

    def compose(self) -> ComposeResult:
        yield Header()
        self.compute_diff()
        with Horizontal():
            left_panel = DiffPanel(str(self.file1), self.left_lines)
            right_panel = DiffPanel(str(self.file2), self.right_lines)
            yield left_panel
            yield right_panel
        yield Footer()

    def on_mount(self) -> None:
        panels = self.query(DiffPanel)
        if panels:
            panels.first().focus()

    def action_toggle_panel(self) -> None:
        current = self.focused
        if current and isinstance(current, DiffPanel):
            panels = list(self.query(DiffPanel))
            for i, panel in enumerate(panels):
                if panel == current:
                    next_panel = panels[(i + 1) % len(panels)]
                    next_panel.focus()
                    break
        else:
            panels = self.query(DiffPanel)
            if panels:
                panels.first().focus()

    def action_search(self) -> None:
        def on_input(submitted_text: str) -> None:
            if submitted_text:
                self.search_term = submitted_text
                self.highlight_search_results()

        self.push_screen("input", on_input, title="Search", instructions="Enter text to search for:")

    def highlight_search_results(self) -> None:
        from textual.color import Color

        if not self.search_term:
            return
        for line in self.query(DiffLine):
            line.styles.background = None
        for line in self.query(DiffLine):
            if self.search_term.lower() in line.raw_text.lower():
                line.styles.background = Color(70, 70, 150)

    def action_next_search(self) -> None:
        self.notify("Next search result (feature not fully implemented)")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compare two files and show their differences",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s file1.txt file2.txt
  %(prog)s --help
        """,
    )
    parser.add_argument("file1", help="First file to compare")
    parser.add_argument("file2", help="Second file to compare")
    args = parser.parse_args()
    file1 = Path(args.file1)
    file2 = Path(args.file2)
    if not file1.exists():
        print(f"Error: File '{file1}' does not exist")
        return 1
    if not file2.exists():
        print(f"Error: File '{file2}' does not exist")
        return 1
    app = DiffViewerApp(str(file1), str(file2))
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
