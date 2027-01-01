#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement collect_files.py, a stdlib-only Termux script that gathers all files of one extension scattered under the current directory into a single folder named after that extension.

## Goal
Given an extension, create (if needed) a directory ./extension under the current working directory and copy every matching file from the whole tree into it, renaming on collision with a numeric suffix. CLI: exactly one argument, the extension (lowercased, leading dots stripped); wrong argument count prints "Usage: python collect_files.py <extension>" and exits 1.

## Interface
- rglob(root, pattern="*", skip_dirs=None): recursive fnmatch matcher built on os.scandir; returns a list of Path; never follows or returns symlinks; silently ignores unreadable directories (OSError); does not descend into names in the skip-dir set (default _RGLIB_SKIP_DIRS: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); entries inside skipped dirs still match if their name fits the pattern; patterns containing a slash delegate to pathlib root.rglob(pattern).
- unique_destination_path(dest_dir: Path, filename: str) -> Path: returns dest_dir/filename when free; otherwise stem_1suffix, stem_2suffix, incrementing until a free name is found.
- collect_files_by_extension(extension: str) -> None. Entry under the main guard performs the usage check and calls it with the normalized extension.

## Behavior and Invariants
The destination directory is cwd/extension, created with parents as needed. Matching uses rglob(cwd, "*.{extension}") with the pattern built from the sanitized extension; matching is case-sensitive fnmatch, so uppercase-extension files do not match. For each match that is a regular file and lies outside the destination directory (destination never among its parents): compute a unique destination name and shutil.copy2 it, printing "Copied: {source} -> {destination}"; per-file failures of any kind print "Error copying {path}: {error}" and do not stop the loop. Files already inside the destination directory are never re-copied. Finally print a blank line, "Finished collecting files.", and "Total files copied: {n}" where n counts successful copies only.

## Constraints
; from __future__ import annotations. Stdlib only: fnmatch (fnmatchcase), os, pathlib, shutil, sys.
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


def unique_destination_path(dest_dir: Path, filename: str) -> Path:
    candidate = dest_dir / filename
    if not candidate.exists():
        return candidate
    stem = Path(filename).stem
    suffix = Path(filename).suffix
    counter = 1
    while True:
        candidate = dest_dir / f"{stem}_{counter}{suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def collect_files_by_extension(extension: str) -> None:
    cwd = Path.cwd()
    target_dir = cwd / extension
    target_dir.mkdir(parents=True, exist_ok=True)
    copied_count = 0
    for path in rglob(cwd, f"*.{extension}"):
        if path.is_file() and target_dir not in path.parents:
            try:
                destination_path = unique_destination_path(target_dir, path.name)
                shutil.copy2(path, destination_path)
                print(f"Copied: {path} -> {destination_path}")
                copied_count += 1
            except Exception as e:
                print(f"Error copying {path}: {e}")
    print("\nFinished collecting files.")
    print(f"Total files copied: {copied_count}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python collect_files.py <extension>")
        sys.exit(1)
    file_extension = sys.argv[1].lower().strip(".")
    collect_files_by_extension(file_extension)
