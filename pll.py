#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement pll.py, a Termux CLI tool that lists the current directory's entries in colorized columns with recursive sizes, largest or smallest first.

## Goal
Print every entry of the current working directory: first all non-directories ordered by their stat size (ascending by default, descending when -r is passed anywhere in argv), then all directories ordered by name. Each row shows a 25-character-wide name column, a right-aligned recursive size, and the change time as HH:MM. Pure display tool; no exit codes.

## Interface
- REVERSE: bool, module constant, True when the literal string "-r" appears in sys.argv.
- gsz(path: str | Path) -> int: recursive byte size. Regular files return their lstat size. OSError on the path itself returns 0. Symlinks and non-directories return 0. Directories are summed iteratively with os.scandir and an explicit stack: symlinks are never followed, per-entry OSErrors are skipped, file sizes come from stat with follow_symlinks False, subdirectories are pushed for later scanning.
- fsz(sz: float) -> str: human size. Input coerced via abs(int(sz)); 0 returns "0 B". Otherwise pick unit index i = min((bit_length of the integer minus 1) // 10, 4) over units ("", K, M, G, T), divide by 1024 to the power i, and return a string formatted with three decimals followed by a space, the unit letter, and "B" (for example 1024 becomes "1.000 KB").
- Entry logic sits under the main guard (no main() function).

## Behavior and Invariants
Sorting uses each entry's stat size; entries that vanish before display are skipped. Rows are printed with ANSI SGR escapes: directories get a blinking bright-blue name, regular files a blue name built from the first 20 characters of the stem plus the full suffix, symlinks a blinking bright-magenta name with no size column of their own. The size field is printed in blinking bright-cyan, padded with leading spaces so it occupies 9 characters (lengths 3 through 8 get 6 down to 1 leading spaces); directory sizes get 2 or 1 leading spaces for lengths 7 and 8. The time column is printed in blinking bright-yellow. Change time comes from st_ctime via datetime.fromtimestamp.

## Constraints
; from __future__ import annotations. Stdlib only: datetime, os, pathlib, stat, sys.

## Known Issues
The original reused one size variable across rows, so a symlink row could print the previous row's size; the correct behavior is an empty size field for symlink rows.
"""

from __future__ import annotations
import datetime as dt
import os
from pathlib import Path
import stat
import sys


REVERSE: bool = "-r" in sys.argv


def gsz(path: str | Path) -> int:

    path = Path(path)
    try:
        st = path.lstat()
    except OSError:
        return 0
    if stat.S_ISREG(st.st_mode):
        return st.st_size
    if not stat.S_ISDIR(st.st_mode) or path.is_symlink():
        return 0
    total = 0
    stack = [path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        # Never follow symlinks
                        if entry.is_symlink():
                            continue
                        if entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                        elif entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def fsz(sz: float) -> str:
    sz = abs(int(sz))
    units = ("", "K", "M", "G", "T")
    if sz == 0:
        return "0 B"
    i = min(int(int(sz).bit_length() - 1) // 10, len(units) - 1)
    sz /= 1024**i
    return f"{sz:.3f} {units[i]}B"


if __name__ == "__main__":
    cwd = Path.cwd()
    dirz = []
    otherz = []
    sz = ""
    for path in sorted(cwd.iterdir(), key=lambda e: e.stat().st_size, reverse=REVERSE):
        if not path.exists():
            continue
        if path.is_dir():
            dirz.append(path)
        else:
            otherz.append(path)
    for f in otherz:
        ctime = dt.datetime.fromtimestamp(f.stat().st_ctime).strftime("%H:%M")
        if f.is_symlink():
            print(f"\x1b[05;95m{f.name[:24]:25}\x1b[0m", end=" ")
        else:
            sz = str(fsz(gsz(f)))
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
            print(f"\x1b[38;5;4m{f.stem[:20] + f.suffix:25}\x1b[0m", end=" ")
        print(f"\x1b[05;96m{sz}\x1b[0m", end=" ")
        print(f"\x1b[05;93m{ctime}\x1b[0m")
    for dr in sorted(dirz):
        ctime = dt.datetime.fromtimestamp(dr.stat().st_ctime).strftime("%H:%M")
        sz = str(fsz(gsz(dr)))  # + "/" + str(fsz(gsz2(dr)))
        if len(sz) == 7:
            sz = "  " + sz
        if len(sz) == 8:
            sz = " " + sz
        print(f"\x1b[05;94m{dr.name[:24]:25}\x1b[0m", end=" ")
        print(f"\x1b[05;96m{sz}\x1b[0m", end=" ")
        print(f"\x1b[05;93m{ctime}\x1b[0m")
