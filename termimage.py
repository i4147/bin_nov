#!/data/data/com.termux/files/usr/bin/env python
"""
A lightweight Python implementation of termimage.
Displays images directly in the terminal using ANSI escape codes.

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
