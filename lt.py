#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement lt.py, a Termux script with no functions that lists the entries of the current directory sorted by ctime, newest first, as colored rows: non-directory entries first, then directories.

## Behavior and invariants
Collect cwd.glob("*"), sort by st_ctime descending, and split into files (non-directories) and directories. Each row: the name truncated to 24 characters and space-padded to width 25, wrapped in bright blinking ANSI SGR codes — code 05;95 for symlinks, 05;92 for other files, 05;94 for directories. Then the size, computed as dh.fsz(dh.gsz(path)) (recursive size, human-readable), wrapped in code 05;96, right-aligned to width 9 with leading spaces (file sizes are padded for lengths 3 through 8; directory sizes only for lengths 7 and 8, smaller ones unpadded). Then the ctime formatted as MM/DD/YY-HH:MM via strftime format "%D-%H:%M", wrapped in code 05;93. Every escape is a full ANSI CSI sequence and each row is one print call ending with a newline.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib datetime and pathlib only, plus dh.fsz and dh.gsz. All logic lives under if __name__ == "__main__": with no main function, no argparse, and no explicit exit.

## Known Issues
The buggy version computes the size only in the non-symlink branch, so any symlink row raises NameError when printing the size column. The fixed implementation computes the size for symlinks too, with identical formatting.
"""

from __future__ import annotations
import datetime
from pathlib import Path

from dh import fsz, gsz


if __name__ == "__main__":
    cwd = Path.cwd()
    dirz = []
    otherz = []
    for path in sorted(cwd.glob("*"), key=lambda e: e.stat().st_ctime, reverse=True):
        if path.is_dir():
            dirz.append(path)
        else:
            otherz.append(path)
    for f in otherz:
        ctime = datetime.datetime.fromtimestamp(f.stat().st_ctime).strftime("%D-%H:%M")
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
            print(f"\x1b[05;92m{f.name[:24]:25}\x1b[0m", end=" ")
        print(f"\x1b[05;96m{sz}\x1b[0m", end=" ")
        print(f"\x1b[05;93m{ctime}\x1b[0m")
    for dr in dirz:
        ctime = datetime.datetime.fromtimestamp(dr.stat().st_ctime).strftime("%D-%H:%M")
        sz = str(fsz(gsz(dr)))
        if len(sz) == 7:
            sz = "  " + sz
        if len(sz) == 8:
            sz = " " + sz
        print(f"\x1b[05;94m{dr.name[:24]:25}\x1b[0m", end=" ")
        print(f"\x1b[05;96m{sz}\x1b[0m", end=" ")
        print(f"\x1b[05;93m{ctime}\x1b[0m")
