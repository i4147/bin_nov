#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement compare_dirz.py, a stdlib-only Termux CLI tool that compares two directory trees by SHA-256 content hashes and writes the result as three report files in the current directory.

## Goal
Given two directory paths, hash every regular file in each tree (relative paths as keys), classify each file of the first tree as unchanged, changed, or missing in the second tree, and write dir1.txt (changed), common.txt (unchanged), and only_in_dir1.txt (absent from the second tree). Files that exist only in the second tree are not reported.

## Interface
- rglob(root, pattern="*", skip_dirs=None): recursive fnmatch matcher built on os.scandir; returns a list of Path; never follows or returns symlinks; silently ignores unreadable directories (OSError); does not descend into names in the skip-dir set (default _RGLIB_SKIP_DIRS: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); entries inside skipped directories still match the pattern if their name fits; patterns containing a slash delegate to pathlib root.rglob(pattern).
- file_hash(path: Path, block_size=65536) -> str: SHA-256 hexdigest of the file read in block_size chunks.
- build_hash_map(root_path: Path): dict mapping each regular file's path relative to root_path (as string) to its hash.
- compare_dirs(dir1_str: str, dir2_str: str) -> None.
- CLI: fewer than two arguments prints "Usage: python compare_dirz.py <dir1> <dir2>" and exits 1; otherwise compare and print "Comparison complete. See dir1.txt, common.txt, only_in_dir1.txt". Entry under the main guard.

## Behavior and Invariants
Only entries that are regular files are hashed. Comparison walks the first map: a relative path absent from the second map goes to only_in_dir1, an equal hash to common, a differing hash to changed. Each report file contains the matching relative paths joined by newlines (possibly empty), written as utf-8 into the current working directory regardless of where the compared dirs live.

## Constraints
; from __future__ import annotations. Stdlib only: fnmatch (fnmatchcase), hashlib, os, pathlib, sys.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import hashlib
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


def file_hash(path: Path, block_size=65536) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(block_size):
            h.update(chunk)
    return h.hexdigest()


def build_hash_map(root_path: Path):
    hash_map = {}
    for item in rglob(root_path, "*"):
        if item.is_file():
            rel = item.relative_to(root_path)
            hash_map[str(rel)] = file_hash(item)
    return hash_map


def compare_dirs(dir1_str: str, dir2_str: str) -> None:
    dir1 = Path(dir1_str)
    dir2 = Path(dir2_str)
    map1 = build_hash_map(dir1)
    map2 = build_hash_map(dir2)
    changed = []
    common = []
    only_in_dir1 = []
    for rel_path, h1 in map1.items():
        if rel_path not in map2:
            only_in_dir1.append(rel_path)
        elif h1 == map2[rel_path]:
            common.append(rel_path)
        else:
            changed.append(rel_path)
    Path("dir1.txt").write_text("\n".join(changed), encoding="utf-8")
    Path("common.txt").write_text("\n".join(common), encoding="utf-8")
    Path("only_in_dir1.txt").write_text("\n".join(only_in_dir1), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python compare_dirz.py <dir1> <dir2>")
        sys.exit(1)
    DIR1 = sys.argv[1]
    DIR2 = sys.argv[2]
    compare_dirs(DIR1, DIR2)
    print("Comparison complete. See dir1.txt, common.txt, only_in_dir1.txt")
