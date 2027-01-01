#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement an image-to-Unicode-Braille converter that prints the braille text and renders the identical dot pattern as black dots on a white PNG.

## Interface
Constants:
- BRAILLE_BITS: per dot-row (four rows) pair of the two dot-column bit positions: row 0 uses bits 0 and 3, row 1 bits 1 and 4, row 2 bits 2 and 5, row 3 bits 6 and 7.
- CELL_WIDTH = 12 and CELL_HEIGHT = 20: rendered cell size in PNG units.
- DOT_X = (4, 8) and DOT_Y = (4, 8, 12, 16): dot centers inside a cell.

Type helpers: positive_int(value) -> int rejects values below 1 with argparse.ArgumentTypeError("must be a positive integer"); threshold_int(value) -> int is restricted to 0..255 with the message "must be between 0 and 255".

- convert(image_path: Path, columns: int, scale: float, invert, threshold) -> tuple[str, Any]: returns the braille text and the PIL canvas.
- main() -> None.

CLI (description taken from the module docstring): positional image (type Path); -o/--output (type Path; default <stem>_braille.png); -t/--text (type Path; also save the braille text as a UTF-8 file); -w/--width (positive_int, default 64; width in braille characters); -s/--scale (positive_int, default 2; PNG pixel scale); -i/--invert (store_true: make light image areas produce dots); -T/--threshold (threshold_int: disable dithering and use this brightness cutoff).

## Behavior & Invariants
- Image pipeline (PIL, imported lazily inside convert): open, exif_transpose, convert to RGBA composited over a white background, then grayscale.
- Geometry: rows = max(1, round(height / width * columns * CELL_WIDTH / CELL_HEIGHT)); the bitmap is resized to (columns times 2, rows times 4) with LANCZOS so each braille cell maps a 2x4 dot grid.
- invert applies ImageOps.invert; when threshold is None the bitmap is dithered to mode "1" with Floyd-Steinberg; otherwise a point lookup maps values at or above the threshold to white.
- A dot is a black (0) pixel; per cell the bits are packed with BRAILLE_BITS into chr(0x2800 + bits); the text is the row characters joined with newlines plus one trailing newline.
- The PNG canvas is white, sized (columns times CELL_WIDTH times scale, rows times CELL_HEIGHT times scale); every dot is drawn as a black filled ellipse of radius scale centered at the scaled DOT_X/DOT_Y offsets, so PNG and text render the same dots.
- Validation via parser.error: the output suffix must be .png (case-insensitive); the output must not equal the input image; the --text path must differ from both the input and the PNG output.
- Output handling: the PNG is saved with explicit format "PNG"; the text file is written with dh.atomic_write when -t is given; the braille text is also written to stdout, with UnicodeEncodeError caught to print "Could not print Braille in this terminal; use --text to save it as UTF-8." on stderr; "Saved PNG: <path>" (and "Saved text: <path>") go to stderr. OSError and ValueError around conversion or saving exit via parser.exit(1, "Error: <exc>" plus a newline).

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: argparse, pathlib, sys, typing. Third-party: Pillow (Image, ImageDraw, ImageOps). External: dh.atomic_write.
"""

from __future__ import annotations
import argparse
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Any

from dh import atomic_write


# Braille bit positions, indexed by [row][column] within each 2x4 cell.
BRAILLE_BITS: tuple[tuple[int, int], tuple[int, int], tuple[int, int], tuple[int, int]] = (
    (0, 3),
    (1, 4),
    (2, 5),
    (6, 7),
)

# The rendered cell is 12 x 20 units, with four evenly spaced dot rows.
CELL_WIDTH, CELL_HEIGHT = 12, 20
DOT_X: tuple[int, int] = (4, 8)
DOT_Y: tuple[int, int, int, int] = (4, 8, 12, 16)


def positive_int(value: str) -> int:

    number = int(value)
    if number < 1:
        msg = "must be a positive integer"
        raise argparse.ArgumentTypeError(msg)
    return number


def threshold_int(value: str) -> int:

    number = int(value)
    if not 0 <= number <= 255:
        msg = "must be between 0 and 255"
        raise argparse.ArgumentTypeError(msg)
    return number


def convert(image_path: Path, columns: int, scale: float, invert: Any, threshold: float) -> tuple[str, Any]:

    from PIL import Image, ImageDraw, ImageOps

    with Image.open(image_path) as source:
        # Correct phone-camera orientation, and put transparent pixels on white.
        source = ImageOps.exif_transpose(source).convert("RGBA")
        background = Image.new("RGBA", source.size, "white")
        background.alpha_composite(source)
        gray = background.convert("L")

    # Correct for the proportions of a rendered Braille cell rather than
    # assuming each character is square. Each character represents 2 x 4 dots.
    rows = max(1, round(gray.height / gray.width * columns * CELL_WIDTH / CELL_HEIGHT))
    gray = gray.resize((columns * 2, rows * 4), Image.Resampling.LANCZOS)
    if invert:
        gray = ImageOps.invert(gray)
    if threshold is None:
        # Dithering preserves detail and approximates intermediate shades.
        dots = gray.convert("1", dither=Image.Dither.FLOYDSTEINBERG)
    else:
        dots = gray.point(lambda value: 255 if value >= threshold else 0, mode="1")

    canvas = Image.new("RGB", (int(columns * CELL_WIDTH * scale), int(rows * CELL_HEIGHT * scale)), "white")
    draw = ImageDraw.Draw(canvas)
    pixels = dots.load()
    lines = []
    for cell_y in range(rows):
        characters = []
        for cell_x in range(columns):
            bits = 0
            for dy in range(4):
                for dx in range(2):
                    if pixels[cell_x * 2 + dx, cell_y * 4 + dy] == 0:
                        bits |= 1 << BRAILLE_BITS[dy][dx]
                        cx = (cell_x * CELL_WIDTH + DOT_X[dx]) * scale
                        cy = (cell_y * CELL_HEIGHT + DOT_Y[dy]) * scale
                        radius = scale
                        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill="black")
            characters.append(chr(0x2800 + bits))
        lines.append("".join(characters))
    return "\n".join(lines) + "\n", canvas


def main() -> None:

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="input image")
    parser.add_argument("-o", "--output", type=Path, help="output PNG (default: INPUT_braille.png)")
    parser.add_argument("-t", "--text", type=Path, help="also save Braille text to a UTF-8 file")
    parser.add_argument(
        "-w", "--width", type=positive_int, default=64, help="width in Braille characters (default: 64)"
    )
    parser.add_argument("-s", "--scale", type=positive_int, default=2, help="PNG pixel scale (default: 2)")
    parser.add_argument(
        "-i", "--invert", action="store_true", help="make light image areas produce dots instead of dark areas"
    )
    parser.add_argument(
        "-T", "--threshold", type=threshold_int, help="disable dithering and use this brightness cutoff (0-255)"
    )
    args = parser.parse_args()

    output = args.output or args.image.with_name(args.image.stem + "_braille.png")
    if output.suffix.lower() != ".png":
        parser.error("output filename must end in .png")
    if output.resolve() == args.image.resolve():
        parser.error("output PNG must not overwrite the input image")
    if args.text and args.text.resolve() in (args.image.resolve(), output.resolve()):
        parser.error("text output must be different from the input and PNG output")
    try:
        text, png = convert(args.image, args.width, args.scale, args.invert, args.threshold)
        png.save(output, format="PNG")
        if args.text:
            atomic_write(args.text, text, encoding="utf-8")
        try:
            sys.stdout.write(text)
        except UnicodeEncodeError:
            print("Could not print Braille in this terminal; use --text to save it as UTF-8.", file=sys.stderr)
        print(f"Saved PNG: {output}", file=sys.stderr)
        if args.text:
            print(f"Saved text: {args.text}", file=sys.stderr)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
