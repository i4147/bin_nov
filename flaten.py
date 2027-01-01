#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement flaten.py, a Termux CLI that flattens a directory tree by moving every file to the root and removing the emptied subdirectories.

## Goal
Move all files found anywhere under the target directory up into the directory itself, resolving name collisions with numbered copies, then delete the now-empty directories deepest-first. Progress and summary lines are printed throughout.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks; skips the fixed set of VCS/cache/venv/node_modules/build dirs; slashed patterns delegate to Path.rglob.
- unique_target(target: Path) -> Path: the target itself when it does not exist; otherwise "<stem>_<counter><suffix>" with counter starting at 1 and incrementing until free.
- flatten_directory(directory=".") -> None; main() (no annotations); entry under the main guard via raise SystemExit(main()).

## Behavior & Invariants
- main() takes the directory from argv[1], defaulting to ".".
- A non-directory target prints "Error: <path> is not a valid directory" and returns.
- Announce the directory being flattened, count the files found ("Found <n> file(s) to move"), and print "No files found in subdirectories." when there are none.
- Each file moves to root/<name> via shutil.move; a file already at the root is skipped; a collision renames the destination with unique_target and prints a "Renaming: ... (name already taken)" line; move failures print the error and continue. Count moved and renamed totals and print them.
- Afterwards, all walked directories sorted by decreasing depth are removed with rmdir when empty, printing "Removed empty directory: <path>"; removal errors are printed and do not stop the loop. Print the removed count, then "Flattening complete!".

## Constraints
Termux shebang; from __future__ import annotations; stdlib only (fnmatch, os, pathlib, shutil, sys).
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
import sys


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


def unique_target(target: Path) -> Path:
    if not target.exists():
        return target
    stem = target.stem
    suffix = target.suffix
    parent = target.parent
    counter = 1
    while True:
        candidate = parent / f"{stem}_{counter}{suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def flatten_directory(directory="."):
    root = Path(directory).resolve()
    if not root.is_dir():
        print(f"Error: {root} is not a valid directory")
        return
    print(f"Flattening directory: {root}")
    files_to_move = [path for path in rglob(root, "*") if path.is_file()]
    if not files_to_move:
        print("No files found in subdirectories.")
        return
    print(f"Found {len(files_to_move)} file(s) to move")
    moved_count = 0
    renamed_count = 0
    for path in files_to_move:
        target_path = root / path.name
        if target_path == path:
            continue
        if target_path.exists():
            new_target = unique_target(target_path)
            print(f"Renaming: {path.name} -> {new_target.name} (name already taken)")
            target_path = new_target
            renamed_count += 1
        try:
            shutil.move(str(path), str(target_path))
            print(f"Moved: {path} -> {target_path}")
            moved_count += 1
        except Exception as e:
            print(f"Error moving {path}: {e}")
    print(f"\nMoved {moved_count} file(s), {renamed_count} renamed due to collisions")
    all_dirs = sorted((p for p in rglob(root, "*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True)
    removed_dirs = 0
    for subdir in all_dirs:
        try:
            if not any(subdir.iterdir()):
                subdir.rmdir()
                print(f"Removed empty directory: {subdir}")
                removed_dirs += 1
        except Exception as e:
            print(f"Error removing {subdir}: {e}")
    print(f"\nRemoved {removed_dirs} empty directory(ies)")
    print("Flattening complete!")


def main():
    target_dir = sys.argv[1] if len(sys.argv) > 1 else "."
    flatten_directory(target_dir)


if __name__ == "__main__":
    raise SystemExit(main())
