#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement pyco.py, a CLI that deletes every __pycache__ directory under the current directory and reports the reclaimed space.

## Goal
Recursively locate __pycache__ directories below a start directory (skipping junk dirs and symlinks during discovery), remove each with its contents, and print the number removed and total bytes freed.

## Interface
- rglob(root, pattern="*", skip_dirs=None): Path.rglob replacement; returns a list of Path objects matched below root.
- clean_pycache(start_dir: Path = Path.cwd()) -> None: the whole operation.
Module constant _RGLIB_SKIP_DIRS: standard skip set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

## Behavior and Invariants
rglob contract: built on os.scandir; fnmatchcase name matching; never follows symlinks (skips symlinked files and dirs); prunes directories named in skip_dirs (default _RGLIB_SKIP_DIRS); unreadable directories (OSError) end that branch silently; patterns containing a slash delegate to Path.rglob; matching directories are included, so the __pycache__ pattern yields the directories themselves.
clean_pycache: for each rglob(start_dir, "__pycache__") result that still exists, add its dh.gsz size to the reclaimed total, count it, and remove the whole tree with shutil.rmtree (given the string path). With removals, print two lines: a bullet line with Total size freed: <dh.fsz size> and a bullet line dirs removed: <count>, each prefixed by three spaces. Nothing found: print nothing found. exactly.
Script entry: clean_pycache(Path.cwd()) under the main guard.

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib: fnmatch, os, pathlib, shutil. External dh names exactly: fsz, gsz (gsz aggregates a directory tree's bytes). Keep the rglob/clean_pycache split and the constant name.

## Spec Gaps
None.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil

from dh import fsz, gsz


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


def clean_pycache(start_dir: Path = Path.cwd()) -> None:
    removed = 0
    sz = 0
    for path in rglob(start_dir, "__pycache__"):
        if path.exists():
            sz += gsz(path)
            removed += 1
            shutil.rmtree(str(path))
    if removed:
        print(f"   • Total size freed: {fsz(sz)}")
        print(f"   • dirs removed: {removed}")
    else:
        print("nothing found.")


if __name__ == "__main__":
    cwd = Path.cwd()
    clean_pycache(cwd)
