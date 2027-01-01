#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Find duplicate files under the current directory by a fast XOR-style hash, optionally deleting extra copies with -r.

## Interface
- Module flag REMOVE: True when "-r" appears in sys.argv (evaluated at import time).
- def find_dups_optimized(root: Path): returns a dict mapping each duplicate hash to its list of file paths.
Third-party xorhash.get_xorhash(path) hashes one file and may return None. dh.mpf(func, paths) maps func over paths in parallel and returns (result, path) tuples; dh.cprint prints colored.

## Behavior
- Walk root recursively with os.walk; skip anything under a .git directory part and every zero-byte file; keep only existing regular files that are not symlinks. No candidates: return an empty dict.
- Hash candidates in parallel via mpf(get_xorhash, ...); ignore None results; group paths by hash; keep only groups with more than one path.
- CLI: no groups: print "No dups" and exit 1. Otherwise, per group cprint "dups with hash: {h}" and print " -  {path}" per member, then print "Found {n} group(s) of dups". With -r, additionally unlink every path except the first in each group, after the listing.

## Constraints
; from __future__ import annotations; stdlib os.walk, pathlib, sys; third-party xorhash (get_xorhash only) plus dh.cprint and dh.mpf as described. Deletion only happens with -r; otherwise nothing is modified.
"""

from __future__ import annotations
from os import walk as os_walk
from pathlib import Path
import sys

from dh import cprint, mpf
from xorhash import get_xorhash


REMOVE = "-r" in sys.argv


def find_dups_optimized(root: Path):

    file_hashes = {}
    paths_to_process = []
    for r, _, files in os_walk(root):
        for file in files:
            path = Path(r) / file
            if ".git" in path.parts or not path.stat().st_size:
                continue
            if not path.is_symlink() and path.is_file() and path.exists():
                paths_to_process.append(path)
    if not paths_to_process:
        return {}
    results = mpf(get_xorhash, paths_to_process)
    for res in results:
        hash_result, path = res
        if hash_result is not None:
            file_hashes.setdefault(hash_result, []).append(path)
    return {h: paths for h, paths in file_hashes.items() if len(paths) > 1}


if __name__ == "__main__":
    cwd = Path.cwd()
    dupes = find_dups_optimized(cwd)
    if not dupes:
        print("No dups")
        sys.exit(1)
    for h, paths in dupes.items():
        cprint(f"dups with hash: {h}")
        for p in paths:
            print(" - ", p)
    if REMOVE:
        for paths in dupes.values():
            for p in paths[1:]:
                Path(p).unlink()
    print(f"Found {len(dupes)} group(s) of dups")
