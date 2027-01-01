#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Cut each line of a file at the first occurrence of a character, deleting that character and everything after it.

## Goal
CLI: python delafter.py FILE CHAR (argv[1] file, argv[2] target character). Non-empty lines containing CHAR keep only the part before the first occurrence; other non-empty lines pass through stripped; blank lines disappear. The file is rewritten in place.

## Interface
- read_lines(path) -> list[str] (no parameter annotation in the source): returns path.read_text(encoding="utf-8").splitlines(keepends=True), so the returned strings still carry their terminators.
Entry: all logic under the main guard; no argument validation.

## Behavior
- For each line: stripped = line.strip(); if stripped is non-empty and contains the target, append stripped up to (excluding) the index of the first target occurrence; if it is non-empty without the target, append the stripped line as is; empty or whitespace-only lines are dropped entirely.
- If at least one result line was collected, write the results joined by newline characters with no trailing newline, UTF-8, over the original file. If nothing is collected, leave the file untouched.
- Because the transformation works on stripped text, original indentation is not preserved in the output.
- A missing file or missing arguments raise unhandled tracebacks.

## Constraints
- stdlib only: pathlib, sys.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import sys


def read_lines(path):
    return path.read_text(encoding="utf-8").splitlines(keepends=True)


if __name__ == "__main__":
    file_name = Path(sys.argv[1])
    nl = []
    target_char = sys.argv[2]
    for line in read_lines(file_name):
        stripped = line.strip()
        if stripped and target_char in stripped:
            indx = stripped.index(target_char)
            cleaned = stripped[:indx]
            nl.append(cleaned)
        elif stripped:
            nl.append(stripped)
    if nl:
        file_name.write_text("\n".join(nl), encoding="utf-8")
