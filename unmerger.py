#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement unmerger.py, a stdlib-only tool that splits a merged multi-file dump back into individual files on disk.

## Interface
- def parse_merged_file(path): returns an ordered mapping of filename to content. Dump format: lines beginning "# File: NAME" separate sections. Split the content on that marker (MULTILINE regex capturing the name); alternate captured names and bodies; names are stripped, bodies have leading newlines and trailing whitespace stripped. A trailing marker with no body is ignored.
- def get_unique_path(path): returns a non-existing path: the given path when free, otherwise STEM_1SUFFIX, STEM_2SUFFIX and so on, incrementing until free.
- def main(): no parameters; wrapped in raise SystemExit(main()).

## Behavior and invariants
CLI: at least one argument; otherwise print "Usage: python script.py <input_file>" and exit 1. For each extracted file: create parent directories with parents and exist_ok, resolve collisions with get_unique_path, write the content (default encoding), and print "Renamed to: PATH" when the written name differs from the requested one, else "Created: PATH". Files are recreated relative to the current working directory.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib pathlib, re, sys only.

## Spec Gaps
Whether the dump was produced with UTF-8 and whether the marker line belongs to the section body are unspecified; reading and writing both use the default encoding.
"""

from __future__ import annotations
from pathlib import Path
import re
import sys


def parse_merged_file(path):
    with open(path, "r") as f:
        content = f.read()
    pattern = r"^# File: (.+?)$"
    parts = re.split(pattern, content, flags=re.MULTILINE)
    files = {}
    for i in range(1, len(parts), 2):
        if i + 1 < len(parts):
            path = parts[i].strip()
            file_content = parts[i + 1].lstrip("\n").rstrip()
            files[path] = file_content
    return files


def get_unique_path(path):
    path = Path(path)
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    parent = path.parent
    counter = 1
    while True:
        new_name = f"{stem}_{counter}{suffix}"
        new_path = parent / new_name
        if not new_path.exists():
            return new_path
        counter += 1


def main():
    if len(sys.argv) < 2:
        print("Usage: python script.py <input_file>")
        sys.exit(1)
    input_file = sys.argv[1]
    files = parse_merged_file(input_file)
    for path, file_content in files.items():
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        unique_path = get_unique_path(path)
        unique_path.write_text(file_content)
        status = "Renamed to" if unique_path.name != path.name else "Created"
        print(f"{status}: {unique_path}")


if __name__ == "__main__":
    raise SystemExit(main())
