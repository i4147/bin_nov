#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Cut each line of a file at the first occurrence of a character, deleting that character and everything before it.

## Goal
CLI: python delbefore.py FILE CHAR (argv[1] file, argv[2] target character). Non-empty lines containing CHAR keep only the substring after the first occurrence; non-empty lines without CHAR pass through; blank lines disappear. The file is rewritten in place.

## Interface
- read_lines(path: Path) -> Iterator[str]: generator that opens path as UTF-8 and yields each line stripped of surrounding whitespace (terminators removed by the strip).
Entry: all logic under the main guard; no argument validation.

## Behavior
- For each yielded stripped line: if it is non-empty and contains the target, find the first index of the target and append everything after it (target excluded) to the result list; if it is non-empty without the target, append the stripped line as is; empty or whitespace-only lines are dropped entirely.
- If at least one result line was collected, write the results joined by newline characters with no trailing newline, UTF-8, over the original file. If nothing survives (empty input or only blank lines), the file is left untouched.
- A line whose target occurrence is its last character contributes an empty string to the results, which surfaces as a blank line in the output.
- Missing file or missing arguments raise unhandled tracebacks.

## Constraints
- stdlib only: pathlib, sys, typing (Iterator).
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import sys
from typing import Iterator


def read_lines(path: Path) -> Iterator[str]:
    with path.open(encoding="utf-8") as f:
        for line in f:
            yield line.strip()


if __name__ == "__main__":
    file_name = Path(sys.argv[1])
    nl = []
    target_char = sys.argv[2]
    for stripped in read_lines(file_name):
        if stripped and target_char in stripped:
            indx = stripped.index(target_char)
            cleaned = stripped[indx + 1 :]
            nl.append(cleaned)
        elif stripped:
            nl.append(stripped)
    if nl:
        file_name.write_text("\n".join(nl), encoding="utf-8")
