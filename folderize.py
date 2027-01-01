#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement folderize.py, which organizes the files of a directory tree into single-letter and 0-9 folders by filename initial.

## Goal
Move every regular file under a root into root/a, root/b, and so on for alphabetic initials, or root/0-9 for anything else, resolving name collisions with numeric suffixes, then prune emptied directories. Dry-run mode only reports.

## Interface
- _RGLIB_SKIP_DIRS and rglob(root, pattern="*", skip_dirs=None): the shared helper contract.
- get_target_folder_name(filename: str) -> str: an empty name or a non-alphabetic first character (digits included) yields "0-9"; otherwise the lowercased first character.
- cleanup_empty_dirs(root: Path) -> None: deepest-first over rglob(root, "*") sorted by path-part count descending; rmdir only directories other than root; success prints "Removed empty directory: {path}"; OSError is ignored.
- folderize_files(root: Path = Path.cwd()) -> None
Entry: the __main__ block builds an argparse parser with description "Organize files recursively into alphabetical folders"; positional directory, nargs "?", default "."; --dry-run store_true. argparse is imported inside the __main__ block; no main() function.

## Behavior & Invariants
- Live mode prints "Organizing files in: {resolved}" then runs folderize_files(resolved); dry-run prints "DRY RUN - Would organize files in: {resolved}", "Would process {n} files" (the rglob file count), and "Folders would be created: a/, b/, c/, ..., 0-9/" — no filesystem changes.
- folderize_files: candidate files are rglob(root) regular files whose path parts exclude .git; when none, print "No files found to organize." and return. Otherwise print "Found {n} files to organize."
- Per file: create target folder root/folder_name with exist_ok; a colliding destination name gets _1, _2, and so on appended before the suffix until free; when the destination differs from the source, shutil.move it. Print "Moved: {source} -> {destination}", or when a numeric suffix was needed "Moved and renamed: {original} -> {new name} (duplicate avoided)" and increment the renamed counter.
- After moving: print "Cleaning up empty directories...", run cleanup_empty_dirs(root), then print "✓ Organization complete!" with lines "  - Files processed: {n}", "  - Files renamed: {n}", "  - Folders created: a, b, c, ..., 0-9".

## Constraints
 Stdlib only: fnmatch.fnmatchcase, os, pathlib, shutil, argparse. No dh, no third-party. The default root argument binds Path.cwd() at definition time.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


def get_target_folder_name(filename: str) -> str:
    if not filename:
        return "0-9"
    first_char = filename[0].lower()
    if first_char.isalpha():
        return first_char
    elif first_char.isdigit():
        return "0-9"
    else:
        return "0-9"


def cleanup_empty_dirs(root: Path) -> None:
    for dir_path in sorted(rglob(root, "*"), key=lambda p: len(p.parts), reverse=True):
        if dir_path.is_dir() and dir_path != root:
            try:
                dir_path.rmdir()
                print(f"Removed empty directory: {dir_path}")
            except OSError:
                pass


def folderize_files(root: Path = Path.cwd()) -> None:
    files_to_move = []
    for item in rglob(root, "*"):
        if ".git" in item.parts:
            continue
        if item.is_file():
            files_to_move.append(item)
    if not files_to_move:
        print("No files found to organize.")
        return
    print(f"Found {len(files_to_move)} files to organize.")
    renamed_count = 0
    for path in files_to_move:
        original_name = path.name
        folder_name = get_target_folder_name(original_name)
        target_dir = root / folder_name
        target_dir.mkdir(exist_ok=True)
        target_path = target_dir / original_name
        counter = 1
        while target_path.exists():
            stem = path.stem
            suffix = path.suffix
            new_name = f"{stem}_{counter}{suffix}"
            target_path = target_dir / new_name
            counter += 1
        if target_path != path:
            shutil.move(str(path), str(target_path))
            if counter > 1:
                renamed_count += 1
                print(f"Moved and renamed: {original_name} -> {target_path.name} (duplicate avoided)")
            else:
                print(f"Moved: {path} -> {target_path}")
    print("\nCleaning up empty directories...")
    cleanup_empty_dirs(root)
    print("\n✓ Organization complete!")
    print(f"  - Files processed: {len(files_to_move)}")
    print(f"  - Files renamed: {renamed_count}")
    print("  - Folders created: a, b, c, ..., 0-9")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Organize files recursively into alphabetical folders")
    parser.add_argument("directory", nargs="?", default=".", help="Directory to organize (default: current directory)")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be moved without actually moving files")
    args = parser.parse_args()
    target_dir = Path(args.directory).resolve()
    if args.dry_run:
        print(f"DRY RUN - Would organize files in: {target_dir}")
        file_count = sum(1 for _ in rglob(target_dir, "*") if _.is_file())
        print(f"Would process {file_count} files")
        print("Folders would be created: a/, b/, c/, ..., 0-9/")
    else:
        print(f"Organizing files in: {target_dir}")
        folderize_files(target_dir)
