#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement lst.py, a Termux script that prints a compact, mtime-sorted directory listing with colored columns.

## Goal
List every entry of the current directory sorted by modification time, showing the name, a human-readable size (or a symlink marker), and the modification time as HH:MM.

## Interface
No functions; all logic sits inside the "__main__" guard. ; from __future__ import annotations; stdlib datetime and pathlib plus dh.

## Behavior
- Sort the cwd entries by st_mtime ascending.
- Per entry compute the time as datetime.datetime.fromtimestamp(st_mtime) formatted "%H:%M".
- Size column: symlinks print the literal field " symlink " (spaces included); regular files and directories print dh.fsz(dh.gsz(path)) padded to a nine-character right-aligned column by prefixing spaces (applies when the rendered length is 3 through 8; other lengths print unpadded).
- Each row is printed with dh.cprint using the pattern: the name truncated to 24 characters in a 25-wide field colored blue with a trailing space, then the size colored cyan with a trailing space, then the time colored yellow ending the line.

## Constraints
dh helpers: gsz(path) recursive size in bytes; fsz(n) human-readable size string; cprint(text, color, end=...) colored print accepting color positionally or by keyword and supporting end. Dangling symlinks crash on stat during sorting (unhandled).
"""

from __future__ import annotations
import datetime
from pathlib import Path

from dh import cprint, fsz, gsz


if __name__ == "__main__":
    cwd = Path.cwd()
    for path in sorted(cwd.glob("*"), key=lambda e: e.stat().st_mtime):
        mtime = datetime.datetime.fromtimestamp(path.stat().st_mtime).strftime("%H:%M")
        if path.is_symlink():
            sz = " symlink "
        elif path.is_file() or path.is_dir():
            sz = str(fsz(gsz(path)))
            match len(sz):
                case 3:
                    sz = "      " + sz
                case 4:
                    sz = "     " + sz
                case 5:
                    sz = "    " + sz
                case 6:
                    sz = "   " + sz
                case 7:
                    sz = "  " + sz
                case 8:
                    sz = " " + sz
        cprint(f"{path.name[:24]:25}", "blue", end=" ")
        cprint(f"{sz}", color="cyan", end=" ")
        cprint(f"{mtime}", color="yellow")
