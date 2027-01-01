#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: List zero-byte files under the current directory.

## Goal
Recursively walk the working directory and print the relative path of every empty (0-byte) regular file, skipping package-marker names. Output: one path per line.

## Interface
- main() -> None — performs the scan and prints results; returns None.
Entry: raise SystemExit(main()) under a main guard; exit code 0.

## Behavior & Invariants
- Walk with os.walk starting at Path.cwd().
- Skip any file whose name starts with __init__.py or ends with py.typed (case-sensitive prefix/suffix tests), and skip symlinks (is_symlink check) before the size test.
- A file counts as empty when path.is_file() is True and path.stat().st_size is 0.
- Print each path relative to the starting cwd (relative_to), one per line; no output when nothing matches.
- No explicit error handling; rely on os.walk's default silent skipping of unreadable directories.

## Constraints

- Stdlib only: os, pathlib. No argparse, no third-party dependencies.
"""

from __future__ import annotations
import os
from pathlib import Path


def main() -> None:
    cwd = Path.cwd()
    for r, _, files in os.walk(cwd):
        for f in files:
            if f.startswith("__init__.py") or f.endswith("py.typed"):
                continue
            path = Path(r) / f
            if path.is_symlink():
                continue
            if path.is_file() and not path.stat().st_size:
                print(path.relative_to(cwd))


if __name__ == "__main__":
    raise SystemExit(main())
