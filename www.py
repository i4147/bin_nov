#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement www.py, a script that moves every .whl file found under the current directory to /sdcard/whl, replacing any existing file there, and deletes the originals.

## Goal
Act as a wheel collector: sweep the cwd tree (skipping junk dirs and symlinks) for .whl files, copy each to the shared-storage wheel directory, then remove the source file, printing one progress line per move.

## Interface
- rglob(root, pattern="*", skip_dirs=None): Path.rglob replacement; returns a list of Path objects matched below root.
- No public main function: the script logic lives under the main guard and ends by printing done.
Module constant _RGLIB_SKIP_DIRS: standard skip set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

## Behavior and Invariants
rglob contract: built on os.scandir; fnmatchcase name matching; never follows symlinks (skips symlinked files and dirs); prunes directories named in skip_dirs (default _RGLIB_SKIP_DIRS); unreadable directories (OSError) end that branch silently; patterns containing a slash delegate to Path.rglob; matching directories are included in the results.
Script behavior: iterate rglob(Path.cwd(), "*.whl"). For each wheel: the target directory is /sdcard/whl, created with mkdir(exist_ok=True) when missing; the target path is the directory joined with the source file name; an existing target is unlinked first; the source bytes are read and written to the target; then the source file is unlinked; print <source name> -> <target name>. After the loop print done. No wheels found yields only the done line.

## Constraints
Shebang: Termux env python. No __future__ import. Stdlib only: fnmatch, os, pathlib. No external dependencies, no argparse; keep the rglob helper and the guard-only structure.

## Spec Gaps
None.
"""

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


if __name__ == "__main__":
    cwd = Path.cwd()
    for path in rglob(cwd, "*.whl"):
        fname = path.name
        target_dir = Path("/sdcard/whl")
        if not target_dir.exists():
            target_dir.mkdir(exist_ok=True)
        target_path = target_dir / fname
        if target_path.exists():
            target_path.unlink()
        data = path.read_bytes()
        target_path.write_bytes(data)
        path.unlink()
        print(f"{path.name} -> {target_path.name}")
    print("done")
