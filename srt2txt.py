#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement srt2txt.py, a Termux script that strips an SRT subtitle file down to plain spoken text.

## Goal
Given an .srt file, remove cue numbers, timing lines and inline markup, and write the remaining dialogue lines to a .txt file.

## Interface
- TIMESTAMP_RE: compiled pattern matching a line of the form two digits, colon, two digits, colon, two digits, comma, three digits, optional whitespace, the arrow "-->", optional whitespace, then the same time form again.
- TAG_RE: compiled pattern matching either an angle-bracket tag or a curly-brace tag containing word characters.
- srt_to_text(srt_path: Path) -> str: read UTF-8 with errors="ignore"; per line: strip it; drop blank lines, all-digit lines, and lines matching TIMESTAMP_RE; remove TAG_RE matches from the rest; return the kept lines joined with newlines.
- main() -> None: require argv[1] else print "Usage: srt2txt.py file.srt [out.txt]" and exit 1; destination is argv[2] when given, otherwise the source path with its suffix replaced by ".txt"; write the text UTF-8; print "✔ Converted: {src} → {dst}".
- Entry: raise SystemExit(main()).

## Behavior
Only whole-line filtering happens; dialogue lines keep their internal spacing after tag removal. A missing input file raises an uncaught FileNotFoundError.

## Constraints
; from __future__ import annotations; stdlib pathlib, re and sys only; no third-party modules.
"""

from __future__ import annotations
from pathlib import Path
import re
import sys


TIMESTAMP_RE = re.compile(r"\d{2}:\d{2}:\d{2},\d{3}\s*-->\s*\d{2}:\d{2}:\d{2},\d{3}")
TAG_RE = re.compile(r"<[^>]+>|{\w+}")


def srt_to_text(srt_path: Path) -> str:
    lines = srt_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    out = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if line.isdigit():
            continue
        if TIMESTAMP_RE.match(line):
            continue
        line = TAG_RE.sub("", line)
        out.append(line)
    return "\n".join(out)


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: srt2txt.py file.srt [out.txt]")
        sys.exit(1)
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2]) if len(sys.argv) > 2 else src.with_suffix(".txt")
    text = srt_to_text(src)
    dst.write_text(text, encoding="utf-8")
    print(f"✔ Converted: {src} → {dst}")


if __name__ == "__main__":
    raise SystemExit(main())
