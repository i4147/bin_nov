#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement find_scripts.py, a Termux script that lists Python scripts which lack a file extension.

## Goal
Starting from the current directory, report every extension-less, non-binary file that starts with a shebang and is recognized as Python, printing paths relative to the current directory.

## Interface
- has_shebang(path) -> bool: True exactly when the first two bytes of the file are the characters hash and exclamation mark.
- find_scripts_without_extension(directory: Path) -> list: iterate dh.get_filez(directory); skip entries where dh.should_skip(item) is True; consider only regular files with an empty suffix that are not binary per dh.is_binary; keep those where has_shebang(item) and dh.is_python_file(item) both hold. Return the collected list.
- "__main__" flow: run on Path.cwd(). If anything was found, print "Found Python scripts without extension (relative paths):" and then each path relative to cwd; otherwise print "No Python scripts without extension found in the current directory or its subdirectories.".

## Constraints
dh is a device-side helper lib: get_filez(directory) iterates files under a directory recursively; should_skip(path) flags entries to ignore; is_binary(path) detects binary content; is_python_file(path) recognizes Python source files. ; from __future__ import annotations; stdlib pathlib plus dh only. No argparse and no special exit codes; normal termination.
"""

from __future__ import annotations
from pathlib import Path

from dh import get_filez, is_binary, is_python_file, should_skip


def has_shebang(path):
    with path.open("rb") as f:
        first_two = f.read(2)
        if first_two == b"#!":
            return True
    return False


def find_scripts_without_extension(directory: Path):
    swe = []
    for item in get_filez(directory):
        if should_skip(item):
            continue
        if item.is_file() and (not item.suffix):
            if is_binary(item):
                continue
            if has_shebang(item) and is_python_file(item):
                swe.append(item)
    return swe


if __name__ == "__main__":
    cwd = Path.cwd()
    found_scripts = find_scripts_without_extension(cwd)
    if found_scripts:
        print("Found Python scripts without extension (relative paths):")
        for script_path in found_scripts:
            print(script_path.relative_to(cwd))
    else:
        print("No Python scripts without extension found in the current directory or its subdirectories.")
