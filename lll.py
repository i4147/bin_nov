#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an ls-like newest-first listing: print every file under the current directory (recursively, newest modification first) as colored name, size and time fields, skipping directories.

## Interface
- rglob(root, pattern="*", skip_dirs=None): standard scandir recursive matcher (fnmatchcase patterns, never follows symlinks, skips _RGLIB_SKIP_DIRS, ignores unreadable dirs).
- EXCLUDED = {".mypy_cache", ".ruff_cache", ".git", "__pycache__"}: paths with any of these parts are dropped.
- Uses dh.gsz(path) for the raw size of a path and dh.fsz(size) for its human-readable rendering.
- No argparse and no named entry function; the whole program lives in the main guard.

## Behavior & Invariants
Collect rglob(cwd, "*") and sort by st_mtime descending (newest first). Skip directories entirely, producing no output line for them. Each remaining entry prints one line of three ANSI-colored bold-italic fields: the name truncated to 24 characters and left-justified to 25 (blue for regular files, magenta for symlinks), the size field in cyan, and the modification time as "%H:%M" in yellow, each field followed by an explicit reset. Size field: symlinks render the literal label "symlink"; regular files render str(fsz(gsz(path))) left-padded with spaces to 9 characters (two extra spaces when it is 7 long, one when it is 8). Entries that cannot be stat'd will raise; assume statable paths.

## Constraints
; from __future__ import annotations; stdlib datetime/fnmatch/os/pathlib only; external dh (fsz, gsz) as described.
"""

from __future__ import annotations
import datetime
from fnmatch import fnmatchcase
import os
from pathlib import Path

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


EXCLUDED = {".mypy_cache", ".ruff_cache", ".git", "__pycache__"}
if __name__ == "__main__":
    cwd = Path.cwd()
    for path in sorted(rglob(cwd, "*"), key=lambda e: e.stat().st_mtime, reverse=True):
        if any(pat in path.parts for pat in EXCLUDED):
            continue
        mtime = datetime.datetime.fromtimestamp(path.stat().st_mtime).strftime("%H:%M")
        if path.is_dir():
            continue
        elif path.is_symlink():
            sz = " \x1b[05;95msymlink "
        else:
            sz = str(fsz(gsz(path)))
            if len(sz) == 7:
                sz = "  " + sz
            if len(sz) == 8:
                sz = " " + sz
        if path.is_symlink():
            print(f"\x1b[05;95m{path.name[:24]:25}\x1b[0m", end=" ")
        else:
            print(f"\x1b[05;94m{path.name[:24]:25}\x1b[0m", end=" ")
        print(f"\x1b[05;96m{sz}\x1b[0m", end=" ")
        print(f"\x1b[05;93m{mtime}\x1b[0m")
