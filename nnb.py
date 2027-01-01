#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Escape the newlines of a text file into literal backslash-n sequences.

## Goal
Turn a multi-line file into a single-line file in which every newline character is replaced by its two-character escaped form (a backslash character followed by the letter n) — useful for embedding file content into a one-line argument.

## Interface
- main() -> None.
Entry: raise SystemExit(main()) under a main guard; main returns None so the exit code is 0.

## Behavior & Invariants
- Require exactly one argument; otherwise print "Usage: <argv0> <filename>" (argv0 being sys.argv[0]) and exit with code 1.
- Read the file as UTF-8, replace every newline character with the two-character sequence backslash followed by n, and write the result back to the same path as UTF-8.
- The replacement is the literal two characters, never a real newline; carriage returns, if present, are left untouched.
- Exit 0 on success; a missing file raises an unhandled FileNotFoundError.

## Constraints

- Stdlib only: pathlib, sys. No argparse, no third-party dependencies.
"""

from __future__ import annotations
from pathlib import Path
import sys


def main() -> None:
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <filename>")
        sys.exit(1)
    fname = sys.argv[1]
    content = Path(fname).read_text(encoding="utf-8")
    content = content.replace("\n", "\\n")
    Path(fname).write_text(content, encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
