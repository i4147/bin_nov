#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that rewrites a text file in place, putting each delimiter-separated chunk on its own line.

## Goal
Split a file's content on a given delimiter and re-emit it so every chunk is a stripped line ending with the delimiter and a newline.

## Interface
- def split_file_by_delimiter(fname: str, delimiter: str) -> None: performs the in-place rewrite.
- def main() -> None.
- CLI: exactly two positionals, filename and delimiter. A wrong argument count prints "Usage: python script.py <filename> <delimiter>" and exits 1; an empty delimiter prints "Error: delimiter cannot be empty" and exits 1.

## Behavior & Invariants
- Read the whole file as UTF-8, split it on the delimiter into all parts (possibly empty ones), and write back each part stripped and followed by the delimiter plus a newline — including the final part, so the output always ends with the delimiter and a trailing newline.
- The rewrite is destructive: original separators become line breaks, and pre-existing line endings are removed by the strip.
- On success print "<fname> updated.".
- A missing or unreadable file raises its OSError uncaught; exit status 0 on success.

## Constraints
Stdlib only: pathlib, sys.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path
import sys


def split_file_by_delimiter(fname: str, delimiter: str) -> None:
    content = Path(fname).read_text(encoding="utf-8")
    parts = content.split(delimiter)
    with Path(fname).open("w", encoding="utf-8") as f:
        f.writelines(part.strip() + f"{delimiter}\n" for part in parts)


def main() -> None:
    if len(sys.argv) != 3:
        print("Usage: python script.py <filename> <delimiter>")
        sys.exit(1)
    fname = sys.argv[1]
    delimiter = sys.argv[2]
    if not delimiter:
        print("Error: delimiter cannot be empty")
        sys.exit(1)
    split_file_by_delimiter(fname, delimiter)
    print(f"{sys.argv[1]} updated.")


if __name__ == "__main__":
    raise SystemExit(main())
