#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that finds a README in the working directory and pages it.

## Goal
Locate the project's README file (any casing) and display it through pydoc's pager, with a clear error when none exists.

## Interface
- Module constant README_CANDIDATES = ["README.md", "README.rst", "README.txt", "README"], in this order.
- def find_readme() -> Path | None: build a mapping of lowercase file name to Path for regular files directly in the working directory and return the first candidate present, else None.
- def main() -> None.

## Behavior & Invariants
- No README found: print "No README file found in current directory." to stderr and exit 1 via sys.exit(1).
- Read the file as UTF-8; on UnicodeDecodeError re-read with errors="replace" so display never fails on stray bytes.
- Show the text with pydoc.pager(text) (respects PAGER, falls back to the built-in pager).
- Candidate order matters: md, rst, txt, plain README, matched case-insensitively.
- Exit status 0 when a README was paged.

## Constraints
Stdlib only: pathlib, pydoc, sys.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path
import pydoc
import sys


README_CANDIDATES = ["README.md", "README.rst", "README.txt", "README"]


def find_readme() -> Path | None:
    files = {p.name.lower(): p for p in Path().iterdir() if p.is_file()}
    for name in README_CANDIDATES:
        p = files.get(name.lower())
        if p:
            return p
    return None


def main() -> None:
    readme = find_readme()
    if not readme:
        print("No README file found in current directory.", file=sys.stderr)
        sys.exit(1)
    try:
        text = readme.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        text = readme.read_text(errors="replace")
    pydoc.pager(text)


if __name__ == "__main__":
    raise SystemExit(main())
