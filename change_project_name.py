#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI tool that renames a project's identifiers: given an old text and a replacement, it rewrites every text file under the current directory and renames every file and directory whose name contains the old text.

## Interface
- rglob(root, pattern="*", skip_dirs=None): scandir-based recursive matcher (fnmatchcase patterns, never follows symlinks, skips _RGLIB_SKIP_DIRS names such as .git, __pycache__, venvs, node_modules, caches, ignores unreadable dirs, slash patterns delegate to pathlib rglob).
- replace_in_file(path: Path, old: str, new: str) -> None: reads utf-8 with errors ignored; silently returns on UnicodeDecodeError or PermissionError or when old is absent; otherwise writes the fully replaced text back as utf-8.
- rename_path(path: Path, old: str, new: str) -> Path: when old is not in path.name return path unchanged; otherwise the target is the parent joined with the name with replacements; if the target exists print a two-line message (first line "path by name <target> already exists", second line "rename it manually") and return path; on any move failure return path; on success return the new Path.
- main() -> None.

## Behavior & Invariants
CLI: exactly two arguments (old, new) else print "Usage: <script> <text_to_change> <replacement_text>" and exit 1. Phase 1: for every rglob "*" path that is a file run replace_in_file. Phase 2: collect rglob "*" again, sort by number of path parts descending (deepest first so children rename before parents), then rename_path each.

## Constraints
; from __future__ import annotations; stdlib only: fnmatch, os, pathlib, shutil, sys.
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


def replace_in_file(path: Path, old: str, new: str) -> None:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except (UnicodeDecodeError, PermissionError):
        return
    if old not in text:
        return
    new_text = text.replace(old, new)
    path.write_text(new_text, encoding="utf-8")


def rename_path(path: Path, old: str, new: str) -> Path:
    if old not in path.name:
        return path
    new_name = path.name.replace(old, new)
    new_path = path.parent / new_name
    if new_path.exists():
        print(f"path by name {new_path} already exists\n rename it manually")
        return path
    try:
        shutil.move(str(path), str(new_path))
        return new_path
    except Exception:
        return path


def main() -> None:
    if len(sys.argv) != 3:
        print(f"Usage: {sys.argv[0]} <text_to_change> <replacement_text>")
        sys.exit(1)
    old = sys.argv[1]
    new = sys.argv[2]
    root = Path(".")
    for path in list(rglob(root, "*")):
        if path.is_file():
            replace_in_file(path, old, new)
    paths = sorted(rglob(root, "*"), key=lambda p: len(p.parts), reverse=True)
    for path in paths:
        rename_path(path, old, new)


if __name__ == "__main__":
    raise SystemExit(main())
