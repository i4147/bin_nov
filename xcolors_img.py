#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement xcolors_img.py, a Termux CLI tool that counts the colors of an image and prints them as RGB and hex.

## Goal
Load an image, convert it to RGB, tally pixel color frequencies, and print either the top 5 colors (default) or every unique color. Optionally save all unique hex colors to a text file. Missing image files print an error and return without a nonzero exit.

## Interface
- rgb_to_hex(rgb: Sequence) -> str: returns a hash-prefixed lowercase hex string of the first three components, two digits each.
- get_colors(image_path: str) -> tuple: (list of ((r, g, b), count) pairs ordered most common first, total pixel count). Pillow is imported inside; Image.open as a context manager, convert("RGB"), getdata() flattened into a Counter.most_common() list.
- main() -> None. argparse: description "Extract RGB and Hex color values from an image."; positional "image" (help "Path to the input image"); mutually exclusive group: -b/--brief store_true with default True (help "Print only the top 5 most frequent colors (default)") and -f/--full store_true (help "Print a full report of all unique colors"); -s/--save with nargs "?" and const "colors.txt" (help "Save all colors to a text file in hex format (default: colors.txt)"), default None. Entry: raise SystemExit(main()) under the main guard.

## Behavior and Invariants
If the image path is not an existing regular file, print "Error: File '{image}' not found." and return (exit code stays 0). Full mode: header "Full Color Report ({unique} unique colors across {total} pixels)", a 55-dash rule, then one line per color: RGB tuple left-padded to width 16, hex, count left-padded to width 8, and a two-decimal percentage of total pixels. Brief mode (default when no flag, or with -b): header "Top 5 Most Frequent Colors:", a 45-dash rule, and the same line format for the first five colors without the count field. Save mode: when -s is present (value or bare const), write one hex color per line for every unique color in frequency order to the given file and print a blank line followed by "Saved {n} unique hex colors to '{path}'.". A zero-pixel image would divide by zero in percentage math; normal images always have pixels.

## Constraints
; from __future__ import annotations. Stdlib: argparse, collections (Counter), collections.abc, os, typing. Third-party PIL, imported lazily inside get_colors.
"""

from __future__ import annotations
import argparse
from collections import Counter
from collections.abc import Iterable
import os
from typing import TYPE_CHECKING, Any, Sequence, cast


def rgb_to_hex(rgb: Sequence[Any]) -> str:
    return "#{:02x}{:02x}{:02x}".format(rgb[0], rgb[1], rgb[2])


def get_colors(image_path: str) -> tuple[list[tuple[tuple[int, int, int], int]], int]:

    from PIL import Image

    with Image.open(image_path) as img:
        # Convert to RGB to ensure uniform 3-tuple values
        rgb_img = img.convert("RGB")
        pixels = list(cast("Iterable[tuple[int, int, int]]", rgb_img.getdata()))

    color_counts = Counter(pixels).most_common()
    return color_counts, len(pixels)


def main() -> None:

    parser = argparse.ArgumentParser(description="Extract RGB and Hex color values from an image.")
    parser.add_argument("image", help="Path to the input image")

    # Mutually exclusive group; brief is the default behavior when neither is passed
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "-b", "--brief", action="store_true", default=True, help="Print only the top 5 most frequent colors (default)"
    )
    group.add_argument("-f", "--full", action="store_true", help="Print a full report of all unique colors")

    parser.add_argument(
        "-s",
        "--save",
        nargs="?",
        const="colors.txt",
        help=("Save all colors to a text file in hex format (default: colors.txt)"),
    )

    args = parser.parse_args()

    if not os.path.isfile(args.image):
        print(f"Error: File '{args.image}' not found.")
        return

    color_counts, total_pixels = get_colors(args.image)

    if args.full:
        print(f"Full Color Report ({len(color_counts)} unique colors across {total_pixels} pixels):")
        print("-" * 55)
        for rgb, count in color_counts:
            percentage = (count / total_pixels) * 100
            print(f"RGB: {rgb!s:<16} | Hex: {rgb_to_hex(rgb)} | Count: {count:<8} ({percentage:.2f}%)")
    else:
        # Runs by default when no flag is provided or when -b/--brief is passed
        print("Top 5 Most Frequent Colors:")
        print("-" * 45)
        for rgb, count in color_counts[:5]:
            percentage = (count / total_pixels) * 100
            print(f"RGB: {rgb!s:<16} | Hex: {rgb_to_hex(rgb)} | ({percentage:.2f}%)")

    if args.save:
        with open(args.save, "w") as file:
            for rgb, _ in color_counts:
                file.write(f"{rgb_to_hex(rgb)}\n")
        print(f"\nSaved {len(color_counts)} unique hex colors to '{args.save}'.")


if __name__ == "__main__":
    raise SystemExit(main())
