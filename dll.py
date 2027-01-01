#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Delete a range of lines from a text file, in place.

## Goal
CLI: python dll.py FILE FROM [TO]. Removes lines FROM through TO (1-based, inclusive) from FILE; when TO is omitted, deletion runs through the end of the file. Afterwards the remaining count is reported.

## Interface
- delete_lines_from_file() -> None: reads sys.argv itself (no parameters).
Entry: the main guard calls delete_lines_from_file() with no arguments passed.

## Behavior
- filename = sys.argv[1]; lines = Path(filename).read_text(encoding="utf-8").splitlines() (terminators dropped).
- fromline = int(sys.argv[2]); toline = int(sys.argv[3]) when a fourth argv entry exists, otherwise toline = len(lines).
- new_lines = lines[:fromline - 1] + lines[toline:]; write them back newline-joined with no trailing newline, UTF-8.
- Print "remained: {len(new_lines)} lines".
- Line numbers are not validated: values beyond the file length simply yield empty slices; negative or zero values follow the raw slice arithmetic lines[:fromline - 1] + lines[toline:]. Non-integer numbers raise an unhandled ValueError.
- A missing file raises an unhandled traceback.

## Known Issues
The original assigned fromline and toline only inside separate len(sys.argv) == 4 and == 3 branches, so any other argument count (including no arguments at all) crashed with NameError. Fixed behavior: treat argv[2] (FROM) as mandatory and argv[3] (TO) as optional with default end-of-file, and fail cleanly — a usage message plus nonzero exit — when argv[1] or argv[2] is absent, instead of crashing with NameError.

## Constraints
- stdlib only: pathlib, sys.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import sys


def delete_lines_from_file() -> None:
    filename = sys.argv[1]
    path = Path(filename)
    lines = path.read_text(encoding="utf-8").splitlines()
    if len(sys.argv) == 4:
        fromline = int(sys.argv[2])
        toline = int(sys.argv[3])
    if len(sys.argv) == 3:
        fromline = int(sys.argv[2])
        toline = len(lines)
    new_lines = lines[: fromline - 1] + lines[toline:]
    path.write_text("\n".join(new_lines), encoding="utf-8")
    print(f"remained: {len(new_lines)} lines")


if __name__ == "__main__":
    delete_lines_from_file()
