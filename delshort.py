#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that deletes tiny text files from the working directory tree.

## Goal
Walk the current directory's files and remove any text file that is either very short in bytes or has too few lines, while reporting binary files.

## Interface
- Module constants SIZE_THRESHOLD = 100 and LINE_THRESHOLD = 3.
- def process_file(path: Path) -> None: delete the file when it is below either threshold.
- def main() -> None.
- Collection: files = dh.get_files(cwd) over the whole tree.

## Behavior & Invariants
- For each collected file, dh.is_binary(path) decides handling: binary files are announced with "<name> is binary" and skipped; other files go to process_file.
- process_file returns silently for missing paths; otherwise it reads the content as UTF-8 and deletes the file with path.unlink() when len(content) < 100 or the splitlines count is < 3 (strict comparisons; files exactly at a threshold survive), printing "<name> removed".
- Deletion is unconditional once a threshold triggers; decode errors propagate; exit status 0.

## Constraints
Stdlib: pathlib. Third-party dh: get_files(root) recursive collector and is_binary(path) -> bool.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path

from dh import get_files, is_binary


SIZE_THRESHOLD = 100
LINE_THRESHOLD = 3


def process_file(path: Path) -> None:
    path = Path(path)
    if not path.exists():
        return
    content = path.read_text(encoding="utf-8")
    number_of_lines = len(content.splitlines())
    if len(content) < SIZE_THRESHOLD or number_of_lines < LINE_THRESHOLD:
        del content, number_of_lines
        path.unlink()
        print(f"{path.name} removed")


def main() -> None:
    cwd = Path.cwd()
    files = get_files(cwd)
    for path in files:
        if is_binary(path):
            print(f"{path.name} is binary")
            continue
        process_file(path)


if __name__ == "__main__":
    raise SystemExit(main())
