#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Empty (truncate or create) the file named on the command line.

## Goal
One-shot utility: make the given file zero bytes — clear an existing file's content or create an empty one.

## Interface
No functions; a single statement under a main guard. Input: sys.argv[1], stripped of surrounding whitespace before use.

## Behavior & Invariants
- Execute the equivalent of Path(sys.argv[1].strip()).write_text("", encoding="utf-8"): the target path (surrounding spaces and other whitespace stripped) is opened for writing and truncated to empty.
- Creates the file if it does not exist; overwrites whatever content existed with nothing.
- No output on success; exit code 0.
- A missing argument raises an unhandled IndexError; a missing parent directory raises FileNotFoundError.

## Constraints

- Stdlib only: pathlib, sys. No argparse, no third-party dependencies.
"""

from __future__ import annotations
from pathlib import Path
import sys


if __name__ == "__main__":
    Path(sys.argv[1].strip()).write_text("", encoding="utf-8")
