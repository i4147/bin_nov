#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement similar_size_files.py, a CLI that finds distinct files of identical byte size in the current directory tree and prints them grouped.

## Goal
Walk the cwd recursively (skipping junk directories and symlinks), bucket every regular file by its size in bytes, and print every bucket holding more than one file, so users can spot same-size file families.

## Interface
- rglob(root, pattern="*", skip_dirs=None): Path.rglob replacement; returns a list of Path objects matched below root.
- main() -> None: report generator; exit via main()'s return (None).
Module constant _RGLIB_SKIP_DIRS: the standard skip set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

## Behavior and Invariants
rglob contract: built on os.scandir; matches entry names against pattern with fnmatchcase; never follows symlinks (skips symlinked files and dirs); prunes directories whose name is in skip_dirs (defaults to _RGLIB_SKIP_DIRS); tolerates unreadable directories (OSError ends that branch); a pattern containing a slash delegates to Path.rglob; directories matching the pattern are included in results.
main: collect rglob(cwd, "*") entries that are existing regular files and not symlinks and contain no .git part; group each file's gsz size under its file name in a dict; iterate sizes in sorted ascending order and for every size with more than one name print the size in cyan followed by one indented bullet line per name (four spaces, dash, name). No matches: print nothing.

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib only: fnmatch (fnmatchcase), os, pathlib. External: dh.cprint (colored print) and dh.gsz (byte size of a file or directory tree). Keep the rglob/main split and the exact constant name.

## Known Issues
The original entry wrapped the exit value in a second SystemExit, forcing exit status 1; exit with main's return value directly.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path

from dh import cprint, gsz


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
    root = Path.cwd()
    kp = {}
    files = [p for p in rglob(root, "*") if p.is_file() and p.exists() and not p.is_symlink() and ".git" not in p.parts]
    for f in files:
        path = Path(root / f)
        psz = gsz(path)
        kp.setdefault(psz, []).append(path.name)
    orig = kp
    kz = sorted(kp.keys())
    pk = {}
    for x in kz:
        pk[x] = orig.get(x)
    for k, v in pk.items():
        if len(v) > 1:
            cprint(f"{k}:", color="cyan")
            for i in v:
                print(f"    - {i}")


if __name__ == "__main__":
    raise SystemExit(main())
