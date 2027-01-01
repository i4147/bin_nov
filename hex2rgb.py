#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement hex2rgb.py, a Termux module with three hex-color to RGB converters and a script form that prints the RGB tuple.

## Goal
Convert #RRGGBB and shorthand #RGB strings into RGB components, exposed as importable functions; the script parses one argument and prints the resulting tuple.

## Interface
- hex_to_rgb(value: str) -> tuple[int, int, int]: strip leading hash characters; parse the pairs at offsets 0, 2 and 4 as base-16 integers; return (r, g, b). Requires six hex digits after the hash.
- hex_to_rgb_shorthand(value: str) -> tuple[int, int, int]: same result, but when the stripped value is exactly three characters each digit is doubled first (#abc parses as aa, bb, cc); otherwise parse as six-digit.
- hex_to_rgb_dict(value: str) -> dict: for six-digit input return {"r": r, "g": g, "b": b} with the same pairwise parsing.
- "__main__": hexcolor = sys.argv[1].strip(); print the converted tuple.
- ; from __future__ import annotations; stdlib sys only.

## Known Issues
The entry currently calls gex_to_rgb, an undefined name, so running the script raises NameError. Correct behavior: call hex_to_rgb(hexcolor). A missing argument still raises IndexError, and invalid hex digits raise ValueError uncaught; both are acceptable.
"""

from __future__ import annotations
import sys


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    hex_color = value.lstrip("#")
    r = int(hex_color[0:2], 16)
    g = int(hex_color[2:4], 16)
    b = int(hex_color[4:6], 16)
    return r, g, b


def hex_to_rgb_shorthand(value: str) -> tuple[int, int, int]:
    hex_color = value.lstrip("#")
    if len(hex_color) == 3:
        r = int(hex_color[0] * 2, 16)
        g = int(hex_color[1] * 2, 16)
        b = int(hex_color[2] * 2, 16)
    else:
        r = int(hex_color[0:2], 16)
        g = int(hex_color[2:4], 16)
        b = int(hex_color[4:6], 16)
    return r, g, b


def hex_to_rgb_dict(value: str) -> dict:
    hex_color = value.lstrip("#")
    r, g, b = (int(hex_color[i : i + 2], 16) for i in (0, 2, 4))
    return {"r": r, "g": g, "b": b}


if __name__ == "__main__":
    hexcolor = sys.argv[1].strip()
    print(hex_to_rgb(hexcolor))
