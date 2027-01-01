#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: List directory entries whose names start with a given prefix.

## Goal
Print the names of files and directories in the current working directory that begin with the prefix given on the command line, one name per line.

## Interface
- main() -> None.
Entry: raise SystemExit(main()) under a main guard; main returns None so the exit code is 0.

## Behavior & Invariants
- prefix = sys.argv[1].strip() when an argument is present, else the empty string.
- An empty prefix (missing or whitespace-only argument) prints "Usage: python script.py <prefix>" to stderr and exits with code 1.
- Iterate Path.cwd().iterdir() in directory order; print entry.name for each entry whose name starts with the prefix, skipping symlinks (is_symlink check). Directories and files are both listed.
- Print bare names, not full paths, with no decoration.

## Constraints

- Stdlib only: pathlib, sys. No argparse, no third-party dependencies.
"""

from __future__ import annotations
from pathlib import Path
import sys


def main() -> None:
    prefix = sys.argv[1].strip() if len(sys.argv) > 1 else ""
    if not prefix:
        print("Usage: python script.py <prefix>", file=sys.stderr)
        sys.exit(1)
    for entry in Path.cwd().iterdir():
        if entry.name.startswith(prefix) and not entry.is_symlink():
            print(entry.name)


if __name__ == "__main__":
    raise SystemExit(main())
