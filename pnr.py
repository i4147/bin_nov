#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI batch-renaming tool that removes or replaces a substring in file and directory names, or renames files by a numbered template, with dry-run and recursive modes.

## Goal
A renaming utility for Termux/Android operating on the current working directory by default. Three mutually exclusive operations selected by flag: remove a substring from names, replace one substring with another, or rename files using a template plus zero-padded sequence numbers. Supports --dry-run (print planned renames without touching anything) and --recursive (descend into subdirectories). Each rename prints "{old path} -> {new name}"; a final count line reports how many items were processed.

## Interface
CLI (prog defaults to the script name):
- Exactly one of a required mutually exclusive group: -r/--remove STRING (metavar STRING), -s/--replace taking exactly two values (metavars STR1 STR2), -t/--template NAME (metavar NAME).
- --dry-run (store_true), --recursive (store_true).
- RawDescriptionHelpFormatter with a short examples epilog; description mentions pathlib.
Functions (return the number of actual renames):
- remove_string_from_names(string_to_remove: str, dry_run: bool = False, recursive: bool = False, current_path: Path = Path.cwd()) -> int
- replace_string_in_names(str1: str, str2: str, dry_run: bool = False, recursive: bool = False, current_path: Path = Path.cwd()) -> int
- rename_by_template(template: str, dry_run: bool = False, recursive: bool = False, current_path: Path = Path.cwd()) -> int
- should_skip(path) -> bool
Module constant: SKIP_DIRS = {".git"}.

## Behavior & Invariants
- should_skip: True for symlinks and for any path whose parts contain a SKIP_DIRS name.
- Remove/replace: iterate current_path.iterdir(); on PermissionError print "Permission denied: {dir}" and return the count so far. For each non-skipped file or directory whose name contains the search string: compute the new name (substring removed or replaced); if the result would be blank or whitespace-only print a warning naming the item and skip it; if the target name already exists, obtain a non-clashing path via dh.unique_path instead of overwriting. Dry run prints "[DRY RUN] Would rename: {item} -> {new_name}"; otherwise rename, print "{item} -> {new_name}" and increment the count; OSError prints "Error renaming '{name}': {e}" and continues. When recursive, also recurse into each item that is still a directory at its original path after processing (a directory that was just renamed is not descended into). Dry runs are not counted.
- Template mode: files only, never directories, excluding the running script's own file name. Sequence padding is 1/2/3/4 digits for fewer than 10/100/1000/other files. Files are processed in sorted order starting at 1; the new name is template + zero-padded number + original suffix; identical names are skipped; collisions resolved with unique_path; same dry-run/error handling. With --recursive, each non-skipped subdirectory is processed after the current one.
- main prints "Working in directory: {cwd}", "Recursive mode enabled" and a "DRY RUN MODE - No actual changes will be made" banner as applicable, an operation banner per mode, then "Operation completed. {count} items processed.". KeyboardInterrupt and unexpected exceptions print a message and exit 1; normal exit is 0.

## Constraints
Shebang line exactly #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations; stdlib argparse, pathlib, sys only, plus dh.unique_path as the sole external helper (given a taken path, returns a derived Path that does not currently exist).
"""

from __future__ import annotations
import argparse
from pathlib import Path
import sys

from dh import unique_path


SKIP_DIRS = {".git"}


def remove_string_from_names(
    string_to_remove: str, dry_run: bool = False, recursive: bool = False, current_path: Path = Path.cwd()
) -> int:
    renamed_count = 0
    try:
        items = current_path.iterdir()
    except PermissionError:
        print(f"Permission denied: {current_path}")
        return renamed_count
    for item in items:
        if should_skip(item):
            continue
        if (item.is_file() or item.is_dir()) and string_to_remove in item.name:
            new_name = item.name.replace(string_to_remove, "")
            if not new_name.strip():
                print(f"Warning: Removing '{string_to_remove}' would make name empty for '{item.name}'")
                continue
            new_path = current_path / new_name
            if new_path.exists():
                new_path = unique_path(new_path)
            if dry_run:
                print(f"[DRY RUN] Would rename: {item} -> {new_name}")
            else:
                try:
                    item.rename(new_path)
                    print(f"{item} -> {new_name}")
                    renamed_count += 1
                except OSError as e:
                    print(f"Error renaming '{item.name}': {e}")
        if recursive and item.is_dir():
            renamed_count += remove_string_from_names(string_to_remove, dry_run, recursive, item)
    return renamed_count


def replace_string_in_names(
    str1: str, str2: str, dry_run: bool = False, recursive: bool = False, current_path: Path = Path.cwd()
) -> int:
    renamed_count = 0
    try:
        items = current_path.iterdir()
    except PermissionError:
        print(f"Permission denied: {current_path}")
        return renamed_count
    for item in items:
        if should_skip(item):
            continue
        if (item.is_file() or item.is_dir()) and str1 in item.name:
            new_name = item.name.replace(str1, str2)
            if not new_name.strip():
                print(f"Warning: Replacing '{str1}' with '{str2}' would make name empty for '{item.name}'")
                continue
            new_path = current_path / new_name
            if new_path.exists():
                new_path = unique_path(new_path)
            if dry_run:
                print(f"[DRY RUN] Would rename: {item} -> {new_name}")
            else:
                try:
                    item.rename(new_path)
                    print(f"{item} -> {new_name}")
                    renamed_count += 1
                except OSError as e:
                    print(f"Error renaming '{item.name}': {e}")
        if recursive and item.is_dir():
            renamed_count += replace_string_in_names(str1, str2, dry_run, recursive, item)
    return renamed_count


def should_skip(path):
    path = Path(path)
    if path.is_symlink():
        return True
    return any(part in SKIP_DIRS for part in path.parts)


def rename_by_template(
    template: str, dry_run: bool = False, recursive: bool = False, current_path: Path = Path.cwd()
) -> int:
    renamed_count = 0
    try:
        files = [f for f in current_path.iterdir() if f.is_file() and (not should_skip(f))]
        script_name = Path(__file__).name
        files = [f for f in files if f.name != script_name]
        if files:
            file_count = len(files)
            if file_count < 10:
                padding = 1
            elif file_count < 100:
                padding = 2
            elif file_count < 1000:
                padding = 3
            else:
                padding = 4
            for i, path in enumerate(sorted(files), 1):
                _name, ext = (path.stem, path.suffix)
                number_str = str(i).zfill(padding)
                new_name = f"{template}{number_str}{ext}"
                if new_name == path.name:
                    continue
                new_path = current_path / new_name
                if new_path.exists():
                    new_path = unique_path(new_path)
                if dry_run:
                    print(f"[DRY RUN] Would rename: {path.name} -> {new_name}")
                else:
                    try:
                        path.rename(new_path)
                        print(f"{path.name} -> {new_name}")
                        renamed_count += 1
                    except OSError as e:
                        print(f"Error renaming '{path.name}': {e}")
    except PermissionError:
        print(f"Permission denied: {current_path}")
        return renamed_count
    if recursive:
        try:
            for item in current_path.iterdir():
                if item.is_dir() and (not should_skip(item)):
                    renamed_count += rename_by_template(template, dry_run, recursive, item)
        except PermissionError:
            print(f"Permission denied accessing subdirectory in {current_path}")
    return renamed_count


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Rename files and directories using pathlib",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='\n  Examples:\n  python pnr.py -r "old_string"\n        ',
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("-r", "--remove", metavar="STRING", help="Remove specified string from file and directory names")
    group.add_argument(
        "-s", "--replace", nargs=2, metavar=("STR1", "STR2"), help="Replace STR1 with STR2 in file and directory names"
    )
    group.add_argument("-t", "--template", metavar="NAME", help="Rename files using template with sequential numbering")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be renamed without actually doing it")
    parser.add_argument("--recursive", action="store_true", help="Process directories recursively")
    args = parser.parse_args()
    cwd = Path.cwd()
    print(f"Working in directory: {cwd}")
    if args.recursive:
        print("Recursive mode enabled")
    if args.dry_run:
        print("DRY RUN MODE - No actual changes will be made\n")
    try:
        if args.remove:
            print(f"Removing '{args.remove}' from names...")
            count = remove_string_from_names(args.remove, args.dry_run, args.recursive)
            print(f"\nOperation completed. {count} items processed.")
        elif args.replace:
            str1, str2 = args.replace
            print(f"Replacing '{str1}' with '{str2}' in names...")
            count = replace_string_in_names(str1, str2, args.dry_run, args.recursive)
            print(f"\nOperation completed. {count} items processed.")
        elif args.template:
            print(f"Renaming files using template '{args.template}'...")
            count = rename_by_template(args.template, args.dry_run, args.recursive)
            print(f"\nOperation completed. {count} items processed.")
    except KeyboardInterrupt:
        print("\nOperation cancelled by user.")
        sys.exit(1)
    except Exception as e:
        print(f"An error occurred: {e}")
        sys.exit(1)


if __name__ == "__main__":
    raise SystemExit(main())
