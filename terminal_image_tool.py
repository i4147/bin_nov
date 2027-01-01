#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI image viewer with a "show" subcommand that renders images in the terminal as truecolor half-blocks, background color cells, or ASCII art, with SVG support via cairosvg and transparency compositing.

## Goal
Display image files (PNG, JPEG, WebP, BMP, GIF, TIFF, SVG, PPM) directly in an Android/Termux terminal: truecolor ANSI rendering using half-block glyphs (two pixel rows per text row), a lower-resolution full-block mode, or a grayscale ASCII ramp. Directories are scanned recursively for images. Exit code 0; undisplayable files are skipped with a stderr note and never abort the run.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path] - os.scandir-based recursive matcher replacing Path.rglob.
- load_pillow() -> Any - returns the PIL Image module, exiting with SystemExit "Missing optional dependency: pip install Pillow" when Pillow is unavailable.
- load_image(path: Path, dpi: int, bg_color: str | None) -> Any - open an image (SVG rasterized via cairosvg), convert to RGBA, optionally composite onto bg_color, return as RGB.
- fit_size(src_w: int, src_h: int, max_w: int, max_h: int | None, cell_aspect: float) -> tuple[int, int] - pixel-grid size fitting the terminal given tall cells.
- render_blocks(image: Any, max_w: int, max_h: int | None) -> str - truecolor half-block rendering (upper pixel row as foreground, lower as background, one glyph per cell).
- render_full_blocks(image: Any, max_w: int, max_h: int | None) -> str - two-spaces-per-pixel background-color rendering.
- render_ascii(image: Any, max_w: int, max_h: int | None, invert: bool) -> str - grayscale ramp rendering.
- terminal_limits(args: argparse.Namespace) -> tuple[int, int | None] - resolve width/height flags against shutil.get_terminal_size.
- find_images(inputs: Sequence[Path], recursive: bool) -> list[Path]; cmd_show(args: argparse.Namespace) -> int; build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int.
Module constants: _RGLIB_SKIP_DIRS (standard VCS/cache/venv skip set: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); IMAGE_SUFFIXES (frozenset: .png .jpg .jpeg .webp .bmp .gif .tiff .svg .ppm); ASCII_RAMP (the ten-character string space, dot, colon, dash, equals, plus, asterisk, hash, percent, at - ascending density); RESET (the ANSI reset escape sequence, ESC [ 0 m).
CLI: parser description "Render images in the terminal."; subparsers dest="command", required=True. Subcommand show: positional inputs (nargs="*", type=Path, help "Images or dirs (default: .)"); -m/--mode (choices blocks, ascii; default blocks); -W/--width (int, default None, "Max columns (default: terminal)"); -H/--height (int, default None, "Max rows (default: terminal)"); -n/--no-limit-height (store_true, "Ignore terminal height"); -N/--no-half-blocks (store_true, "Lower-res space cells"); -i/--invert (store_true, "Invert the ASCII ramp"); -d/--dpi (int, default 96, "SVG raster DPI (default: 96)"); -b/--bg-color (default None, "Composite transparency onto, e.g. black"); -o/--no-recursive (dest recursive, store_false; recursive defaults to True via set_defaults). Handler cmd_show; main returns int(handler(args)).

## Behavior & Invariants
- Image discovery: each input that is a file is used directly; directories are walked with rglob (recursive default) or plain iterdir otherwise; only files whose lowercase suffix is in IMAGE_SUFFIXES are kept; the final list is sorted. No inputs means the current directory. Nothing found prints "No images found." and returns 0.
- Terminal fitting: width defaults to the terminal column count, height to lines minus two (at least 1) unless -H is given or -n is set (then height is None, unlimited). fit_size scales proportionally: width clamped to at least 1, height derived as round(src_h / src_w * width / cell_aspect) clamped to at least 1; when a max height is exceeded the height is clamped and the width recomputed as round(src_w / src_h * height * cell_aspect). Cell aspect accounts for terminal cells being taller than wide: half-blocks use 1.0, full-block mode receives a halved max width and uses 2.0, ASCII uses 2.1.
- render_blocks: resize to (width, rows*2) with LANCZOS; each cell emits an ANSI truecolor sequence setting the 24-bit foreground from the upper pixel and 24-bit background from the lower pixel, followed by the upper-half-block glyph; each line is terminated with the RESET sequence; lines join with newline.
- render_full_blocks: resize to the fitted grid; each pixel becomes two spaces with a 24-bit background color; lines end with RESET.
- render_ascii: convert to grayscale L, resize with the fitted grid; the character for a pixel value v is at index v * (len(ramp) - 1) // 255 into the ramp; by default the ramp is used reversed (dark pixels render dense, suited to dark terminals) and --invert uses it as declared; ASCII output has no ANSI codes.
- load_image: SVG files are rasterized with cairosvg.svg2png(bytestring=..., dpi=...) and opened from the PNG bytes; other formats open directly with PIL. All images convert to RGBA; when a background color is given it is parsed with PIL ImageColor.getcolor(color, "RGBA"), a same-size RGBA canvas is filled with it, and the image is alpha-composited over it; the result converts to RGB.
- Rendering loop: per file, load failures of type OSError or ValueError print "skip <path>: <exc>" to stderr and continue. When more than one image renders, a blank line plus "<path>  (<w>x<h>)" precedes each. Mode ascii uses render_ascii; otherwise no-half-blocks uses render_full_blocks with the full height; default uses render_blocks with the height halved (two pixel rows per text row). Output goes to stdout; return 0.
- Dependencies are optional with clean hints: Pillow missing gives SystemExit "Missing optional dependency: pip install Pillow"; cairosvg missing when an SVG needs it gives SystemExit "SVG needs cairosvg: pip install cairosvg".

## Constraints
- ; `from __future__ import annotations` required.
- Stdlib as used: argparse, collections.abc.Sequence, fnmatch.fnmatchcase, io (BytesIO), os, pathlib.Path, shutil (get_terminal_size), sys, typing. Third-party as used: PIL (Image module: open, convert, resize with Image.Resampling.LANCZOS, new, alpha_composite; ImageColor.getcolor) and cairosvg.svg2png (bytestring + dpi to PNG bytes, imported lazily). No other third-party imports. Keep the half-block renderer as the default, the scandir walker, and terminal-size auto fitting.
- ANSI sequences must be built as truecolor SGR strings (foreground 38;2;r;g;b, background 48;2;r;g;b) followed by the reset sequence; no third-party terminal library.

## Known Issues
- The original wraps imports in try/except ImportError but performs the import outside the try, so the clean SystemExit hints are dead code: the top-level PIL import and the unconditional cairosvg import in load_image would crash with a traceback instead. Specify the corrected behavior: the Pillow import must be guarded so a missing Pillow yields the clean SystemExit message, and the cairosvg import must happen inside the SVG branch only (guarded), so non-SVG images render on installs without cairosvg.
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from fnmatch import fnmatchcase
import io
import os
from pathlib import Path
import shutil
import sys
from typing import TYPE_CHECKING, Any

from PIL import (
    Image,
    Image as pil_image,
    ImageColor,
)


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


IMAGE_SUFFIXES: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff", ".svg", ".ppm"})
ASCII_RAMP: str = " .:-=+*#%@"
RESET: str = "\x1b[0m"


def load_pillow() -> Any:
    """Import PIL.Image or exit with an install hint."""
    try:
        return Image
    except ImportError:
        msg = "Missing optional dependency: pip install Pillow"
        raise SystemExit(msg) from None


def load_image(path: Path, dpi: int, bg_color: str | None) -> Any:
    """Open an image (SVG via cairosvg), composited onto *bg_color*."""
    from cairosvg import svg2png

    Image = load_pillow()
    if path.suffix.lower() == ".svg":
        try:
            png_bytes: bytes = svg2png(bytestring=path.read_bytes(), dpi=dpi) or b""
            image = Image.open(io.BytesIO(png_bytes))
        except ImportError:
            msg = "SVG needs cairosvg: pip install cairosvg"
            raise SystemExit(msg) from None
    else:
        image = Image.open(path)
    image = image.convert("RGBA")
    if bg_color:
        background = pil_image.new("RGBA", image.size, ImageColor.getcolor(bg_color, "RGBA"))
        image = pil_image.alpha_composite(background, image)
    return image.convert("RGB")


def fit_size(src_w: int, src_h: int, max_w: int, max_h: int | None, cell_aspect: float) -> tuple[int, int]:
    """Target pixel-grid size fitting the terminal (cells are tall)."""
    width: int = max(1, max_w)
    height: int = max(1, round(src_h / src_w * width / cell_aspect))
    if max_h is not None and height > max_h:
        height = max_h
        width = max(1, round(src_w / src_h * height * cell_aspect))
    return width, height


def render_blocks(image: Any, max_w: int, max_h: int | None) -> str:
    """Truecolor half-block rendering (upper=fg, lower=bg per cell)."""

    rgb = image.convert("RGB")
    width, rows = fit_size(rgb.width, rgb.height, max_w, max_h, cell_aspect=1.0)
    small = rgb.resize((width, rows * 2), pil_image.Resampling.LANCZOS)
    pixels = small.load()
    lines: list[str] = []
    for row in range(rows):
        cells: list[str] = []
        for col in range(width):
            r1, g1, b1 = pixels[col, row * 2]  # type: ignore[index]
            r2, g2, b2 = pixels[col, row * 2 + 1]  # type: ignore[index]
            cells.append(f"\x1b[38;2;{r1};{g1};{b1}m\x1b[48;2;{r2};{g2};{b2}m▀")
        lines.append("".join(cells) + RESET)
    return "\n".join(lines)


def render_full_blocks(image: Any, max_w: int, max_h: int | None) -> str:
    """Two-spaces-per-pixel background-colour rendering."""

    rgb = image.convert("RGB")
    width, height = fit_size(rgb.width, rgb.height, max(1, max_w // 2), max_h, cell_aspect=2.0)
    small = rgb.resize((width, height), pil_image.Resampling.LANCZOS)
    pixels = small.load()
    lines: list[str] = []
    for row in range(height):
        cells: list[str] = []
        for col in range(width):
            r, g, b = pixels[col, row]  # type: ignore[index]
            cells.append(f"\x1b[48;2;{r};{g};{b}m  ")
        lines.append("".join(cells) + RESET)
    return "\n".join(lines)


def render_ascii(image: Any, max_w: int, max_h: int | None, invert: bool) -> str:
    """Grayscale-ramp ASCII rendering."""

    gray = image.convert("L")
    width, height = fit_size(gray.width, gray.height, max_w, max_h, cell_aspect=2.1)
    small = gray.resize((width, height), pil_image.Resampling.LANCZOS)
    pixels = small.load()
    ramp: str = ASCII_RAMP[::-1] if not invert else ASCII_RAMP
    lines: list[str] = []
    for row in range(height):
        chars: list[str] = []
        for col in range(width):
            value: int = int(pixels[col, row])  # type: ignore[index]
            chars.append(ramp[value * (len(ramp) - 1) // 255])
        lines.append("".join(chars))
    return "\n".join(lines)


def terminal_limits(args: argparse.Namespace) -> tuple[int, int | None]:
    """Resolve -W/-H against the actual terminal size."""

    size = shutil.get_terminal_size()
    width: int = args.width or size.columns
    height: int | None = args.height
    if height is None and not args.no_limit_height:
        height = max(1, size.lines - 2)
    return width, height


def find_images(inputs: Sequence[Path], recursive: bool) -> list[Path]:
    """Collect image paths from file/dir arguments."""

    roots: list[Path] = list(inputs) or [Path.cwd()]
    found: list[Path] = []
    for root in roots:
        if root.is_file():
            found.append(root)
        elif root.is_dir():
            candidates = rglob(root, "*") if recursive else root.iterdir()
            found.extend(p for p in candidates if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES)
    return sorted(found)


def cmd_show(args: argparse.Namespace) -> int:
    """Render each image to the terminal."""

    images: list[Path] = find_images(args.inputs, args.recursive)
    if not images:
        print("No images found.")
        return 0
    width, height = terminal_limits(args)
    for path in images:
        try:
            image: Any = load_image(path, args.dpi, args.bg_color)
        except (OSError, ValueError) as exc:
            print(f"skip {path}: {exc}", file=sys.stderr)
            continue
        if len(images) > 1:
            print(f"\n{path}  ({image.width}x{image.height})")
        if args.mode == "ascii":
            print(render_ascii(image, width, height, args.invert))
        elif args.no_half_blocks:
            print(render_full_blocks(image, width, height))
        else:
            print(render_blocks(image, width, height // 2 if height else None))
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="Render images in the terminal.")
    sub = parser.add_subparsers(dest="command", required=True)
    sh = sub.add_parser("show", help="Display image file(s)/dir(s)")
    sh.add_argument("inputs", nargs="*", type=Path, help="Images or dirs (default: .)")
    sh.add_argument("-m", "--mode", choices=("blocks", "ascii"), default="blocks")
    sh.add_argument("-W", "--width", type=int, default=None, help="Max columns (default: terminal)")
    sh.add_argument("-H", "--height", type=int, default=None, help="Max rows (default: terminal)")
    sh.add_argument("-n", "--no-limit-height", action="store_true", help="Ignore terminal height")
    sh.add_argument("-N", "--no-half-blocks", action="store_true", help="Lower-res space cells")
    sh.add_argument("-i", "--invert", action="store_true", help="Invert the ASCII ramp")
    sh.add_argument("-d", "--dpi", type=int, default=96, help="SVG raster DPI (default: 96)")
    sh.add_argument("-b", "--bg-color", default=None, help="Composite transparency onto, e.g. black")
    sh.add_argument("-o", "--no-recursive", dest="recursive", action="store_false")
    sh.set_defaults(handler=cmd_show, recursive=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
