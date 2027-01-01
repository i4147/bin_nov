#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a file-age listing CLI: show the N least-recently-modified entries under the current directory, either top-level only or recursively, with full timestamps.

## Interface
- rglob(root, pattern="*", skip_dirs=None): standard scandir recursive matcher (fnmatchcase patterns, never follows symlinks, skips _RGLIB_SKIP_DIRS, ignores unreadable dirs).
- EXCLUDED_DIRS = {".git", "__pycache__"}: entries with any path part in this set are skipped, in addition to symlinks.
- format_time(ts: float | str) -> str: datetime.fromtimestamp(ts) formatted as "%Y-%m-%d %H:%M:%S".
- main() -> None. Uses dh.get_file_age(path), whose return value is passed straight into format_time, so it must be a numeric modification timestamp accepted by datetime.fromtimestamp.

## Behavior & Invariants
CLI without argparse: any first argument selects recursive mode, no arguments selects top-level mode; an optional second argument is N parsed as int, default 10. Top-level mode: cwd.glob("*") keeping files and directories. Recursive mode: rglob(cwd, "*") keeping files only. Both modes drop symlinks and entries with an EXCLUDED_DIRS part. Sort by st_mtime ascending, so the printed top N are the oldest entries, matching the module's purpose. Output: a leading blank line, the header "Top N fresh files:", a blank line, then one line per entry formatted "<formatted mtime>  -  <path relative to cwd>" with two spaces around the dash.

## Known Issues
The header wording says "fresh" but the ascending sort intentionally lists the oldest N; keep both the header text and the ascending order as specified.

## Spec Gaps
The exact return domain of dh.get_file_age (float timestamp versus string) is not observable here; it must be numeric for fromtimestamp to work.

## Constraints
; from __future__ import annotations; stdlib datetime/fnmatch/os/pathlib/sys; external dh.get_file_age as described.
"""

from __future__ import annotations
from datetime import datetime
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys

from dh import get_file_age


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


EXCLUDED_DIRS = {".git", "__pycache__"}


def format_time(ts: float | str) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def main() -> None:
    cwd = Path.cwd()
    files = []
    opt = "-r" if len(sys.argv) > 1 else "-g"
    N = int(sys.argv[2].strip()) if len(sys.argv) > 2 else 10
    if opt == "-g":
        for p in cwd.glob("*"):
            if p.is_symlink() or any(part in EXCLUDED_DIRS for part in p.parts):
                continue
            if p.is_file() or p.is_dir():
                files.append(p)
    elif opt == "-r":
        for p in rglob(cwd, "*"):
            if p.is_symlink() or any(part in EXCLUDED_DIRS for part in p.parts):
                continue
            if p.is_file():
                files.append(p)
    files.sort(key=lambda f: f.stat().st_mtime, reverse=False)
    print(f"\nTop {N} fresh files:\n")
    for f in files[:N]:
        mtime = get_file_age(f)
        print(f"{format_time(mtime)}  -  {f.relative_to(cwd)}")


if __name__ == "__main__":
    raise SystemExit(main())
