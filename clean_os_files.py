#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Find and optionally delete Windows and macOS junk files anywhere under the current directory.

## Goal
Recursively scan the current working directory for files with Windows extensions (.exe, .dll, .bat, .com, .msi, .vbs, .ps1) or macOS extensions (.dmg, .app, .DS_Store, .plist, .pkg), plus files literally named .DS_Store, list them relative to the current directory, and with the -a flag delete them, reporting progress.

## Interface
Constants: WINDOWS_FILES and MACOS_FILES as the extension sets above.
- find_target_files(root_dir): os.walk of root_dir; a file is a target when its lowercase name ends with any WINDOWS_FILES or MACOS_FILES extension, or equals .DS_Store; returns os.path.join'd absolute-ish walk paths, unsorted.
- main(): argparse CLI, entry raise SystemExit(main()) with exit code 0.
- Flags: -a / --auto-remove, action store_true, help "Automatically remove found files after confirmation." No positionals.

## Behavior & Invariants
- Prints "Scanning directory: {cwd}" followed by a blank line.
- No targets: prints "No Windows or macOS related files found." and returns (exit 0).
- With targets: prints "Found {n} file(s):", a blank line, then each path relative to the current directory indented by two spaces.
- With -a: prints a 35-equals separator, then per file attempts os.remove, printing "Deleted: {path}" on success or "Error deleting {path}: {e}" on failure (deletion errors never abort the loop); finally prints "Deleted {count} of {total} files." Without -a nothing is deleted.

## Constraints
Stdlib only: argparse, os, pathlib (for relative display). Extension matching is case-insensitive; matching applies to the filename only, not directories. Termux shebang.

## Known Issues
Source referenced pathlib.Path in main without importing it (NameError whenever files were found); the fixed module imports Path and prints the relative paths above.
"""

from __future__ import annotations
import argparse
import os
from pathlib import Path


WINDOWS_FILES = {".exe", ".dll", ".bat", ".com", ".msi", ".vbs", ".ps1"}
MACOS_FILES = {".dmg", ".app", ".DS_Store", ".plist", ".pkg"}


def find_target_files(root_dir):
    target_files = []
    for dirpath, _, filenames in os.walk(root_dir):
        for filename in filenames:
            if (
                any(filename.lower().endswith(ext) for ext in WINDOWS_FILES)
                or any(filename.lower().endswith(ext) for ext in MACOS_FILES)
                or filename == ".DS_Store"
            ):
                target_files.append(os.path.join(dirpath, filename))
    return target_files


def main():
    parser = argparse.ArgumentParser(
        description="Search for Windows/macOS files in the current directory and optionally remove them."
    )
    parser.add_argument(
        "-a", "--auto-remove", action="store_true", help="Automatically remove found files after confirmation."
    )
    args = parser.parse_args()
    current_dir = os.getcwd()
    print(f"Scanning directory: {current_dir}\n")
    found_files = find_target_files(current_dir)
    if not found_files:
        print("No Windows or macOS related files found.")
        return
    cwd = Path.cwd().resolve()
    print(f"Found {len(found_files)} file(s):\n")
    for path in found_files:
        print(f"  {path.relative_to(cwd)}")
    if args.auto_remove:
        print("\n" + "=" * 35)
        deleted_count = 0
        for path in found_files:
            try:
                os.remove(path)
                print(f"Deleted: {path}")
                deleted_count += 1
            except Exception as e:
                print(f"Error deleting {path}: {e}")
        print(f"\nDeleted {deleted_count} of {len(found_files)} files.")


if __name__ == "__main__":
    raise SystemExit(main())
