#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Fix script file extensions in the current directory based on shebang interpreters.

## Goal
For every regular file directly in the cwd (non-recursive), read the first line; when it is a shebang naming a known interpreter, assign the matching extension (.py for python, python3, python2; .sh for bash, sh, zsh, ksh, dash) unless the file already has it, then print a summary. Flags come from manual argv scanning, not argparse.

## Interface
Constants: SHEBANG_MAP with the interpreter-to-extension pairs above (lookup order python, python3, python2, bash, sh, zsh, ksh, dash); TARGET_EXTENSIONS = {".py", ".sh"}.
- detect_shebang(path): first line read utf-8 with errors ignored, stripped; must start "#!"; interpreter = the text after "#!" stripped; when "/env " occurs take the text after its last occurrence, else os.path.basename; returns the extension of the first map key contained in the lowercased interpreter, else None; OSError prints "Error reading {path}: {e}" to stdout and returns None.
- should_rename(path, target_ext) -> bool: the current lowercased extension differs from the target.
- rename_file(path, target_ext): new name = basename without extension plus the target (files with no extension use the full basename as stem); collisions try "{stem}_{counter}{ext}" counting from 1; a target equal to the path is skipped; os.rename returns the new path; OSError prints "Error renaming {path} to {new}: {e}" and returns None.
- main(): dry-run when argv contains "--dry-run" or "-n"; verbose when argv contains "--verbose" or "-v".

## Behavior
Dry-run prints a "*** DRY RUN MODE - No files will be renamed ***" banner. Per file: no recognized shebang → verbose-only "  SKIP: {item} (no recognized shebang)"; already correct → "  SKIP: {item} (already has correct extension)" counted as skipped; dry-run prints "  WOULD RENAME: {item} -> {new}" (collision suffixes not applied); otherwise renames and prints "  RENAMED: {item} -> {new basename}", failures counted as skipped. Summary: "Summary:", "  {Would rename|Renamed}: {n} files", "  Skipped: {n} files".

## Constraints
 with the annotations future import; stdlib only: os, sys.

## Known Issues
TARGET_EXTENSIONS is defined but never used.
"""

from __future__ import annotations
import os
import sys


SHEBANG_MAP = {
    "python": ".py",
    "python3": ".py",
    "python2": ".py",
    "bash": ".sh",
    "sh": ".sh",
    "zsh": ".sh",
    "ksh": ".sh",
    "dash": ".sh",
}
TARGET_EXTENSIONS = {".py", ".sh"}


def detect_shebang(path):
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            first_line = f.readline().strip()
            if first_line.startswith("#!"):
                interpreter = first_line[2:].strip()
                if "/env " in interpreter:
                    interpreter = interpreter.split("/env ")[-1]
                else:
                    interpreter = os.path.basename(interpreter)
                for key, ext in SHEBANG_MAP.items():
                    if key in interpreter.lower():
                        return ext
    except OSError as e:
        print(f"Error reading {path}: {e}")
    return None


def should_rename(path, target_ext):
    current_ext = os.path.splitext(path)[1].lower()
    return current_ext != target_ext


def rename_file(path, target_ext):
    directory = os.path.dirname(path)
    basename = os.path.splitext(os.path.basename(path))[0]
    if not os.path.splitext(path)[1]:
        basename = os.path.basename(path)
    new_name = f"{basename}{target_ext}"
    new_path = os.path.join(directory, new_name)
    counter = 1
    while os.path.exists(new_path) and new_path != path:
        new_name = f"{basename}_{counter}{target_ext}"
        new_path = os.path.join(directory, new_name)
        counter += 1
    try:
        if new_path != path:
            os.rename(path, new_path)
            return new_path
    except OSError as e:
        print(f"Error renaming {path} to {new_path}: {e}")
        return None
    return None


def main():
    dry_run = "--dry-run" in sys.argv or "-n" in sys.argv
    verbose = "--verbose" in sys.argv or "-v" in sys.argv
    if dry_run:
        print("*** DRY RUN MODE - No files will be renamed ***\n")
    current_dir = os.getcwd()
    renamed_count = 0
    skipped_count = 0
    for item in os.listdir(current_dir):
        path = os.path.join(current_dir, item)
        if not os.path.isfile(path):
            continue
        target_ext = detect_shebang(path)
        if target_ext is None:
            if verbose:
                print(f"  SKIP: {item} (no recognized shebang)")
            continue
        if not should_rename(path, target_ext):
            if verbose:
                print(f"  SKIP: {item} (already has correct extension)")
            skipped_count += 1
            continue
        if dry_run:
            new_name = os.path.splitext(item)[0] + target_ext
            print(f"  WOULD RENAME: {item} -> {new_name}")
            renamed_count += 1
        else:
            result = rename_file(path, target_ext)
            if result:
                print(f"  RENAMED: {item} -> {os.path.basename(result)}")
                renamed_count += 1
            else:
                skipped_count += 1
    print("\nSummary:")
    if dry_run:
        print(f"  Would rename: {renamed_count} files")
    else:
        print(f"  Renamed: {renamed_count} files")
    print(f"  Skipped: {skipped_count} files")


if __name__ == "__main__":
    raise SystemExit(main())
