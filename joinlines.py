#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Join all non-blank lines of a file into one line.

## Goal
In-place text normalizer: removes blank lines and line breaks, producing a single-line version of the file that ends with one trailing newline.

## Interface
- main() -> None — operates on the first element of argv (imported as from sys import argv).
Entry: raise SystemExit(main()) under a main guard; main returns None so the exit code is 0.

## Behavior & Invariants
- Open the file (path from argv[1]) as UTF-8 and read all lines with readlines.
- Drop every blank or whitespace-only line (test line.strip() is falsy); for each kept line, strip only the newline character from its end (leading whitespace and trailing spaces are preserved).
- Concatenate the kept lines with no separator into a single string and write it back to the same path as UTF-8 followed by exactly one trailing newline.
- Result: a one-line file; if every line was blank, the result is a file containing only a newline.
- A missing argument raises an unhandled IndexError; a missing file raises FileNotFoundError.

## Constraints

- Stdlib only: pathlib, sys (argv imported by name). No argparse, no third-party dependencies.
"""

from __future__ import annotations
from pathlib import Path
from sys import argv


def main() -> None:
    nl = ""
    with Path(argv[1]).open(encoding="utf-8") as f:
        lines = f.readlines()
        for line in lines:
            if line.strip():
                nl += line.strip("\n")
    Path(argv[1]).write_text(nl + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
