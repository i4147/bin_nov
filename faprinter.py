#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Print a text file line by line with Persian right-to-left shaping.

## Goal
CLI: python faprinter.py FILE. Every line of FILE is passed through the faprint shaper (which reshapes Persian/RTL text, and reorders mixed Persian and English content, so it renders with correct visual order in a terminal) and printed. Importing the module does nothing.

## Interface
- ylines(path: Path): generator that opens path as UTF-8 and yields raw lines with their terminators included (no annotation on the return type in the source; keep it annotation-free).
Entry: all logic under the main guard; argv[1] is the file and is required. No flags; no output beyond the shaped lines.

## Behavior
- fn = Path(sys.argv[1]); for each raw line k from ylines(fn): print(pp(k)), where pp is faprint.faprint imported under the alias pp.
- The yielded lines keep their trailing newline, so faprint receives text ending in a newline; the shaper must tolerate or carry it, and print adds the final newline of the output line.
- Every line is emitted, including blank ones (faprint of a near-empty line still goes through print).
- A missing argument raises an unhandled IndexError; a missing or unreadable file raises an unhandled OSError traceback. No exception handling anywhere.

## Constraints
- stdlib: pathlib, sys. Third-party: faprint exporting faprint(text) -> str, the Persian/RTL text shaper.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import sys

from faprint import faprint as pp


def ylines(path: Path):
    with path.open(encoding="utf-8") as f:
        yield from f


if __name__ == "__main__":
    fn = Path(sys.argv[1])
    for k in ylines(fn):
        print(pp(k))
