#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that rewrites a text file keeping only lines of a minimum length.

## Goal
In-place filter: drop every line shorter than N characters (default 10) from the named file, keeping the survivors in order.

## Interface
- No functions or classes; the logic runs under the if __name__ == "__main__" guard.
- CLI: argv[1] is the file name and is required — with fewer arguments print "Usage: python script.py <filename>" and exit 1. argv[2] optionally sets the minimum length, parsed as int(str(arg).strip()), default 10.

## Behavior & Invariants
- Read all lines with readlines() as UTF-8; a line qualifies when the length of its stripped text is at least the minimum (comparison is inclusive).
- Rewrite the file in place with the kept lines, preserving each line's original content and line ending.
- FileNotFoundError prints "Error: File '<fname>' not found." and the script still exits 0; any other failure prints "An error occurred: <message>" and also exits 0.
- Exit status 1 is only the usage error; successful filtering is silent.

## Constraints
Stdlib only: pathlib, sys.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path
import sys


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python script.py <filename>")
        sys.exit(1)
    fname = sys.argv[1]
    llen = int(str(sys.argv[2]).strip()) if len(sys.argv) == 3 else 10
    lines = []
    try:
        with Path(fname).open(encoding="utf-8") as f:
            lines = f.readlines()
        filtered = [line for line in lines if len(line.strip()) >= llen]
        with Path(fname).open("w", encoding="utf-8") as f:
            f.writelines(filtered)
    except FileNotFoundError:
        print(f"Error: File '{fname}' not found.")
    except Exception as e:
        print("An error occurred:", e)
