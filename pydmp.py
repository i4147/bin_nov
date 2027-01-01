#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement pydmp.py, a CLI that removes every empty directory in the current directory tree, deepest first.

## Goal
Find all directories below the cwd (skipping junk dirs and symlinks during discovery), attempt to rmdir each from the deepest level upward so nested empties collapse in one pass, and report the count.

## Interface
- rglob(root, pattern="*", skip_dirs=None): Path.rglob replacement; returns a list of Path objects matched below root.
- main() -> None: the whole operation.
Module constant _RGLIB_SKIP_DIRS: standard skip set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

## Behavior and Invariants
rglob contract: built on os.scandir; fnmatchcase name matching; never follows symlinks (skips symlinked files and dirs); prunes directories named in skip_dirs (default _RGLIB_SKIP_DIRS); unreadable directories (OSError) end that branch silently; patterns containing a slash delegate to Path.rglob; matching directories are included.
main: collect rglob(cwd, "*") entries that are directories, sort them by the length of their path parts descending (deepest first), then for each try rmdir; success prints removing empty dir: <path> and increments the counter; an OSError (non-empty or otherwise undeletable) is swallowed silently. Finish with total <count> empty dirs removed. Note the single-pass design relies on the depth ordering, so a directory emptied by an earlier removal in the same run is also deleted.
Script entry: run main() and exit with its return.

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib only: fnmatch, os, pathlib. No external dependencies, no argparse. Keep the rglob/main split and the exact constant name.

## Known Issues
The original entry wrapped the exit value in a second SystemExit only where applicable; here exit plainly after main().

## Spec Gaps
None beyond the entry-form note above.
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


def main() -> None:
    count = 0
    root = Path.cwd()
    dirs = [p for p in rglob(root, "*") if p.is_dir()]
    dirs.sort(key=lambda p: len(p.parts), reverse=True)
    for dir_path in dirs:
        try:
            dir_path.rmdir()
            print(f"removing empty dir: {dir_path}")
            count += 1
        except OSError:
            pass
    print(f"total {count} empty dirs removed")


if __name__ == "__main__":
    raise SystemExit(main())
