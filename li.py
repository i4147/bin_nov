#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement li.py, a Termux CLI directory lister that prints one row per entry with a size column and color-coded names, sorted by size ascending.

## Interface
- Constants: ANSI color strings CYAN, BLUE, GREEN, RED (SGR codes 36, 34, 32, 31) and RESET (code 0); COMPRESSED_EXTS, the set of archive suffixes .zip, .tar, .gz, .bz2, .xz, .rar, .7z.
- def list_dir(path: str = ".") -> None: list and print the directory.

## Behavior and invariants
For every os.listdir entry: directories (Path.is_dir, following symlinks) get their recursive size from dh.gsz and BLUE; regular files get their own st_size and a color chosen as RED for compressed suffixes (lowercase match), GREEN when owner-executable (stat.S_IXUSR), CYAN otherwise. Any per-entry failure (permission, vanished entry, broken symlink) downgrades that entry to size 0 and CYAN instead of aborting. Sizes render through dh.fsz (human-readable byte formatting). Column widths come from the widest formatted size and the longest name; print a header row "size" and "name" separated by two spaces, a dashed rule spanning both columns plus the separator, then the rows sorted by raw size ascending, each name wrapped in its color code and followed by RESET.

## CLI
Optional single positional argument sys.argv[1] is the directory; default ".". No argparse.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib operator, os, pathlib, stat, sys plus dh.fsz and dh.gsz.

## Known Issues
An empty directory raises ValueError from max() over zero items; the fixed behavior prints just the header and rule (zero-width columns) with no rows.
"""

from __future__ import annotations
import operator
import os
from pathlib import Path
import stat
import sys

from dh import fsz, gsz


CYAN = "\x1b[36m"
BLUE = "\x1b[34m"
GREEN = "\x1b[32m"
RED = "\x1b[31m"
RESET = "\x1b[0m"
COMPRESSED_EXTS = {".zip", ".tar", ".gz", ".bz2", ".xz", ".rar", ".7z"}


def list_dir(path: str = ".") -> None:
    entries = os.listdir(path)
    items = []
    for entry in entries:
        full_path = os.path.join(path, entry)
        try:
            if Path(full_path).is_dir():
                size = gsz(full_path)
                color = BLUE
            else:
                size = Path(full_path).stat().st_size
                mode = os.stat(full_path).st_mode
                ext = os.path.splitext(entry)[1].lower()
                if ext in COMPRESSED_EXTS:
                    color = RED
                elif mode & stat.S_IXUSR:
                    color = GREEN
                else:
                    color = CYAN
        except Exception:
            size = 0
            color = CYAN
        items.append((size, entry, color))
    size_col_width = max(len(fsz(s)) for s, _, _ in items)
    name_col_width = max(len(n) for _, n, _ in items)
    print(f"{'size'.ljust(size_col_width)}  {'name'}")
    print("-" * (size_col_width + name_col_width + 2))
    for size, name, color in sorted(items, key=operator.itemgetter(0)):
        size_str = fsz(size).ljust(size_col_width)
        print(f"{size_str}  {color}{name}{RESET}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        list_dir(sys.argv[1])
    else:
        list_dir(".")
