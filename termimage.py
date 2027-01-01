#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a terminal image viewer that renders image files in the terminal using ANSI half-block characters.

## Goal
A Termux/Android CLI tool that displays images directly in the terminal as 24-bit color art. Inputs are image file paths and/or directories on the command line (default: the current directory, searched recursively). For every image it prints a separator line followed by the rendered art. Warnings go to stderr, everything else to stdout. Typical use: viewing screenshots on a phone from the shell.

## Interface
Constants:
- IMAGE_EXTENSIONS: set of lowercase suffixes .png, .jpg, .jpeg, .gif, .bmp, .webp.
- _RGLIB_SKIP_DIRS: directory names pruned during recursion (VCS dirs, __pycache__, tool caches, virtualenvs, node_modules, site-packages, dist, build, target, IDE dirs, .gradle).

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive fnmatchcase match of entry names below root built on os.scandir; never follows or yields symlinks; does not descend into names in skip_dirs (default set above) though it still lists them; OSError while scanning is swallowed silently; a pattern containing a slash delegates to Path.rglob; scandir order, root itself excluded.
- is_image_file(path: Path) -> bool: True when path is an existing file whose lowercased suffix is in IMAGE_EXTENSIONS.
- get_terminal_width() -> int: os.get_terminal_size().columns, 80 on OSError.
- load_ppm(path: Path): parse PPM (P6 binary and P3 ASCII). Header tokens are read line by line, skipping blank lines and lines starting with the comment marker #, until four tokens exist (magic, width, height, max value). Pixels come from the remaining bytes grouped three at a time (raw bytes for P6, whitespace-separated ints for P3); trailing incomplete groups are dropped. Returns (width, height, pixels) with pixels as (r, g, b) tuples.
- render_half_blocks(width, height, pixels, max_width) -> str: downscale by scale = max(1, width // max_width), sampling pixel (x*scale, y*scale) clamped to image bounds, black for out-of-range indexes. Pairs of pixel rows merge into one text line using the upper half block glyph U+2580: top pixel as SGR 38;2;r;g;b foreground, bottom pixel as SGR 48;2;r;g;b background, then SGR 0 reset. A trailing odd row is dropped. Lines join with a single newline.
- render_file(path: Path, max_width: int) -> None: print a blank line and a "--- {path} ---" separator; render via Pillow when importable (open, convert to RGB, getdata); without Pillow, render .ppm files via load_ppm (parse errors print "Error reading PPM file {path}: {e}"); otherwise print a hint to install pillow for PNG/JPG/WebP/GIF support.
- traverse_directory(root_dir: Path) -> list[Path]: sorted image files under root_dir via rglob.
- main() -> None.

CLI (argparse, default prog): positional paths, nargs="*", type=Path, help "Image files or directories to render. Defaults to current directory recursively if omitted."; -w/--width, int, default None, help "Target rendering width in terminal columns (defaults to auto terminal width).".

## Behavior & Invariants
- Render width: -w when given, else the terminal width.
- No paths: traverse the current directory. Each given directory is traversed; each supported image file is rendered; anything else prints "Warning: '{path}' is not a directory or supported image file." to stderr.
- No images found: "No image files found." then exit 0.
- Images render in collection order; a broken image never aborts the run (per-file fallback and error handling).
- Entry point: under __main__, raise SystemExit(main()); normal runs exit 0.

## Constraints
. Stdlib: argparse, fnmatch, os, pathlib, sys. Third-party: Pillow only, imported lazily inside render_file; the tool must remain usable without Pillow for .ppm input.
"""

import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys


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


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}


def is_image_file(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS


def get_terminal_width() -> int:
    try:
        return os.get_terminal_size().columns
    except OSError:
        return 80


def load_ppm(path: Path):
    with path.open("rb") as f:
        header = []
        while len(header) < 4:
            line = f.readline().strip()
            if not line or line.startswith(b"#"):
                continue
            header.extend(line.split())

        fmt, width, height, max_val = (header[0], int(header[1]), int(header[2]), int(header[3]))
        data = f.read()

    pixels = []
    if fmt == b"P6":
        for i in range(0, len(data), 3):
            if i + 2 < len(data):
                pixels.append((data[i], data[i + 1], data[i + 2]))
    elif fmt == b"P3":
        numbers = [int(n) for n in data.split()]
        for i in range(0, len(numbers), 3):
            pixels.append((numbers[i], numbers[i + 1], numbers[i + 2]))

    return width, height, pixels


def render_half_blocks(width: int, height: int, pixels: list[tuple[int, int, int]], max_width: int):

    scale = max(1, width // max_width)
    scaled_w = width // scale
    scaled_h = height // scale

    grid = []
    for y in range(scaled_h):
        row = []
        for x in range(scaled_w):
            orig_x = min(x * scale, width - 1)
            orig_y = min(y * scale, height - 1)
            idx = orig_y * width + orig_x
            row.append(pixels[idx] if idx < len(pixels) else (0, 0, 0))
        grid.append(row)

    lines = []
    for y in range(0, scaled_h - 1, 2):
        row_str = []
        for x in range(scaled_w):
            top_r, top_g, top_b = grid[y][x]
            bot_r, bot_g, bot_b = grid[y + 1][x]

            cell = f"\033[38;2;{top_r};{top_g};{top_b}m\033[48;2;{bot_r};{bot_g};{bot_b}m▀\033[0m"
            row_str.append(cell)
        lines.append("".join(row_str))

    return "\n".join(lines)


def render_file(path: Path, max_width: int):
    from PIL import Image

    print(f"\n--- {path} ---")

    try:
        with Image.open(path) as img:
            img = img.convert("RGB")
            w, h = img.size
            pixels = list(img.getdata())
            print(render_half_blocks(w, h, pixels, max_width))
            return
    except ImportError:
        pass

    if path.suffix.lower() == ".ppm":
        try:
            w, h, pixels = load_ppm(path)
            print(render_half_blocks(w, h, pixels, max_width))
            return
        except Exception as e:
            print(f"Error reading PPM file {path}: {e}")
            return

    print(f"Unable to render '{path.name}'. Install 'Pillow' (`pip install pillow`) to view PNG/JPG/WebP/GIF formats.")


def traverse_directory(root_dir: Path) -> list[Path]:
    images = []

    for path in rglob(root_dir, "*"):
        if is_image_file(path):
            images.append(path)
    return sorted(images)


def main():
    parser = argparse.ArgumentParser(description="Termimage in Python: Render images in your terminal.")
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="Image files or directories to render. Defaults to current directory recursively if omitted.",
    )
    parser.add_argument(
        "-w",
        "--width",
        type=int,
        default=None,
        help="Target rendering width in terminal columns (defaults to auto terminal width).",
    )

    args = parser.parse_args()
    max_width = args.width or get_terminal_width()

    if not args.paths:
        target_paths = [Path.cwd()]
    else:
        target_paths = args.paths

    target_images: list[Path] = []
    for path in target_paths:
        if path.is_dir():
            target_images.extend(traverse_directory(path))
        elif is_image_file(path):
            target_images.append(path)
        else:
            print(f"Warning: '{path}' is not a directory or supported image file.", file=sys.stderr)

    if not target_images:
        print("No image files found.")
        sys.exit(0)

    for img_path in target_images:
        render_file(img_path, max_width)


if __name__ == "__main__":
    raise SystemExit(main())
