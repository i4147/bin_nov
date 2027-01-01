#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a true-color terminal image viewer that renders PNG, JPEG, GIF, BMP, TIFF and SVG files as ANSI 24-bit color block art sized to the terminal.

## Goal
catimg loads an image (SVG via cairosvg rasterization), rescales it to the terminal or to explicit width/height caps preserving aspect ratio, and prints it either one text row per pixel row using full blocks, or two pixel rows per text row using the upper-half-block character with foreground and background colors. Meant for Termux terminals with truecolor support.

## Interface
- SVG_SUPPORT = True.
- resize_image(img: ImageFile, terminal_width: int, terminal_height: int, max_width=None, max_height=None): target is the terminal size, or min(max, terminal) per axis when both maxima are given; fit by width first, then clamp by height recomputing the width; dimensions never below 1; LANCZOS resampling.
- load_svg(svg_path, width=None, height=None) -> ImageFile: rasterize with cairosvg.svg2png(url=svg_path, output_width=width, output_height=height) and open the PNG bytes with PIL via io.BytesIO; missing dimensions default to the terminal size with height doubled; failures print to stderr and exit with status 1.
- load_image(image_path, width=None, height=None) -> ImageFile: SVG paths delegate to load_svg; otherwise PIL Image.open; failures exit 1.
- rgb_to_ansi(r, g, b) -> str: the 24-bit foreground escape: ESC (byte 0x1B) followed by [38;2;R;G;Bm.
- image_to_ansi(img) -> str: RGB-converted; every pixel renders as the full block U+2588 twice, colored by its foreground escape; rows joined by newline, terminated by the reset escape ESC[0m.
- image_to_ansi_blocks(img) -> str: odd height is padded with one black row at the bottom; each cell prints the upper-half block U+2580 with the top pixel as foreground and the bottom pixel as background (black when absent); rows joined by newline, reset escape at the end.
- get_terminal_size() -> tuple[int, int]: os.get_terminal_size, fallback (80, 24) on any failure.
- catimg(image_path, width=None, height=None, use_half_blocks=True, dpi=96, bg_color=None) -> None: a missing file exits 1; the terminal height is doubled in half-block mode; explicit width/height are clamped to the terminal, otherwise the full terminal is used; SVG is rasterized at the render size, rasters go through resize_image; KeyboardInterrupt exits 0; any other error prints to stderr and exits 1.
- main() -> None: argparse, description "Display images in terminal with true color support (including SVG)", epilog listing supported formats; positional image; -w/--width int; -H/--height int; --no-half-blocks store_true; --dpi int default 96; --bg-color string (example values black or #000000). An SVG request without SVG_SUPPORT prints pip and system-package install hints to stderr and exits 1; otherwise calls catimg with use_half_blocks = not --no-half-blocks.

## Known Issues
The dpi and bg-color options are accepted but currently have no effect on rendering; keep them working as no-ops until raster support honors them.

## Constraints
Shebang line: #!/data/data/com.termux/files/usr/bin/env python. Must include from __future__ import annotations. Stdlib: argparse, io, os, sys. Third-party: PIL (type PIL.ImageFile.ImageFile; PIL.Image used lazily for open, new and Resampling.LANCZOS) and cairosvg (svg2png, imported lazily inside load_svg).
"""

from __future__ import annotations
import argparse
import io
import os
import sys

from PIL.ImageFile import ImageFile


SVG_SUPPORT = True


def resize_image(img: ImageFile, terminal_width: int, terminal_height: int, max_width=None, max_height=None):
    from PIL import Image

    orig_width, orig_height = img.size
    if max_width and max_height:
        target_width = min(max_width, terminal_width)
        target_height = min(max_height, terminal_height)
    else:
        target_width = terminal_width
        target_height = terminal_height
    aspect = orig_height / orig_width
    new_width = target_width
    new_height = int(target_width * aspect)
    if new_height > target_height:
        new_height = target_height
        new_width = int(target_height / aspect)
    new_width = max(1, new_width)
    new_height = max(1, new_height)
    return img.resize((new_width, new_height), Image.Resampling.LANCZOS)


def load_svg(svg_path, width=None, height=None) -> ImageFile:
    from cairosvg import svg2png
    from PIL import Image

    if not SVG_SUPPORT:
        print("Error: SVG support requires 'cairosvg' library. Install with: pip install cairosvg", file=sys.stderr)
        sys.exit(1)
    try:
        if not width or not height:
            term_width, term_height = get_terminal_size()
            term_height *= 2
            width = width or term_width
            height = height or term_height
        png_data = svg2png(url=svg_path, output_width=width, output_height=height)
        img = Image.open(io.BytesIO(png_data))
        return img
    except Exception as e:
        print(f"Error loading SVG: {e}", file=sys.stderr)
        sys.exit(1)


def load_image(image_path, width=None, height=None) -> ImageFile:
    from PIL import Image

    if image_path.lower().endswith(".svg"):
        return load_svg(image_path, width, height)
    try:
        return Image.open(image_path)
    except Exception as e:
        print(f"Error loading image: {e}", file=sys.stderr)
        sys.exit(1)


def rgb_to_ansi(r, g, b) -> str:
    return f"\x1b[38;2;{r};{g};{b}m"


def image_to_ansi(img) -> str:
    img = img.convert("RGB")
    width, height = img.size
    output_lines = []
    for y in range(height):
        line = []
        for x in range(width):
            r, g, b = img.getpixel((x, y))
            line.append(f"{rgb_to_ansi(r, g, b)}██")
        output_lines.append("".join(line))
    output = "\n".join(output_lines) + "\x1b[0m"
    return output


def image_to_ansi_blocks(img) -> str:
    from PIL import Image

    img = img.convert("RGB")
    width, height = img.size
    if height % 2 != 0:
        new_img = Image.new("RGB", (width, height + 1), (0, 0, 0))
        new_img.paste(img, (0, 0))
        img = new_img
        height += 1
    output_lines = []
    for y in range(0, height, 2):
        line = []
        for x in range(width):
            r1, g1, b1 = img.getpixel((x, y))
            r2, g2, b2 = img.getpixel((x, y + 1)) if y + 1 < height else (0, 0, 0)
            line.append(f"\x1b[38;2;{r1};{g1};{b1}m\x1b[48;2;{r2};{g2};{b2}m▀")
        output_lines.append("".join(line))
    output = "\n".join(output_lines) + "\x1b[0m"
    return output


def get_terminal_size() -> tuple[int, int]:
    try:
        columns, rows = os.get_terminal_size()
        return columns, rows
    except:
        return 80, 24


def catimg(image_path, width=None, height=None, use_half_blocks=True, dpi=96, bg_color=None) -> None:
    if not os.path.exists(image_path):
        print(f"Error: File '{image_path}' not found", file=sys.stderr)
        sys.exit(1)
    try:
        term_width, term_height = get_terminal_size()
        if use_half_blocks:
            term_height *= 2
        render_width = None
        render_height = None
        if width or height:
            if width:
                render_width = min(width, term_width)
            if height:
                render_height = min(height, term_height)
        else:
            render_width = term_width
            render_height = term_height
        if image_path.lower().endswith(".svg"):
            img = load_svg(image_path, render_width, render_height)
        else:
            img = load_image(image_path)
            img = resize_image(img, term_width, term_height, width, height)
        if use_half_blocks:
            output = image_to_ansi_blocks(img)
        else:
            output = image_to_ansi(img)
        print(output)
    except KeyboardInterrupt:
        sys.exit(0)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Display images in terminal with true color support (including SVG)",
        epilog="Supports: PNG, JPEG, GIF, BMP, TIFF, SVG (requires cairosvg)",
    )
    parser.add_argument("image", help="Path to image file (supports SVG)")
    parser.add_argument("-w", "--width", type=int, help="Maximum width in characters")
    parser.add_argument("-H", "--height", type=int, help="Maximum height in characters")
    parser.add_argument(
        "--no-half-blocks", action="store_true", help="Disable half-block characters (lower vertical resolution)"
    )
    parser.add_argument("--dpi", type=int, default=96, help="DPI for SVG rendering (default: 96)")
    parser.add_argument("--bg-color", help='Background color for transparent areas (e.g., "black" or "#000000")')
    args = parser.parse_args()
    if args.image.lower().endswith(".svg") and not SVG_SUPPORT:
        print("Warning: SVG support requires 'cairosvg'. Install with:", file=sys.stderr)
        print("  pip install cairosvg", file=sys.stderr)
        print("\nFor system dependencies (Linux):", file=sys.stderr)
        print("  Ubuntu/Debian: sudo apt-get install libcairo2-dev", file=sys.stderr)
        print("  Fedora: sudo dnf install cairo-devel", file=sys.stderr)
        print("Arch: sudo pacman -S cairo", file=sys.stderr)
        sys.exit(1)
    catimg(args.image, args.width, args.height, use_half_blocks=not args.no_half_blocks)


if __name__ == "__main__":
    raise SystemExit(main())
