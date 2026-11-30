#!/data/data/com.termux/files/usr/bin/env python
"""
Delete tiny text files below the current directory. Binary files are skipped; a text file is removed when it is under 100 bytes or has fewer than three lines, which clears placeholder and accidental files.

Usage:
    delshort

Examples:
    $ delshort Runs as a script (python delshort.py) in the directory it should act on; the module can also be imported.

"""

from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


SIZE_THRESHOLD: int = 100
LINE_THRESHOLD: int = 3


def process_file(path: Path) -> None:
    from pathlib import Path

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
    from pathlib import Path
    from dh import get_files
    from dh import is_binary

    cwd = Path.cwd()
    files = get_files(cwd)
    for path in files:
        if is_binary(path):
            print(f"{path.name} is binary")
            continue
        process_file(path)


if __name__ == "__main__":
    raise SystemExit(main())
