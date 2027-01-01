#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement sortbyhue.py, a Termux script that sorts hex color lines in a file by hue.

## Goal
Read a file of colors, keep only the lines that are exactly a six-digit hex color, sort them by HSV with hue first, then saturation, then value, and rewrite the file lowercased.

## Interface
- HEX_RE: compiled pattern matching a whole string consisting of a hash sign followed by exactly six hexadecimal digits.
- hex_to_hsv(hex_color: str) -> tuple[float, float, float]: parse the RR, GG and BB pairs after the hash as base-16 integers divided by 255; return colorsys.rgb_to_hsv of the normalized triple.
- sort_key(color: str) -> tuple[float, float, float]: the hex_to_hsv result, giving hue-major ordering.
- main(path: str) -> None: read the file UTF-8; keep the stripped lines that HEX_RE matches in full; sort with sort_key; rewrite the file with each color lowercased followed by a newline (writelines style).
- "__main__": require exactly two argv items, else print "Usage: sort_colors.py colors.txt" and exit 1; then main(sys.argv[1]).
- ; from __future__ import annotations; stdlib colorsys, pathlib, re and sys.

## Behavior
Malformed or non-color lines are silently dropped from the output file. Duplicate colors are kept and sort adjacently.
"""

from __future__ import annotations
import colorsys
from pathlib import Path
import re
import sys


HEX_RE = re.compile(r"^#([0-9a-fA-F]{6})$")


def hex_to_hsv(hex_color: str) -> tuple[float, float, float]:
    r = int(hex_color[1:3], 16) / 255
    g = int(hex_color[3:5], 16) / 255
    b = int(hex_color[5:7], 16) / 255
    return colorsys.rgb_to_hsv(r, g, b)


def sort_key(color: str) -> tuple[float, float, float]:
    h, s, v = hex_to_hsv(color)
    return h, s, v


def main(path: str) -> None:
    with Path(path).open(encoding="utf-8") as f:
        colors = [line.strip() for line in f if HEX_RE.match(line.strip())]
    colors.sort(key=sort_key)
    with Path(path).open("w", encoding="utf-8") as f:
        f.writelines(c.lower() + "\n" for c in colors)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: sort_colors.py colors.txt")
        sys.exit(1)
    main(sys.argv[1])
