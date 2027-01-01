#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Translate non-ASCII file and directory names to English via Google Translate and rename them in place.

## Goal
Walk the current directory recursively (fastwalk) and rename every entry whose stem contains a non-ASCII character, replacing the stem with its English translation while keeping the extension. Name collisions are resolved with numbered suffixes.

## Interface
Constants: DIRECTORY = Path.cwd(); non_english_pattern matches any character outside the ASCII range (code points 0 through 127).
- is_english(text: str) -> bool: True when the text contains no non-ASCII character.
- translate_filename(filename: str): GoogleTranslator(source="auto", target="en").translate(filename) (deep_translator imported inside); on any exception prints "Translation error for {filename}: {e}" and returns the original name (never raises).
- rename_files(directory: str) -> None: the driver. Entry: if __name__ == "__main__": rename_files(DIRECTORY) (no SystemExit wrapper).

## Behavior & Invariants
- fastwalk.walk_files(directory) yields candidates; entries with an English stem are skipped.
- Files: translate the stem (path.stem); new_path = path.with_stem(translated); while the target exists, try {translated base}_{counter}{extension} with counter starting at 1 (os.path.splitext on the translated name). Rename and print "Renamed file: {old} -> {new}".
- Directories: translate the full name; new_path = path.with_name(translated); while it exists, use "{original path}_{counter}" (counter from 1). Rename and print "Renamed directory: {old} -> {new}".
- Nothing is ever overwritten: every rename targets a verified non-existing path. Translation failures leave the name untouched.

## Constraints
Third-party: fastwalk.walk_files(root) (recursive path generator), deep_translator.GoogleTranslator (translate(text) -> str). Stdlib: __future__ annotations, os, pathlib, re. Needs network access. Termux shebang.
"""

from __future__ import annotations
import os
from pathlib import Path
import re

from fastwalk import walk_files


DIRECTORY = Path.cwd()
non_english_pattern = re.compile(r"[^\x00-\x7F]")


def is_english(text: str) -> bool:
    return not non_english_pattern.search(text)


def translate_filename(filename: str):
    from deep_translator import GoogleTranslator

    try:
        return GoogleTranslator(source="auto", target="en").translate(filename)
    except Exception as e:
        print(f"Translation error for {filename}: {e}")
        return filename


def rename_files(directory: str) -> None:
    for path in walk_files(directory):
        if is_english(path.stem):
            continue
        if path.is_file():
            original_path = path
            new_name = translate_filename(path.stem)
            new_path = path.with_stem(new_name)
            counter = 1
            while new_path.exists():
                name, ext = os.path.splitext(new_name)
                new_path = path.with_name(f"{name}_{counter}{ext}")
                counter += 1
            Path(original_path).rename(new_path)
            print(f"Renamed file: {original_path.name} -> {new_path.name}")
        elif path.is_dir():
            original_path = path
            new_name = translate_filename(path.name)
            new_path = path.with_name(new_name)
            counter = 1
            while new_path.exists():
                new_path = Path(f"{original_path}_{counter}")
                counter += 1
            Path(original_path).rename(new_path)
            print(f"Renamed directory: {original_path.name} -> {new_path.name}")


if __name__ == "__main__":
    rename_files(DIRECTORY)
