#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: List other files in the same directory that were created (or modified) on the same day as a given file.

## Interface
- get_file_creation_time(path: str) -> datetime | None: os.stat; on Windows returns datetime.fromtimestamp(st_ctime), on every other platform datetime.fromtimestamp(st_mtime) (POSIX "same day" grouping is modification-time based). Any exception prints "Error: {e}" and returns None. Never raises.
- main() -> None. Entry: raise SystemExit(main()).

## Behavior & Invariants
- CLI: exactly one positional filename. Wrong argument count prints "Usage: python script.py <filename>" and exits 1; missing file prints "Error: File '{filename}' does not exist." and exits 1.
- The reference directory is the file's parent (current directory when the path has none). If the reference timestamp cannot be read, exit 1 silently.
- Header output: "Input file: {filename}", "Created on: {date}", a 40-dash separator.
- Scan: os.listdir of that directory; skip non-files and the input file itself (samefile). Keep entries whose date equals the reference date; sort by timestamp then name (tuple sort, oldest first).
- No matches: "No other files found created on the same day." Matches: "Found {n} other file(s) created on the same day:" then one line each "{HH:MM:SS} - {filename}". Exit code 0.

## Constraints
Stdlib only: __future__ annotations, datetime, os, pathlib, sys. Termux shebang.

## Known Issues
Entry line double-wrapped main in SystemExit so the exit code was always 1; fixed entry exits 0 on success and 1 on the error paths above.
"""

from __future__ import annotations
from datetime import datetime
import os
from pathlib import Path
import sys


def get_file_creation_time(path: str) -> datetime | None:
    try:
        stat = os.stat(path)
        if sys.platform == "win32":
            return datetime.fromtimestamp(stat.st_ctime)
        return datetime.fromtimestamp(stat.st_mtime)
    except Exception as e:
        print(f"Error: {e}")
        return None


def main() -> None:
    if len(sys.argv) != 2:
        print("Usage: python script.py <filename>")
        sys.exit(1)
    filename = sys.argv[1]
    if not Path(filename).exists():
        print(f"Error: File '{filename}' does not exist.")
        sys.exit(1)
    directory = Path(filename).parent or "."
    target_time = get_file_creation_time(filename)
    if not target_time:
        sys.exit(1)
    target_date = target_time.date()
    print(f"Input file: {filename}")
    print(f"Created on: {target_date}")
    print("-" * 40)
    found_files = []
    for file in os.listdir(directory):
        path = os.path.join(directory, file)
        if not Path(path).is_file() or Path(path).samefile(filename):
            continue
        file_time = get_file_creation_time(path)
        if file_time and file_time.date() == target_date:
            found_files.append((file_time, file))
    found_files.sort()
    if not found_files:
        print("No other files found created on the same day.")
    else:
        print(f"Found {len(found_files)} other file(s) created on the same day:")
        for file_time, file in found_files:
            print(f"{file_time.strftime('%H:%M:%S')} - {file}")


if __name__ == "__main__":
    raise SystemExit(main())
