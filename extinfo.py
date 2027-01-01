#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement extinfo.py, a CLI that reports how many files of a given extension exist under the current directory and their total size.

## Goal
Given an extension like py or .txt, recursively count matching files below the cwd (skipping junk dirs and symlinks) and print the count and aggregated size in human-readable form.

## Interface
- rglob(root, pattern="*", skip_dirs=None): Path.rglob replacement; returns a list of Path objects matched below root.
- main() -> None: CLI using sys.argv.
Module constant _RGLIB_SKIP_DIRS: standard skip set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

## Behavior and Invariants
rglob contract: built on os.scandir; fnmatchcase name matching; never follows symlinks (skips symlinked files and dirs); prunes directories named in skip_dirs (default _RGLIB_SKIP_DIRS); unreadable directories (OSError) end that branch silently; patterns containing a slash delegate to Path.rglob; matching directories are included.
main: with fewer than two argv entries print a usage block (Usage: script.py <extension> and an Example line) and exit 1. Strip any leading dots from the argument, then search rglob(cwd, *.<ext>). No matches: print No .<ext> files found in current directory and exit 0. Otherwise print two lines: Total number of .<ext> files: N and Total size of .<ext> files: <size>, where size is the sum of st_size over the matched paths rendered by dh.fsz. Note the size sum stats every matched path directly (stat may raise on raced deletions; no special handling required).

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib: fnmatch, os, pathlib, sys. External: dh.fsz (human-readable size formatter). Keep the rglob/main split and constant name.

## Known Issues
The original entry wrapped the exit value in a second SystemExit, forcing exit status 1; exit with main's return value directly.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys

from dh import fsz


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


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: script.py <extension>")
        print("Example: script.py py")
        sys.exit(1)
    ext = sys.argv[1].lstrip(".")
    cwd = Path.cwd()
    files = list(rglob(cwd, f"*.{ext}"))
    if not files:
        print(f"No .{ext} files found in current directory")
        sys.exit(0)
    total_size = sum(f.stat().st_size for f in files)
    count = len(files)
    print(f"Total number of .{ext} files: {count}")
    print(f"Total size of .{ext} files: {fsz(total_size)}")


if __name__ == "__main__":
    raise SystemExit(main())
