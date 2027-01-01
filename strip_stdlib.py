#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Remove standard-library packages from a requirements file, in place.

## Goal
CLI: python strip_stdlib.py FILE, where FILE (sys.argv[1], required) is a pip-style requirements list. The file is rewritten without entries that are part of the Python standard library, and the number of removals is reported. Typical input: the output of pip freeze.

## Interface
- read_requirements(filename) -> list[str]: parses and normalizes the requirements file.
- strip_stdlib(fname: str) -> None: filters and rewrites the file, prints the removal count.
External contract: dh.STDLIB is the set of standard-library package names (lowercase, underscore-normalized) used for filtering.
Entry: the main guard takes fn = sys.argv[1] and calls strip_stdlib(fn).

## Behavior
- read_requirements opens the file UTF-8, skips blank lines and lines starting with "#", and maps each remaining line through strip, then replace("-" with "_"), then lowercase (PEP 503 style normalization).
- strip_stdlib keeps only names not present in STDLIB and writes them back one per line, joined with newline characters and terminated by one final newline, in UTF-8. Note the written lines are bare normalized names: version specifiers are not preserved.
- Print "Removed {removed} packages", where removed is the difference between parsed and kept counts; the message is printed even when zero were removed.
- A missing file or missing argv[1] raises an unhandled exception (traceback).

## Constraints
- stdlib: pathlib, sys. External: dh (STDLIB).
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import STDLIB


def read_requirements(filename) -> list[str]:
    req_file = Path(filename)
    with Path(req_file).open(encoding="utf-8") as f:
        return [line.strip().replace("-", "_").lower() for line in f if line.strip() and not line.startswith("#")]


def strip_stdlib(fname: str) -> None:
    lines = read_requirements(fname)
    new_lines = [line for line in lines if line not in STDLIB]
    Path(fname).write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    removed = len(lines) - len(new_lines)
    print(f"Removed {removed} packages")


if __name__ == "__main__":
    fn = sys.argv[1]
    strip_stdlib(fn)
