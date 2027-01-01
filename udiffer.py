#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that prints a unified diff between two text files.

## Goal
Compare two files line by line and emit a unified diff; exit 1 when they differ, 0 when identical.

## Interface
- def _read_lines(filename): returns f.readlines() from the file opened with the default encoding; on UnicodeDecodeError the file is re-read with encoding utf_16.
- def main(): argparse with two required positionals, first and second, each with metavar FILE; no options or flags.
- Exit codes: 0 identical, 1 differences; missing or unreadable files raise their OSError uncaught.

## Behavior & Invariants
- Read both files with the UTF-16 fallback rule above.
- Produce difflib.unified_diff(first_lines, second_lines, fromfile=<first path>, tofile=<second path>) with the default three lines of context.
- When any diff lines are produced, write them all to sys.stdout and exit 1 via sys.exit(1); identical inputs produce no output and exit 0.
- The entry point is raise SystemExit(main()) so the status from sys.exit is preserved.

## Constraints
Stdlib only: argparse, difflib, sys.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
import argparse
import difflib
import sys


def _read_lines(filename):
    try:
        with open(filename) as f:
            return f.readlines()
    except UnicodeDecodeError:
        with open(filename, encoding="utf_16") as f:
            return f.readlines()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("first", metavar="FILE")
    parser.add_argument("second", metavar="FILE")
    config = parser.parse_args()
    first = _read_lines(config.first)
    second = _read_lines(config.second)
    diffs = list(difflib.unified_diff(first, second, fromfile=config.first, tofile=config.second))
    if diffs:
        sys.stdout.writelines(diffs)
        sys.exit(1)


if __name__ == "__main__":
    raise SystemExit(main())
