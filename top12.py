#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that reports the ten largest files under a directory tree.

## Goal
Walk a tree and print its ten biggest regular files, largest first, using memory-bounded selection so huge trees are handled cheaply.

## Interface
- def get_top_10_largest_files_optimized(directory: str = "."): returns a list of (size, Path) pairs sorted by descending size.
- CLI: no arguments; call with the default "." and print each entry as "<size> bytes - <path>".

## Behavior & Invariants
- Walk with os.walk; for every regular file (path.is_file()) take st_size.
- Keep a min-heap of at most 10 (size, path) tuples: heapq.heappush while under 10 entries, then heapq.heapreplace whenever a file is larger than the current minimum.
- An OSError while statting a file (permissions, races) skips that file silently.
- The result is sorted with reverse=True; fewer than ten files yields a shorter list and an empty tree yields [].
- Equal sizes fall back to comparing the Path objects for ordering.

## Constraints
Stdlib only: heapq, os, pathlib.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
import heapq
import os
from pathlib import Path


def get_top_10_largest_files_optimized(directory: str = "."):
    top_10 = []
    for root, _dirs, files in os.walk(directory):
        for file in files:
            path = Path(root) / file
            if path.is_file():
                try:
                    size = path.stat().st_size
                    if len(top_10) < 10:
                        heapq.heappush(top_10, (size, path))
                    elif size > top_10[0][0]:
                        heapq.heapreplace(top_10, (size, path))
                except OSError:
                    pass
    return sorted(top_10, reverse=True)


if __name__ == "__main__":
    top_10 = get_top_10_largest_files_optimized()
    for size, path in top_10:
        print(f"{size} bytes - {path}")
