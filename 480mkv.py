#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Filter a download-links file down to matching video links.

## Goal
Read a text file of links (one per line) and keep only lines for mkv/mp4 videos in the preferred resolution, rewriting the file in place. Typical use: pruning a saved list of video download links.

## Interface
No functions; all logic runs under a main guard. Input: the first command-line argument names the file; the file is both input and output.

## Behavior & Invariants
- Read the file as UTF-8 and split into lines.
- Choose the resolution token: "480" if the substring 480 occurs anywhere in the whole content, otherwise "720".
- Keep only lines that are non-blank after stripping, contain "mkv" or "mp4", and contain the chosen token.
- If any lines were kept, rewrite the file as their newline-joined text (UTF-8); if none were kept, leave the file unchanged.
- Always print "N links found." with the kept-line count (0 when the file was left untouched).
- A missing argument raises an unhandled IndexError.

## Constraints

- Stdlib only: pathlib, sys. No argparse, no third-party dependencies.
"""

from __future__ import annotations
from pathlib import Path
import sys


if __name__ == "__main__":
    fn = Path(sys.argv[1])
    content = fn.read_text(encoding="utf-8")
    lines = content.splitlines()
    lowest = "480" if "480" in content else "720"
    nl = [line for line in lines if line.strip() and ("mkv" in line or "mp4" in line) and (lowest in line)]
    if nl:
        fn.write_text("\n".join(nl), encoding="utf-8")
    print(f"{len(nl)} links found.")
