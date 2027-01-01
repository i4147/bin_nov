#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Trim each line of a file up to, but keeping, the first occurrence of a target character.

## Goal
CLI: python delbefor.py FILE CHAR (argv[1] file, argv[2] target character). Non-empty lines containing CHAR keep everything from the first CHAR onward, character included; other non-empty lines pass through stripped; blank lines disappear. The file is rewritten in place. No functions are defined; all logic lives under the main guard.

## Interface
- THRESHOLD: module-level constant, integer 1048576. It is not used by the current logic; keep it as part of the module surface.

## Behavior
- Lines come from dh.read_lines(file_name): the file's lines as a list, read UTF-8.
- For each line: stripped = line.strip(); if stripped is non-empty and contains the target, append stripped starting at the index of the first target occurrence (target retained, everything before it deleted); if it is non-empty without the target, append the stripped line as is; empty or whitespace-only lines are dropped entirely.
- If at least one line was collected, write the results joined by newline characters with no trailing newline, UTF-8, over the original file. If nothing is collected, the file is left untouched.
- Missing file or missing arguments raise unhandled tracebacks; no validation exists.

## Constraints
- stdlib: pathlib, sys. External: dh.read_lines(path) -> list of the file's lines.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import read_lines


THRESHOLD = 1048576
if __name__ == "__main__":
    file_name = Path(sys.argv[1])
    nl = []
    target_char = sys.argv[2]
    for line in read_lines(file_name):
        stripped = line.strip()
        if stripped and target_char in stripped:
            indx = stripped.index(target_char)
            cleaned = stripped[indx:]
            nl.append(cleaned)
        elif stripped:
            nl.append(stripped)
    if nl:
        file_name.write_text("\n".join(nl), encoding="utf-8")
