#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Translate non-ASCII file and directory names to English using Google Translate and rename them in place.

## Goal
Walk the current directory recursively (fastwalk), and for every file or directory whose name stem contains non-ASCII characters, translate the stem to English with deep_translator's GoogleTranslator and rename the entry, keeping the extension. Collisions get numbered variants.

## Interface
Constants: DIRECTORY = "." (the tree processed); non_english_pattern matches any character outside the ASCII range (code points 0 through 127).
- translate_if_needed(name: str) -> str: os.path.splitext; when the stem has no non-ASCII character return the name unchanged. Otherwise GoogleTranslator(source="auto", target="en").translate(stem) and return translated + extension; any exception prints "Translation error for '{name}': {e}" and returns the original name (never raises).
- get_unique_path(path: Path) -> Path: returns path when it does not exist; otherwise probes parent/{stem}_{counter}{extension} for counter 1, 2, 3... until free.
- rename_files(directory: str) -> None: the driver. Entry: if __name__ == "__main__": rename_files(DIRECTORY) (no SystemExit wrapper).

## Behavior & Invariants
- fastwalk.walk_files(directory) supplies candidate paths; each is checked with is_file and is_dir; both kinds are handled identically except the report wording.
- Unchanged names are skipped without touching the filesystem.
- Renames print "File renamed: {old} -> {new}" or "Directory renamed: {old} -> {new}"; the new name always passes through get_unique_path, so existing files are never overwritten.
- Only the stem is translated; the extension (including multi-dot suffixes handled by splitext) survives untouched.

## Constraints
Third-party: fastwalk.walk_files(root) (recursive path generator), deep_translator.GoogleTranslator (translate(text) -> str, imported inside translate_if_needed). Stdlib: __future__ annotations, os, pathlib, re. Termux shebang. Needs network access for translation.
"""

from __future__ import annotations
import os
from pathlib import Path
import re

from fastwalk import walk_files


DIRECTORY = "."
non_english_pattern = re.compile(r"[^\x00-\x7F]")


def translate_if_needed(name: str) -> str:
    from deep_translator import GoogleTranslator

    base, ext = os.path.splitext(name)
    if not non_english_pattern.search(base):
        return name
    try:
        translated = GoogleTranslator(source="auto", target="en").translate(base)
        return translated + ext
    except Exception as e:
        print(f"Translation error for '{name}': {e}")
        return name


def get_unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    base = path.stem
    ext = path.suffix
    parent = path.parent
    counter = 1
    while True:
        new_path = parent / f"{base}_{counter}{ext}"
        if not new_path.exists():
            return new_path
        counter += 1


def rename_files(directory: str) -> None:
    for pth in walk_files(directory):
        path = Path(pth)
        if path.is_file():
            new_name = translate_if_needed(path.name)
            if new_name == path.name:
                continue
            new_path = path.parent / new_name
            new_path = get_unique_path(new_path)
            Path(path).rename(new_path)
            print(f"File renamed: {path.name} -> {new_path.name}")
        elif path.is_dir():
            new_name = translate_if_needed(path.name)
            if new_name == path.name:
                continue
            new_path = path.parent / new_name
            new_path = get_unique_path(new_path)
            Path(path).rename(new_path)
            print(f"Directory renamed: {path.name} -> {new_path.name}")


if __name__ == "__main__":
    rename_files(DIRECTORY)
