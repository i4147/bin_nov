#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a curses-based quick viewer: page through the files of the current directory showing a header and the first lines of each file.

## Interface
- LINES_PER_FILE = 20.
- list_files() -> list[Path]: top-level regular files of the cwd sorted case-insensitively by name.
- head_lines(path, n: int) -> list[str]: the first n lines read utf-8 errors=replace, right-stripped of the trailing newline; stop early at EOF; any read failure returns a single line "[Error reading file: <e>]".
- init_colors() -> None: start colors, use the default background (-1), pairs: 1 cyan, 2 green, 3 yellow, 4 red.
- draw(stdscr, files: list[Path], idx: int) -> None: full clear; header on row 0 as "File <idx+1>/<total>: <name>" in cyan bold; up to LINES_PER_FILE content lines starting at row 2 in green, with lines starting "[Error" in red, each truncated to screen width minus one and stopping above the last row; footer on the last row "PgDown: next | PgUp: prev | q: quit" in yellow; refresh.
- main(stdscr) -> None: hide the cursor, enable keypad, init colors. No files: show "No files in directory.", wait for one key, return. Loop on getch: q or Q quits; Next-Page moves down when possible; Previous-Page moves up when possible; every move redraws.

## Behavior & Invariants
Entry point: curses.wrapper(main) inside the main guard, so the terminal is restored on exit. Input handling is entirely through curses keys; there is no argparse.

## Constraints
; from __future__ import annotations; stdlib only: curses, pathlib (curses requires a terminal, available in the Termux Python build).
"""

from __future__ import annotations
import curses
from pathlib import Path


LINES_PER_FILE = 20


def list_files() -> list[Path]:
    return sorted([p for p in Path().iterdir() if p.is_file()], key=lambda p: p.name.lower())


def head_lines(path, n: int):
    lines = []
    try:
        with Path(path).open(encoding="utf-8", errors="replace") as f:
            for _ in range(n):
                line = f.readline()
                if not line:
                    break
                lines.append(line.rstrip("\n"))
    except Exception as e:
        lines = [f"[Error reading file: {e}]"]
    return lines


def init_colors() -> None:
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_CYAN, -1)
    curses.init_pair(2, curses.COLOR_GREEN, -1)
    curses.init_pair(3, curses.COLOR_YELLOW, -1)
    curses.init_pair(4, curses.COLOR_RED, -1)


def draw(stdscr, files: list[Path], idx: int) -> None:
    stdscr.clear()
    h, w = stdscr.getmaxyx()
    header = f"File {idx + 1}/{len(files)}: {files[idx].name}"
    stdscr.attron(curses.color_pair(1) | curses.A_BOLD)
    stdscr.addnstr(0, 0, header, w - 1)
    stdscr.attroff(curses.color_pair(1) | curses.A_BOLD)
    lines = head_lines(files[idx], LINES_PER_FILE)
    for i, line in enumerate(lines, start=2):
        if i >= h - 1:
            break
        if line.startswith("[Error"):
            stdscr.attron(curses.color_pair(4))
            stdscr.addnstr(i, 0, line, w - 1)
            stdscr.attroff(curses.color_pair(4))
        else:
            stdscr.attron(curses.color_pair(2))
            stdscr.addnstr(i, 0, line, w - 1)
            stdscr.attroff(curses.color_pair(2))
    footer = "PgDown: next | PgUp: prev | q: quit"
    stdscr.attron(curses.color_pair(3))
    stdscr.addnstr(h - 1, 0, footer, w - 1)
    stdscr.attroff(curses.color_pair(3))
    stdscr.refresh()


def main(stdscr) -> None:
    curses.curs_set(0)
    stdscr.keypad(True)
    init_colors()
    files = list_files()
    if not files:
        stdscr.addstr(0, 0, "No files in directory.")
        stdscr.getch()
        return
    idx = 0
    draw(stdscr, files, idx)
    while True:
        key = stdscr.getch()
        if key in {ord("q"), ord("Q")}:
            break
        if key == curses.KEY_NPAGE:
            if idx < len(files) - 1:
                idx += 1
                draw(stdscr, files, idx)
        elif key == curses.KEY_PPAGE and idx > 0:
            idx -= 1
            draw(stdscr, files, idx)


if __name__ == "__main__":
    curses.wrapper(main)
