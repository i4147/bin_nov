#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that renders an image as a truecolor half-block preview in the terminal.

## Goal
Print an image so each terminal cell shows two stacked pixels using the upper-half-block character with per-cell foreground and background colors.

## Interface
- def print_image(image_path, width=40): renders one image; PIL is imported inside the function (from PIL import Image).
- CLI: with no argument print "Usage: python termimg.py <image_path>"; otherwise render sys.argv[1].

## Behavior & Invariants
- Open the image, convert to RGB, then set width to the terminal width from shutil.get_terminal_size()[0] (the width parameter is overridden) and height to int(width * (img.height / img.width) * 0.55); resize to (width, height).
- Iterate row pairs, stepping 2 from row 0 up to height minus 1: for each column emit one upper-half-block character (U+2580) where the upper pixel sets the cell background (SGR 48;2;r;g;b) and the pixel one row below sets the foreground (SGR 38;2;r;g;b); after each row print the SGR 0 reset.
- A dangling final row of an odd-height image is not rendered; image errors propagate uncaught.

## Constraints
Stdlib: shutil.get_terminal_size, sys. Third-party Pillow: Image.open(path).convert("RGB"), resize, load.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from shutil import get_terminal_size
import sys


def print_image(image_path, width=40):
    from PIL import Image

    img = Image.open(image_path).convert("RGB")
    aspect_ratio = img.height / img.width
    width = get_terminal_size()[0]
    height = int(width * aspect_ratio * 0.55)
    img = img.resize((width, height))
    pixels = img.load()
    for y in range(0, height - 1, 2):
        for x in range(width):
            r1, g1, b1 = pixels[x, y]
            r2, g2, b2 = pixels[x, y + 1]
            print(f"\033[48;2;{r1};{g1};{b1}m\033[38;2;{r2};{g2};{b2}m▀", end="")
        print("\033[0m")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python termimg.py <image_path>")
    else:
        print_image(sys.argv[1])
