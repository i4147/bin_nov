#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that lists working-directory entries whose names contain a given substring.

## Goal
A tiny name filter: print every entry in the current directory whose name contains the search text, with symlink targets resolved, optionally including symlinks at all.

## Interface
- def main() -> None.
- CLI: arguments are scanned raw; the flag "-s" disables symlink skipping (skip_symlinks = False); every other argument becomes the search pattern, stripped, with the last one winning.
- Exit status 0.

## Behavior & Invariants
- Candidates come from cwd.glob("*") — top level only, no recursion.
- An entry matches when the pattern occurs anywhere in its name.
- Symlinks are skipped by default; with -s they are included.
- Matches are printed sorted ascending by path: symlinks as "  - <name> -> <resolved target>" and other entries as "  - <name>" (two leading spaces, dash, space).
- No matches produce no output; the pattern argument is required.

## Known Issues
With no non-flag argument the source evaluates pattern membership with None and crashes with TypeError. The fixed contract treats the pattern as mandatory; a missing pattern is an error rather than a match-everything mode.

## Constraints
Stdlib only: pathlib, sys.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path
import sys


def main() -> None:
    cwd = Path.cwd()
    args = sys.argv[1:]
    skip_symlinks = True
    search_pattern = None
    for arg in args:
        if arg == "-s":
            skip_symlinks = False
        else:
            search_pattern = arg.strip()
    found = []
    for path in cwd.glob("*"):
        if search_pattern in path.name:
            if skip_symlinks and path.is_symlink():
                continue
            found.append(path)
    for k in sorted(found):
        if k.is_symlink():
            print(f"  - {k.name} -> {k.resolve()}")
        else:
            print(f"  - {k.name}")


if __name__ == "__main__":
    raise SystemExit(main())
