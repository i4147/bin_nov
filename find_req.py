#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement find_req.py, a search tool that reports which installed distributions in the Termux user site-packages declare a given package in their Requires-Dist metadata.

## Goal
Given a package name as argv[1], scan every METADATA file under /data/data/com.termux/files/home/.local/lib/python3.12/site-packages and print the directory name (the distribution) of each whose metadata contains a Requires-Dist line naming that package.

## Interface
- rglob(root, pattern="*", skip_dirs=None): Path.rglob replacement; returns a list of Path objects matched below root.
- process_file(path: Path, text: str) -> None: prints the parent directory name when the metadata mentions the target.
No main function: the main guard drives the scan.
Module constant _RGLIB_SKIP_DIRS: standard skip set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

## Behavior and Invariants
rglob contract: built on os.scandir; fnmatchcase name matching; never follows symlinks (skips symlinked files and dirs); prunes directories named in skip_dirs (default _RGLIB_SKIP_DIRS); unreadable directories (OSError) end that branch silently; patterns containing a slash delegate to Path.rglob.
Search root is the fixed site-packages path above; the target is sys.argv[1]. process_file reads the METADATA file, lowercases the content, and builds the search string as requires-dist: followed by a space and the target text; a containment hit prints the parent directory name of the metadata file (one line per matching distribution, in rglob order). Missing argv crashes with IndexError (the target is mandatory).

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib: fnmatch, os, pathlib, sys. No external dependencies; hardcoded Termux site-packages root; keep the rglob/process_file split and constant name.

## Known Issues
The source lowercased the file content but not the target text, so mixed-case targets never matched; the correct behavior compares both sides case-insensitively.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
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


def process_file(path: Path, text: str) -> None:
    path = Path(path)
    content = path.read_text().lower()
    target1 = "requires-dist: " + text
    if target1 in content:
        print(path.parent.name)


if __name__ == "__main__":
    cwd = Path("/data/data/com.termux/files/home/.local/lib/python3.12/site-packages")
    target = sys.argv[1]
    for path in rglob(cwd, "METADATA"):
        process_file(path, target)
