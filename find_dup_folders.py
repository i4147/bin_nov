#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement find_dup_folders.py, a Termux script that finds duplicate folders under the current directory by content hash and reports them as JSON.

## Goal
Hash every directory under the working directory (relative file names plus file contents), group folders with identical hashes, print duplicate groups, and write a JSON report of non-nested duplicates to /sdcard/dupdirs.json.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks; skips the fixed set of VCS/cache/venv/node_modules/build dirs; slashed patterns delegate to Path.rglob.
- is_nested(path1: Path, path2: Path) -> bool: True when either resolved path lies inside the other.
- hash_folder(folder_path: Path) -> str: xxh64 hex digest over the sorted file list (symlinks excluded), feeding each file's path relative to the folder and then its contents in 1 MiB chunks (CHUNK_SIZE constant); unreadable files are skipped; a folder with no files hashes to the empty string.
- find_duplicate_folders(cwd: Path) -> dict[str, list[Path]]: enumerates directories via dh.get_dirs(cwd), skips any path containing a ".git" part, groups by hash, keeps only groups with two or more paths.
No main() function: the main guard holds the reporting logic.

## Behavior & Invariants
- xxhash is imported inside hash_folder.
- With duplicates: print "Duplicate folder groups:", then per group a blank line, "Group (Hash: <h>)", and "  - <path>" per member.
- The JSON report maps each group hash to the folders in the group that have at least one peer they are not nested with (is_nested false in either direction); written with json.dump to /sdcard/dupdirs.json (Android shared storage, UTF-8).
- With no duplicates: print "No duplicate folders found."

## Constraints
Termux shebang; from __future__ import annotations; stdlib (collections.defaultdict, fnmatch, json, os, pathlib) plus dh.get_dirs (returns the directories under a root, recursive) and xxhash.xxh64 (64-bit xxHash with update/hexdigest, chunked updates supported).
"""

from __future__ import annotations
from collections import defaultdict
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path

from dh import get_dirs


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


CHUNK_SIZE = 1024 * 1024


def is_nested(path1: Path, path2: Path) -> bool:
    try:
        path1.resolve().relative_to(path2.resolve())
        return True
    except ValueError:
        pass
    try:
        path2.resolve().relative_to(path1.resolve())
        return True
    except ValueError:
        pass
    return False


def hash_folder(folder_path: Path) -> str:
    from xxhash import xxh64

    hasher = xxh64()
    files = []
    for path in rglob(folder_path, "*"):
        if path.is_symlink():
            continue
        if path.is_file():
            files.append(path)
    if not files:
        return ""
    for file in sorted(files):
        rel = file.relative_to(folder_path)
        hasher.update(str(rel).encode("utf-8"))
        try:
            with file.open("rb") as f:
                while chunk := f.read(CHUNK_SIZE):
                    hasher.update(chunk)
        except OSError:
            continue
    return hasher.hexdigest()


def find_duplicate_folders(cwd: Path):
    folder_hashes = defaultdict(list)
    for path in get_dirs(cwd):
        if ".git" in path.parts:
            continue
        folder_hash = hash_folder(path)
        if folder_hash:
            folder_hashes.setdefault(folder_hash, []).append(path)
    return {h: paths for h, paths in folder_hashes.items() if len(paths) > 1}


if __name__ == "__main__":
    cwd = Path.cwd()
    duplicates = find_duplicate_folders(cwd)
    if duplicates:
        print("Duplicate folder groups:")
        for h, paths in duplicates.items():
            print(f"\nGroup (Hash: {h}):")
            for path in paths:
                print(f"  - {path}")
        cleaned = defaultdict(list)
        for h, paths in duplicates.items():
            for i in range(len(paths)):
                for j in range(i + 1, len(paths)):
                    p1 = Path(paths[i])
                    p2 = Path(paths[j])
                    if not is_nested(p1, p2):
                        cleaned[h].append(str(p1))
        with Path("/sdcard/dupdirs.json").open("w", encoding="utf-8") as fo:
            json.dump(cleaned, fo)
    else:
        print("No duplicate folders found.")
