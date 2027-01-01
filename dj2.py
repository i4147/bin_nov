#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Delete .github folders and .gitignore files from a directory tree that is not a git repository.

## Goal
Working on the current directory: abort when that directory is a git repository (a .git subdirectory beside the resolved path), otherwise walk the whole tree and remove every .github directory and .gitignore file, printing each removal; individual failures are reported and never fatal.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: the common scandir-based matcher (symlinks skipped; _RGLIB_SKIP_DIRS pruned: .git, .hg, .svn, __pycache__, caches, .tox, .nox, venvs, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle; unreadable dirs silent; slashed patterns delegate to Path.rglob).
- is_git_repo_simple(folder_path: str | Path) -> bool: the expanduser-resolved path is a directory containing a .git directory; PermissionError/OSError prints "Error accessing path: {e}" and returns False.
- clean_non_git_dir() -> None: the entry point, called directly under the __main__ guard (no SystemExit).

## Behavior and messages
Repository → "Abort: '{dir}' is a Git repository. No files were deleted." and stop. Otherwise "Cleaning non-git directory: {dir}", then per rglob "*" entry: .github directories shutil.rmtree'd → "Removed directory: {relative path}" or "Failed to remove directory {path}: {e}"; .gitignore files unlinked → "Removed file:      {relative}" or "Failed to remove file {path}: {e}". Outer handling prints "Permission error scanning directory: {e}" for PermissionError and "An unexpected error occurred during cleanup: {e}" for anything else. All messages go to stdout.

## Constraints
 with the annotations future import; stdlib only: fnmatch, os, pathlib, shutil, typing.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
from typing import TYPE_CHECKING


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


def is_git_repo_simple(folder_path: str | Path) -> bool:

    try:
        target_dir = Path(folder_path).expanduser().resolve()
        return target_dir.is_dir() and (target_dir / ".git").is_dir()
    except (PermissionError, OSError) as e:
        print(f"Error accessing path: {e}")
        return False


def clean_non_git_dir() -> None:

    current_dir = Path.cwd().resolve()

    if is_git_repo_simple(current_dir):
        print(f"Abort: '{current_dir}' is a Git repository. No files were deleted.")
        return

    print(f"Cleaning non-git directory: {current_dir}\n")

    try:
        for path in list(rglob(current_dir, "*")):
            if path.is_dir() and path.name == ".github":
                try:
                    shutil.rmtree(path)
                    print(f"Removed directory: {path.relative_to(current_dir)}")
                except Exception as e:
                    print(f"Failed to remove directory {path}: {e}")

            elif path.is_file() and path.name == ".gitignore":
                try:
                    path.unlink()
                    print(f"Removed file:      {path.relative_to(current_dir)}")
                except Exception as e:
                    print(f"Failed to remove file {path}: {e}")

    except PermissionError as e:
        print(f"Permission error scanning directory: {e}")
    except Exception as e:
        print(f"An unexpected error occurred during cleanup: {e}")


if __name__ == "__main__":
    clean_non_git_dir()
