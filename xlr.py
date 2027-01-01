#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Space out every line of a text file with blank lines.

## Goal
In-place text expander: rewrite the given file so each original line is followed by four blank lines, turning a compact list into a widely spaced one.

## Interface
- process_file(path: Path) -> None — path is a Path (coerced again with Path(path)); reads the file and rewrites it spaced out.
Entry (main guard): fn = Path(sys.argv[1]); process_file(fn). No argument validation: a missing argument raises an unhandled IndexError.

## Behavior & Invariants
- Read with read_text() using the platform default encoding (no encoding argument).
- Split into lines with splitlines; give every line four appended newline characters, then join the results with a single newline separator. Net effect: five consecutive newline characters between successive original lines (four blank lines between them), and the file ends with the last line followed by four newline characters.
- Write the result back to the same path with write_text.
- An empty input file stays empty (no lines to expand).
- A missing file raises an unhandled FileNotFoundError.

## Constraints

- Stdlib only: pathlib, sys. No argparse, no third-party dependencies.
"""

from __future__ import annotations
from pathlib import Path
import sys


def process_file(path: Path) -> None:
    path = Path(path)
    con = path.read_text()
    nl = [(line + "\n\n\n\n") for line in con.splitlines()]
    newconn = "\n".join(nl)
    path.write_text(newconn)


if __name__ == "__main__":
    fn = Path(sys.argv[1])
    process_file(fn)
