#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement flatten_only_children.py, a Termux CLI that collapses only-child subdirectory chains and deletes empty directories under a root.

## Goal
Repeatedly move the single subdirectory of a directory up to its parent until no such moves remain, then remove empty directories bottom-up. Prints [move], [skip], and [rm] progress lines.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks; skips the fixed set of VCS/cache/venv/node_modules/build dirs; slashed patterns delegate to Path.rglob.
- flatten_only_children(root_dir: str | Path) -> list[tuple[Path, Path]]: returns the (source, destination) move pairs.
- remove_empty_subdirs(root_dir: str | Path) -> list[Path]: returns the removed paths.
CLI (built in the main guard): positional root, nargs="?", default "."; then flatten_only_children(root) followed by remove_empty_subdirs(root).

## Behavior & Invariants
- Both functions resolve the root and require an existing directory; flatten raises NotADirectoryError otherwise.
- Flatten runs in passes: for each direct child directory of the root whose sole content is exactly one child directory, move that grandchild to root under its own name. A destination that already exists prints "[skip] <dst> already exists" and is not overwritten. Each move prints "[move] <src>  ->  <dst>". Passes repeat until one pass performs no move. A PermissionError while listing a directory skips that directory.
- Empty-dir removal sorts all walked paths by decreasing depth; each empty directory is removed with rmdir, printing "[rm]   <path>"; PermissionError is swallowed; symlinks are never followed.
- The root itself is never moved or removed; only directories beneath it are affected.

## Constraints
Termux shebang; from __future__ import annotations; stdlib only (fnmatch, os, pathlib, typing; argparse imported inside the main guard).
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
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


def flatten_only_children(root_dir: str | Path) -> list[tuple[Path, Path]]:

    root = Path(root_dir).resolve()
    if not root.is_dir():
        raise NotADirectoryError(root)
    moves: list[tuple[Path, Path]] = []
    while True:
        moved_this_pass = False
        for subdir in list(root.iterdir()):
            if not subdir.is_dir():
                continue
            try:
                children = list(subdir.iterdir())
            except PermissionError:
                continue
            if len(children) != 1 or not children[0].is_dir():
                continue
            src = children[0]
            dst = root / src.name
            if dst.exists():
                print(f"[skip] {dst} already exists")
                continue
            src.rename(dst)
            print(f"[move] {src}  ->  {dst}")
            moves.append((src, dst))
            moved_this_pass = True
        if not moved_this_pass:
            break
    return moves


def remove_empty_subdirs(root_dir: str | Path) -> list[Path]:

    root = Path(root_dir).resolve()
    removed: list[Path] = []
    for path in sorted(rglob(root, "*"), key=lambda p: len(p.parts), reverse=True):
        if path.is_dir():
            try:
                if not any(path.iterdir()):
                    path.rmdir()
                    print(f"[rm]   {path}")
                    removed.append(path)
            except PermissionError:
                pass
    return removed


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Flatten only-child subdirectory chains and remove empty dirs.")
    ap.add_argument("root", nargs="?", default=".", help="root directory (default: .)")
    args = ap.parse_args()
    flatten_only_children(args.root)
    remove_empty_subdirs(args.root)
