#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement timg.py, a Termux terminal image viewer that renders pictures in the terminal with ANSI half-block characters.

## Goal
Display one or more images or directories of images directly in the terminal: each pixel pair (two vertical pixels) becomes one character cell colored with 24-bit foreground/background escape codes, with LANCZOS scaling to the terminal size.

## Interface
Constant: IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff", ".svg"}.
- load_image(file_path: Path) -> Image.Image: SVG files are rendered with cairosvg.svg2png (imported inside the function) and opened as RGBA; a missing cairosvg raises RuntimeError telling the user to pip install cairosvg, other SVG failures raise ValueError; raster files open with PIL and convert to RGBA.
- find_images(target_dir: Path, recursive: bool = True) -> Iterator[Path]: direct children when not recursive, a full walk otherwise, matching IMAGE_EXTENSIONS case-insensitively.
- render_to_terminal(img: Image.Image, max_w: int, max_h: int) -> None
- main() -> None; entry under the main guard via raise SystemExit(main()).

## Behavior & Invariants
- argparse: positional inputs (nargs="*", type Path; files or directories, defaulting to the current directory recursively); -W/--width (int, default None, max terminal columns); -H/--height (int, default None, max terminal rows).
- Defaults come from shutil.get_terminal_size((80, 24)); width falls back to the column count, height to rows minus 2.
- Rendering: the pixel budget is height times 2 rows; scale to fit, minimum size 1 wide and 2 pixels tall, forcing an even pixel height; zero-size images render nothing; alpha below 255 pre-multiplies the RGB channels; each cell prints foreground color for the upper pixel, background color for the lower pixel, and the upper-half block glyph, then a reset; rows join with newlines.
- No targets prints "No supported image files found." to stderr and exits 0.
- Each target prints "=== <path> ===", renders, and prints a blank line after; load or render failures print "[Error loading <name>: <error>]" to stderr and continue to the next image.

## Constraints
Termux shebang; no __future__ import; third-party exactly Pillow (PIL.Image) and cairosvg (lazy import); stdlib argparse, io, pathlib, shutil, sys, typing.
"""

import argparse
import io
from pathlib import Path
import shutil
import sys
from typing import Iterator

from PIL import Image


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff", ".svg"}


def load_image(file_path: Path) -> Image.Image:
    import cairosvg

    if file_path.suffix.lower() == ".svg":
        try:
            png_bytes = cairosvg.svg2png(url=str(file_path))
            return Image.open(io.BytesIO(png_bytes)).convert("RGBA")
        except ImportError:
            raise RuntimeError("cairosvg is required to render SVG files. Run: pip install cairosvg")
        except Exception as err:
            raise ValueError(f"Failed to render SVG file: {err}")

    img = Image.open(file_path)
    return img.convert("RGBA")


def find_images(target_dir: Path, recursive: bool = True) -> Iterator[Path]:
    if not recursive:
        for p in target_dir.iterdir():
            if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS:
                yield p
        return

    for root, _, files in target_dir.walk():
        for file in files:
            p = root / file
            if p.suffix.lower() in IMAGE_EXTENSIONS:
                yield p


def render_to_terminal(img: Image.Image, max_w: int, max_h: int) -> None:
    img_w, img_h = img.size
    if img_w == 0 or img_h == 0:
        return

    max_h_pixels = max_h * 2

    scale = min(max_w / img_w, max_h_pixels / img_h)
    new_w = max(1, int(img_w * scale))
    new_h_pixels = max(2, int(img_h * scale))

    if new_h_pixels % 2 != 0:
        new_h_pixels -= 1

    resized = img.resize((new_w, new_h_pixels), Image.Resampling.LANCZOS)
    pixels = resized.load()

    output = []

    for y in range(0, new_h_pixels, 2):
        row_str = []
        for x in range(new_w):
            r1, g1, b1, a1 = pixels[x, y]
            r2, g2, b2, a2 = pixels[x, y + 1]

            if a1 < 255:
                r1, g1, b1 = (int(r1 * (a1 / 255)), int(g1 * (a1 / 255)), int(b1 * (a1 / 255)))
            if a2 < 255:
                r2, g2, b2 = (int(r2 * (a2 / 255)), int(g2 * (a2 / 255)), int(b2 * (a2 / 255)))

            char = f"\x1b[38;2;{r1};{g1};{b1}m\x1b[48;2;{r2};{g2};{b2}m▀\x1b[0m"
            row_str.append(char)

        output.append("".join(row_str))

    print("\n".join(output))


def main() -> None:
    parser = argparse.ArgumentParser(description="Terminal Image Viewer (timg clone)")
    parser.add_argument(
        "inputs", nargs="*", type=Path, help="Files or directories to display (defaults to current dir recursively)"
    )
    parser.add_argument("-W", "--width", type=int, default=None, help="Max terminal columns")
    parser.add_argument("-H", "--height", type=int, default=None, help="Max terminal rows")

    args = parser.parse_args()

    term_columns, term_rows = shutil.get_terminal_size((80, 24))
    max_w = args.width or term_columns
    max_h = args.height or (term_rows - 2)

    targets: list[Path] = []
    if not args.inputs:
        targets = sorted(list(find_images(Path.cwd(), recursive=True)))
    else:
        for path in args.inputs:
            if path.is_dir():
                targets.extend(sorted(list(find_images(path, recursive=True))))
            elif path.is_file():
                targets.append(path)

    if not targets:
        print("No supported image files found.", file=sys.stderr)
        sys.exit(0)

    for file_path in targets:
        print(f"=== {file_path} ===")
        try:
            img = load_image(file_path)
            render_to_terminal(img, max_w, max_h)
        except Exception as e:
            print(f"[Error loading {file_path.name}: {e}]", file=sys.stderr)
        print()


if __name__ == "__main__":
    raise SystemExit(main())
