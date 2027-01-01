#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Lowercase the entire content of a text file, in place, atomically.

## Goal
CLI: python lowerer.py FILE. Reads the file as UTF-8, applies str.lower to the whole text, and writes the result back through an atomic write so a crash cannot leave a truncated file. Importing the module does nothing.

## Interface
- main() -> None: the entire logic.
Entry: the main guard runs raise SystemExit(main()); main returns None so the exit status is 0. No flags; argv[1] is required (missing argument raises IndexError).

## Behavior
- fn = Path(sys.argv[1]); content = fn.read_text(encoding="utf-8"); lowered = content.lower() — Unicode-aware lowercasing of the entire string in one pass (length may differ from the original for some scripts).
- dh.atomic_write(fn, lowered, encoding="utf-8") replaces the file content atomically (write to a temporary file, then rename over the original).
- Nothing is printed on success; the only observable effect is the changed file.
- A missing file or undecodable content raises an unhandled traceback; the original file is untouched in that case because the write is atomic.

## Constraints
- stdlib: pathlib, sys. External: dh.atomic_write(path, text, encoding=...) performing an in-place atomic text replacement.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import atomic_write


def main() -> None:

    fn = Path(sys.argv[1])
    content = fn.read_text(encoding="utf-8")
    lower_content = content.lower()
    atomic_write(fn, lower_content, encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
