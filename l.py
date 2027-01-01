#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a compact directory lister that prints each file with right-aligned size and modification-time columns, sorted by time or size, with optional ANSI coloring.

## Goal
Walk a directory tree (pruning excluded names), collect regular files and symlinks, sort ascending by modification time or size (reversible), and print one line per entry: a 25-wide name column (truncated to 24 characters), a 9-wide size column, and an HH:MM time. Colors appear only when stdout is a TTY unless --no-color.

## Interface
Constants: DEFAULT_EXCLUDES = frozenset of .mypy_cache, .ruff_cache, .git, __pycache__; UNITS = (B, K, M, G, T, P); SIZE_WIDTH = 9; NAME_WIDTH = 25; RESET and the four color codes are ANSI SGR sequences using blink (parameter 05) with colors 94 for names, 95 for symlinks, 96 for sizes, 93 for times, and reset 0; EPILOG is a multi-line examples block using %(prog)s.
- Entry(NamedTuple) with fields in order: mtime: float, name: str, size: int, is_link: bool.
- human_size(num: int) -> str: values below 1024 render as the bare integer with no suffix; larger values divide by 1024 progressively and render with one decimal plus unit K, M, G, or T, with P as the terminal unit for anything larger.
- collect(root: Path, excludes: frozenset[str]) -> list[Entry]: os.walk with in-place dirnames pruning so excluded trees are never entered; skip excluded file names; os.lstat so links are never followed; vanished or unreadable entries are skipped; symlinks are recorded with size -1 and is_link True, regular files with their size.
- paint(text: str, code: str, enabled: bool) -> str: wrap with code and RESET when enabled.
- render(entry: Entry, color: bool) -> str: name truncated to 24 characters then ljust(NAME_WIDTH); symlinks show a right-justified "symlink" and use the link color for both columns; other files show human_size right-justified with the name and size colors; the time uses strftime("%H:%M") in the time color; columns separated by single spaces.
- build_parser() -> argparse.ArgumentParser; main(argv: list[str] | None = None) -> int.

## CLI contract
Positional directory (nargs "?", default ".", type Path). -x/--exclude (action append, default [], metavar NAME): extra file or directory name to skip, repeatable. -s/--sort (choices time, size; default time). -r/--reverse (store_true). --no-color (store_true). A non-directory input is a usage error via parser.error("not a directory: {root}"). Excludes merge DEFAULT_EXCLUDES with the -x names; size sort treats symlinks as 0.

## Behavior & Invariants
- Color is enabled only when sys.stdout.isatty() and --no-color is absent.
- The whole listing is emitted as a single stdout write, lines joined by newlines with a trailing newline; an empty result writes nothing. BrokenPipeError (output piped into a reader such as head that exited early) closes stderr and still returns 0.
- Return 0.

## Constraints
; from __future__ import annotations; stdlib only: argparse, datetime, os, pathlib, stat, sys, typing (NamedTuple).
"""

from __future__ import annotations
import argparse
from datetime import datetime
import os
from pathlib import Path
import stat
import sys
from typing import NamedTuple


DEFAULT_EXCLUDES = frozenset({".mypy_cache", ".ruff_cache", ".git", "__pycache__"})
UNITS = ("B", "K", "M", "G", "T", "P")
SIZE_WIDTH = 9
NAME_WIDTH = 25
RESET = "\x1b[0m"
COLOR_NAME = "\x1b[05;94m"
COLOR_LINK = "\x1b[05;95m"
COLOR_SIZE = "\x1b[05;96m"
COLOR_TIME = "\x1b[05;93m"

EPILOG = """\
examples:
  %(prog)s                           list the current directory, oldest first
  %(prog)s -s size                   sort by size, smallest first
  %(prog)s -s size -r                sort by size, largest first
  %(prog)s ~/projects -x build       skip extra directory names
  %(prog)s -r --no-color > list.txt  newest first, plain text for a file
"""


class Entry(NamedTuple):
    mtime: float
    name: str
    size: int
    is_link: bool


def human_size(num: int) -> str:
    """Return a compact size such as 512B, 3.4K, or 1.2G."""
    size = float(num)
    for unit in UNITS:
        if size < 1024 or unit == UNITS[-1]:
            return str(num) if unit == "B" else f"{size:.1f}{unit}"
        size /= 1024
    return str(num)


def collect(root: Path, excludes: frozenset[str]) -> list[Entry]:
    """Walk root, pruning excluded directories, and gather file and symlink records."""
    entries: list[Entry] = []
    for dirpath, dirnames, filenames in os.walk(root):
        # Pruning in place stops os.walk from ever entering excluded trees.
        dirnames[:] = [d for d in dirnames if d not in excludes]
        for name in filenames:
            if name in excludes:
                continue
            try:
                st = os.lstat(os.path.join(dirpath, name))
            except OSError:
                continue  # file vanished or is unreadable; skip it
            if stat.S_ISLNK(st.st_mode):
                entries.append(Entry(st.st_mtime, name, -1, True))
            elif stat.S_ISREG(st.st_mode):
                entries.append(Entry(st.st_mtime, name, st.st_size, False))
    return entries


def paint(text: str, code: str, enabled: bool) -> str:
    return f"{code}{text}{RESET}" if enabled else text


def render(entry: Entry, color: bool) -> str:
    """Format one record as name, size, and time columns."""
    name = entry.name[:24].ljust(NAME_WIDTH)
    if entry.is_link:
        size = "symlink".rjust(SIZE_WIDTH)
        name_code = size_code = COLOR_LINK
    else:
        size = human_size(entry.size).rjust(SIZE_WIDTH)
        name_code, size_code = COLOR_NAME, COLOR_SIZE
    mtime = datetime.fromtimestamp(entry.mtime).strftime("%H:%M")
    return f"{paint(name, name_code, color)} {paint(size, size_code, color)} {paint(mtime, COLOR_TIME, color)}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="List files by modification time or size.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "directory", nargs="?", default=".", type=Path, help="directory to scan (default: current directory)"
    )
    parser.add_argument(
        "-x",
        "--exclude",
        action="append",
        default=[],
        metavar="NAME",
        help="extra file or directory name to skip (repeatable)",
    )
    parser.add_argument(
        "-s",
        "--sort",
        choices=("time", "size"),
        default="time",
        help="sort key: modification time or file size (default: time)",
    )
    parser.add_argument("-r", "--reverse", action="store_true", help="reverse the sort order (default: ascending)")
    parser.add_argument("--no-color", action="store_true", help="disable ANSI colors")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    root: Path = args.directory
    if not root.is_dir():
        parser.error(f"not a directory: {root}")

    excludes = DEFAULT_EXCLUDES | frozenset(args.exclude)
    entries = collect(root, excludes)

    if args.sort == "size":

        def key(e: Entry) -> int:
            return 0 if e.is_link else e.size

    else:

        def key(e: Entry) -> float:
            return e.mtime

    entries.sort(key=key, reverse=args.reverse)

    color = sys.stdout.isatty() and not args.no_color
    output = "\n".join(render(e, color) for e in entries)
    if output:
        try:
            sys.stdout.write(output + "\n")
        except BrokenPipeError:
            # Output was piped into a command such as head that exited early.
            sys.stderr.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
