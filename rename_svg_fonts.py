#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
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


def extract_font_id(svg_text):
    match = re.search(r'<font[^>]*\bid="([^"]+)"', svg_text, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    return None


def rename_svg_font(path_obj: Path) -> None:
    if not path_obj.is_file():
        print(f"Skipping: Not a file - {path_obj.name}")
        return
    try:
        text = path_obj.read_text(encoding="utf-8", errors="ignore")
    except Exception as e:
        print(f"Error reading {path_obj.name}: {e}")
        return
    font_id = extract_font_id(text)
    if not font_id:
        print(f'Skipping {path_obj.name}: Could not find <font id="..."> tag.')
        return
    sanitized_font_id = re.sub(r'[<>:"/\\|?*]', "_", font_id)
    if sanitized_font_id != font_id:
        print(f"Warning: Sanitized font ID for '{font_id}' in '{path_obj.name}' to '{sanitized_font_id}'.")
        font_id = sanitized_font_id
    new_name_obj = path_obj.with_name(font_id + ".svg")
    if new_name_obj == path_obj:
        print(f"No rename needed for {path_obj.name}: already correct name.")
        return
    try:
        path_obj.rename(new_name_obj)
        print(f"Renamed '{path_obj.name}' to '{new_name_obj.name}'")
    except FileExistsError:
        print(f"Error renaming '{path_obj.name}' to '{new_name_obj.name}': Target file already exists.")
    except Exception as e:
        print(f"Error renaming '{path_obj.name}': {e}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        input_path = Path(sys.argv[1])
        if input_path.is_dir():
            print(f"Processing directory: {input_path.resolve()}")
            for item in rglob(input_path, "*"):
                rename_svg_font(item)
        elif input_path.is_file() and input_path.suffix.lower() == ".svg":
            rename_svg_font(input_path)
        else:
            print(f"Error: Invalid path provided. Must be an SVG file or a directory. Path: {input_path}")
            sys.exit(1)
    else:
        cwd = Path()
        print(f"No file specified. Processing current directory: {cwd.resolve()}")
        processed_count = 0
        for item in rglob(cwd, "*.svg"):
            rename_svg_font(item)
            processed_count += 1
        if processed_count == 0:
            print("No SVG files found in the current directory.")
