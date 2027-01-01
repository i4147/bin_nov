#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement checkshebang.py, a CLI that detects Python files containing more than one shebang line in the current directory tree.

## Goal
Recursively find *.py files below the cwd (skipping junk dirs and symlinks) and report every file whose content has two or more lines starting with a shebang marker. Detection only: files are never modified.

## Interface
- rglob(root, pattern="*", skip_dirs=None): Path.rglob replacement; returns a list of Path objects matched below root.
- fix_file(path: Path) -> bool: true when the file contains more than one shebang line.
- main() -> None: report driver.
Module constant _RGLIB_SKIP_DIRS: standard skip set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

## Behavior and Invariants
rglob contract: built on os.scandir; fnmatchcase name matching; never follows symlinks (skips symlinked files and dirs); prunes directories named in skip_dirs (default _RGLIB_SKIP_DIRS); unreadable directories (OSError) end that branch silently; patterns containing a slash delegate to Path.rglob; matching directories are included.
fix_file: read the file as UTF-8 ignoring decode errors, split into lines without line endings, count lines starting with the shebang marker, and return whether that count exceeds one; an empty file returns False.
main: iterate rglob(cwd, *.py); for each positive detection print the full path followed by " has 2 shebang" and count it; finish with a blank line and Done. Updated <N> files. (report wording only, nothing is written).

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib only: fnmatch, os, pathlib. No external dependencies. Keep the rglob/fix_file/main split and the constant name.

## Known Issues
Despite the fix_file name and the Updated wording, the operation is detection-only; the specified behavior keeps that report-only contract.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path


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


def fix_file(path: Path) -> bool:
    text = path.read_text(encoding="utf-8", errors="ignore")
    lines = text.splitlines(keepends=False)
    if not lines:
        return False
    i = 0
    for line in lines:
        if line.startswith("#!"):
            i += 1
    return i > 1


def main() -> None:
    fixed = 0
    cwd = Path.cwd()
    for file in rglob(cwd, "*.py"):
        if fix_file(file):
            fixed += 1
            print(f"{file} has 2 shebang")
    print(f"\nDone. Updated {fixed} files.")


if __name__ == "__main__":
    raise SystemExit(main())
