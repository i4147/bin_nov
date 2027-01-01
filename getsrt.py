#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Extract the first subtitle track of a media file to an SRT file.

## Goal
Termux ffmpeg wrapper: for a given media file, dump its first subtitle stream into a same-named .srt file next to it.

## Interface
- extract_subtitles(path) -> None — path is a Path; returns silently when the path does not exist; otherwise performs the extraction.
Entry (main guard): fn = Path(sys.argv[1].strip()) — whitespace around the argument is stripped — then extract_subtitles(fn).

## Behavior & Invariants
- Output path = input path with its suffix replaced by .srt (with_suffix).
- Command: ffmpeg -i <input> -map 0:s:0 -y <output>; the map selects the first subtitle stream and -y overwrites an existing output without prompting.
- Run via subprocess.run(cmd, check=True) inside a bare except that catches every failure (nonzero ffmpeg exit, missing ffmpeg binary, and even interrupts), prints exactly "Error", and returns normally, leaving the exit code 0.
- The input media file is never modified; no success message is printed.

## Constraints

- Stdlib only: pathlib, subprocess, sys. No argparse, no third-party dependencies.
"""

from __future__ import annotations
from pathlib import Path
import subprocess
import sys


def extract_subtitles(path) -> None:
    if not path.exists():
        return
    output_path = path.with_suffix(".srt")
    cmd = ["ffmpeg", "-i", str(path), "-map", "0:s:0", "-y", str(output_path)]
    try:
        subprocess.run(cmd, check=True)
    except:
        print("Error")


if __name__ == "__main__":
    fn = Path(sys.argv[1].strip())
    extract_subtitles(fn)
