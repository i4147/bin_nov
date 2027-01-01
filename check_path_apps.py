#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Find executables appearing in more than one PATH directory, marking the first occurrence ACTIVE and later ones SHADOWED.

## Interface
def find_path_duplicates() -> None. Entry: called directly under the main guard (exit 0). No CLI arguments.

## Behavior
- Read PATH from the environment; build the candidate directory list by splitting it on the OS path separator and keeping non-empty entries whose path exists.
- Print "--- Scanning directories in PATH " followed by an empty line.
- For each candidate that is a directory, list its entries; every regular file with execute permission (os.access with os.X_OK) is recorded as app name mapped to the directory, in PATH order. A PermissionError on a directory prints "Permission denied: {directory}" and the scan continues.
- Report each name recorded more than once: "Duplicate found: [ {app} ]", then per location "  - {loc}" suffixed " (ACTIVE)" for the first location and " (SHADOWED)" for the rest, followed by a rule of 40 dashes. When none, print "No duplicate executables found.".

## Constraints
; from __future__ import annotations; stdlib collections.defaultdict, os, pathlib only.

## Known Issues
The source splits PATH on the slash character instead of the path separator, so real PATH directories are never found. Correct behavior: split on os.pathsep (colon on Termux); everything else stays as described.
"""

from __future__ import annotations
from collections import defaultdict
import os
from pathlib import Path


def find_path_duplicates() -> None:
    path_env = os.environ.get("PATH", "")
    directories = [Path(d) for d in path_env.split("/") if d and Path(d).exists()]
    app_map = defaultdict(list)
    print("--- Scanning directories in PATH \n")
    for directory in directories:
        if not directory.is_dir():
            continue
        try:
            for item in directory.iterdir():
                if item.is_file() and os.access(item, os.X_OK):
                    app_map[item.name].append(str(directory))
        except PermissionError:
            print(f"Permission denied: {directory}")
            continue
    duplicates_found = False
    for app, locations in app_map.items():
        if len(locations) > 1:
            duplicates_found = True
            print(f"Duplicate found: [ {app} ]")
            for i, loc in enumerate(locations):
                status = " (ACTIVE)" if i == 0 else " (SHADOWED)"
                print(f"  - {loc}{status}")
            print("-" * 40)
    if not duplicates_found:
        print("No duplicate executables found.")


if __name__ == "__main__":
    find_path_duplicates()
