#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Print the cleaned-up stems of all files in the current directory on one line.

## Goal
List file name stems (name without extension), cutting everything from the first hyphen onward — e.g. report-final2.pdf prints as report — all on a single line separated by wide gaps.

## Interface
No functions; all logic runs under a main guard. No arguments; acts on Path.cwd().

## Behavior & Invariants
- Iterate cwd.glob("*"); skip non-files with an is_file check (directories are excluded); order follows glob's directory order.
- For each file take its stem; if the stem contains a hyphen, keep only the part before the first hyphen; otherwise keep the whole stem.
- Collect the results in order, then print each stem followed by exactly three spaces (print with end set to three spaces), so the whole list lands on one line with no final newline after the last item.
- Original extensions (e.g. .pdf) are not printed.

## Constraints

- Stdlib only: pathlib. No argparse, no sys import, no third-party dependencies.
"""

from __future__ import annotations
from pathlib import Path


if __name__ == "__main__":
    nl = []
    cwd = Path.cwd()
    for f in cwd.glob("*"):
        stm = f.stem
        if not f.is_file():
            continue
        if "-" in stm:
            indx = stm.index("-")
            nl.append(stm[:indx])
        else:
            nl.append(stm)
    for k in nl:
        print(k, end="   ")
