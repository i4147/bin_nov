#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement rename_svg_fonts.py, a Termux CLI that renames SVG font files to the id attribute of their font tag.

## Goal
For each target SVG, read the font id from the markup and rename the file to "<id>.svg" so file names match font ids. Skips, warnings, and errors are printed, never raised.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks; skips the fixed set of VCS/cache/venv/node_modules/build dirs; slashed patterns delegate to Path.rglob.
- extract_font_id(svg_text) -> str | None: the id attribute of the font tag (case-insensitive match), stripped; None when absent.
- rename_svg_font(path_obj: Path) -> None.
No main() function: the main guard contains the CLI logic directly.

## Behavior & Invariants
- Non-file paths are skipped with "Skipping: Not a file".
- Files are read as UTF-8 ignoring decode errors; read failures print an error and skip.
- No font id prints 'Skipping <name>: Could not find <font id="..."> tag.' (with the tag shown in quoted form).
- The id is sanitized for filesystem use: the characters angle brackets, colon, double quote, forward slash, backward slash, pipe, question mark, and asterisk are replaced with underscores; a change prints a warning naming the original and sanitized id.
- When the target name equals the current name, print "No rename needed..."; otherwise rename and print "Renamed '<old>' to '<new>'". An existing target prints an "already exists" error; any other rename failure prints the error.
- CLI: with a first argument, a directory processes every walked entry (non-SVGs simply skip themselves), a file with a lowercased .svg suffix is processed directly, anything else prints "Error: Invalid path provided..." and exits 1. Without an argument, process "*.svg" under the current directory after announcing it; if none were found print "No SVG files found in the current directory."

## Constraints
Termux shebang; from __future__ import annotations; stdlib only (fnmatch, os, pathlib, re, sys).
"""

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
