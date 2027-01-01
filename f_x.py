#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: List files modified within the last N minutes, newest first.

## Goal
With a single integer argument, scan the current tree (skipping .git paths, symlinks and heavy directories) and print files whose mtime age in minutes is at most N, sorted newest first: header "Found {n} file(s) modified in the last {m} minute(s):" then "{timestamp %Y-%m-%d %H:%M:%S} - {relative path}" per file, or "No files modified in the last {m} minute(s)".

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: the common scandir-based matcher (symlinks skipped, _RGLIB_SKIP_DIRS pruned, unreadable dirs silent, slashed patterns delegate to Path.rglob).
- check_file_age(path) -> tuple[str, datetime] | None: reads the module-global n_minutes; when (now minus st_mtime) divided by 60 is at most n_minutes returns (str(path), datetime.fromtimestamp(mtime)); OSError/PermissionError or too old → None.
- main(); entry raise SystemExit(main()).

## CLI contract (manual argv, no argparse)
Fewer than two argv entries → stdout "Usage: python script.py <minutes>", exit 1. n_minutes = int(argv[1]); ValueError → "Error: '{arg}' is not a valid integer", exit 1; negative → "Error: minutes must be a non-negative number", exit 1. n_minutes is a module-level global assigned in main before pool creation; multiprocessing children inherit it via fork.

## Behavior
Candidates: rglob(cwd, "*") filtered to regular non-symlink files with ".git" absent from the path parts; none → "No files found in current directory" and return. Prints "Checking {n} files for modifications in last {m} minute(s)..." plus a blank line, then a lazily imported Pool(8).map(check_file_age, files) with close and join; results sorted by mtime descending.

## Constraints
 with the annotations future import; stdlib only: datetime, fnmatch, os, pathlib, sys, time, multiprocessing.
"""

from __future__ import annotations
from datetime import datetime
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
import time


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


def check_file_age(path):
    try:
        mod_time = path.stat().st_mtime
        current_time = time.time()
        age_minutes = (current_time - mod_time) / 60
        if age_minutes <= n_minutes:
            mod_datetime = datetime.fromtimestamp(mod_time)
            return str(path), mod_datetime
    except (OSError, PermissionError):
        pass
    return None


def main():
    from multiprocessing import Pool

    global n_minutes
    if len(sys.argv) < 2:
        print("Usage: python script.py <minutes>")
        sys.exit(1)
    try:
        n_minutes = int(sys.argv[1])
    except ValueError:
        print(f"Error: '{sys.argv[1]}' is not a valid integer")
        sys.exit(1)
    if n_minutes < 0:
        print("Error: minutes must be a non-negative number")
        sys.exit(1)
    cwd = Path.cwd()
    all_files = [p for p in rglob(cwd, "*") if p.is_file() and not p.is_symlink() and ".git" not in p.parts]
    if not all_files:
        print("No files found in current directory")
        return
    print(f"Checking {len(all_files)} files for modifications in last {n_minutes} minute(s)...")
    print()
    pool = Pool(8)
    results = pool.map(check_file_age, all_files)
    pool.close()
    pool.join()
    recent_files = [r for r in results if r is not None]
    recent_files.sort(key=lambda x: x[1], reverse=True)
    if recent_files:
        print(f"Found {len(recent_files)} file(s) modified in the last {n_minutes} minute(s):\n")
        for path, mod_time in recent_files:
            print(f"{mod_time.strftime('%Y-%m-%d %H:%M:%S')} - {Path(path).relative_to(cwd)}")
    else:
        print(f"No files modified in the last {n_minutes} minute(s)")


if __name__ == "__main__":
    raise SystemExit(main())
