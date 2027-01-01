#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement imgviewer.py, a Termux script that renders an image in the terminal as a grid of xterm-256 background-colored space characters.

## Goal
Display any image file in a terminal by mapping each pixel to its nearest 256-color palette cell and printing one colored space per pixel at 100 rows tall.

## Interface
- get_ansi_color_code(r, g, b) -> int: for gray pixels (r equals g equals b): r below 8 maps to 16, r above 248 maps to 231, otherwise 232 + round((r - 8) / 247 * 24). For colored pixels: 16 + 36 * round(r / 255 * 5) + 6 * round(g / 255 * 5) + round(b / 255 * 5).
- get_color(r, g, b) -> str: the escape sequence ESC (hex 1B), left bracket, "48;5;", the code, "m", then one space, then ESC, left bracket, "0m" — a single space drawn with that background color.
- show_image(img_path: str) -> None: imports numpy and PIL.Image inside. If Image.open raises FileNotFoundError, sys.exit("Image not found."). Height is fixed at 100 rows; width = int(img.width / img.height * 100) * 2 to compensate for character aspect ratio. Resize with Image.Resampling.LANCZOS, convert to an array, and print row by row: each pixel's color cell with no newline, one newline per row.
- "__main__": show_image(sys.argv[1]); a missing argument raises IndexError.
- ; from __future__ import annotations; stdlib sys; third-party numpy and PIL imported inside the function.
"""

from __future__ import annotations
import sys


def get_ansi_color_code(r, g, b):
    if r == g and g == b:
        if r < 8:
            return 16
        if r > 248:
            return 231
        return round((r - 8) / 247 * 24) + 232
    return 16 + 36 * round(r / 255 * 5) + 6 * round(g / 255 * 5) + round(b / 255 * 5)


def get_color(r, g, b) -> str:
    return f"\x1b[48;5;{int(get_ansi_color_code(r, g, b))}m \x1b[0m"


def show_image(img_path: str) -> None:
    import numpy as np
    from PIL import Image

    try:
        img = Image.open(img_path)
    except FileNotFoundError:
        sys.exit("Image not found.")
    h = 100
    w = int(img.width / img.height * h) * 2
    img = img.resize((w, h), Image.Resampling.LANCZOS)
    img_arr = np.asarray(img)
    for x in range(h):
        for y in range(w):
            pix = img_arr[x][y]
            print(get_color(pix[0], pix[1], pix[2]), end="")
        print()


if __name__ == "__main__":
    show_image(sys.argv[1])
