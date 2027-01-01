#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: List the largest files under the current directory in a numbered table, defaulting to the top 11.

## Interface
Module constants (evaluated at import): cwd = Path.cwd(); N = int(sys.argv[1]) when an argument is given, else 11.
- def get_sizes() -> list[tuple[Path, int]]: (path relative to cwd, size in bytes) for every path from dh.get_files(cwd) — all files, no extension filter.
- def main() -> None. Entry: raise SystemExit(main()).
dh: fsz (human-readable size), get_files.

## Behavior
- Empty result: print "No files found or unable to access directory." and return.
- Sort by size descending and take the first N entries (N = 0 falls back to 11).
- The path column width is the longest listed path capped at 80. Header: "No." left in 4, "File Path" left in the width, "Size" right in 12, then a rule of dashes spanning width + 20.
- Each row: 1-based index left in 3, the path fitted to the column (overlong paths are truncated to their tail with a leading "..." ellipsis), and fsz(size) right in 12. Exit 0.

## Constraints
; from __future__ import annotations; stdlib operator (itemgetter for the sort key), pathlib, sys; dh.fsz and dh.get_files as listed.
"""

from __future__ import annotations
import operator
from pathlib import Path
import sys

from dh import fsz, get_files


cwd = Path.cwd()
N = int(sys.argv[1]) if len(sys.argv) > 1 else 11


def get_sizes() -> list[tuple[Path, int]]:
    return [(path.relative_to(cwd), path.stat().st_size) for path in get_files(cwd)]


def main() -> None:
    sizez = get_sizes()
    if not sizez:
        print("No files found or unable to access directory.")
        return
    sizez.sort(key=operator.itemgetter(1), reverse=True)
    num_files = N if N else 11
    top_files = sizez[:num_files]
    max_path_len = max((len(str(path)) for path, size in top_files))
    max_path_len = min(max_path_len, 80)
    print(f"{'No.':<4} {'File Path':<{max_path_len}} {'Size':>12}")
    print("-" * (max_path_len + 20))
    for i, (path, size) in enumerate(top_files, 1):
        path_str = str(path)
        if len(path_str) > max_path_len:
            path_str = "..." + path_str[-(max_path_len - 3) :]
        size_str = fsz(size)
        print(f"{i:<3} {path_str[: max_path_len - 3]:<{max_path_len}} {size_str:>12}")


if __name__ == "__main__":
    raise SystemExit(main())
