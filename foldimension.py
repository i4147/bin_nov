#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement foldimension.py, a Termux CLI that organizes images into folders named after their pixel dimensions.

## Goal
Scan the current directory tree for image files, group them by width-times-height, and move each image into a folder named "<width>x<height>"; images with a unique size go into "other". Destination name collisions are resolved with numbered copies.

## Interface
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".tif", ".webp", ".ico"}.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks; skips the fixed set of VCS/cache/venv/node_modules/build dirs; slashed patterns delegate to Path.rglob.
- collect_images(root: Path) -> dict mapping (width, height) tuples to file lists: only walked files with a lowercased matching suffix; each is opened with PIL to read img.size; unreadable files print "Warning: Skipping <path> - <reason>" and are skipped.
- unique_destination(dest: Path) -> Path: the path itself when free, else "<stem>_<counter><suffix>" from counter 1 upward.
- organize_images(root: Path, size_to_files: dict) -> None; main() -> None; entry under the main guard via raise SystemExit(main()).

## Behavior & Invariants
- The Pillow import is guarded: on ImportError print "Error: This script requires Pillow. Install it with: pip install Pillow" and exit 1.
- Groups of exactly one file target the folder "other"; larger groups target "<width>x<height>". Folders are created with parents and exist_ok under the scan root.
- Each file is moved with shutil.move to folder/<name>, passing through unique_destination first; every move prints "Moved: <src> -> <dest>".
- main() uses Path.cwd() as root, announces the scan, and with zero images prints "No image files found." and returns; otherwise it prints the total image count and group count, runs organize_images, and prints "Done.".

## Constraints
Termux shebang; from __future__ import annotations; stdlib (collections.defaultdict, fnmatch, os, pathlib, shutil, sys) plus Pillow's PIL.Image used only for opening images and reading sizes.
"""

from __future__ import annotations
from collections import defaultdict
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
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


try:
    from PIL import Image
except ImportError:
    print("Error: This script requires Pillow. Install it with: pip install Pillow")
    sys.exit(1)
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".tif", ".webp", ".ico"}


def collect_images(root: Path):
    size_to_files = defaultdict(list)
    for path in rglob(root, "*"):
        if not path.is_file():
            continue
        if path.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        try:
            with Image.open(path) as img:
                width, height = img.size
            size_to_files[width, height].append(path)
        except Exception as e:
            print(f"Warning: Skipping {path} - {e}")
    return size_to_files


def unique_destination(dest: Path) -> Path:
    if not dest.exists():
        return dest
    stem = dest.stem
    suffix = dest.suffix
    parent = dest.parent
    counter = 1
    while True:
        new_dest = parent / f"{stem}_{counter}{suffix}"
        if not new_dest.exists():
            return new_dest
        counter += 1


def organize_images(root: Path, size_to_files: dict) -> None:
    for (width, height), files in size_to_files.items():
        if len(files) == 1:
            folder = "other"
        else:
            folder = f"{width}x{height}"
        folder_path = root / folder
        folder_path.mkdir(parents=True, exist_ok=True)
        for src in files:
            dest = folder_path / src.name
            dest = unique_destination(dest)
            shutil.move(src, dest)
            print(f"Moved: {src} -> {dest}")


def main() -> None:
    root = Path.cwd()
    print(f"Scanning {root} for image files...")
    size_to_files = collect_images(root)
    total_files = sum(len(v) for v in size_to_files.values())
    if total_files == 0:
        print("No image files found.")
        return
    print(f"Found {total_files} image(s) in {len(size_to_files)} resolution group(s).")
    organize_images(root, size_to_files)
    print("Done.")


if __name__ == "__main__":
    raise SystemExit(main())
