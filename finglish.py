#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement finglish.py, a Termux CLI that transliterates Persian characters in file names to Latin (Finglish) letters.

## Goal
Walk the given directory tree and rename every file whose stem contains Persian characters, converting the stem so it is ASCII/Latin friendly while keeping the extension. Print "Renamed: <old> -> <new>" per change and "Error renaming <path>: <reason>" on failure.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks; skips the fixed set of VCS/cache/venv/node_modules/build dirs; slashed patterns delegate to Path.rglob.
- custom_persian_to_finglish(text: str) -> str
- convert_filenames_with_pathlib(directory: str = ".") -> None; called directly under the main guard.

## Behavior & Invariants
- Transliteration map: alef and alef-madda to a; be b; pe p; te t; se s; jim j; che ch; he h; khe kh; dal d; zal z; re r; zhe zh; sin s; shin sh; sad s; zad z; ta t; za z; ein a; gheyn gh; fe f; ghaf gh; kaf k; gaf g; lam l; mim m; nun n; noon h (heh). Unmapped characters pass through unchanged.
- Contextual rules within each space-separated word: vav is v at position 0, otherwise o; ye is y at position 0 or at the last position, otherwise i.
- Words are split on single spaces; empty words between separators are preserved as empty entries; the processed words are joined with underscores.
- Per file: NFKD-normalize the stem, transliterate it, then drop empty underscore-separated segments (collapse runs), and append the original suffix; rename only when the new name differs.
- Renames use Path.rename; OSError is caught and reported, never raised.
- The directory defaults to "."; scanning covers all entries via pattern "*".

## Constraints
Termux shebang; from __future__ import annotations; stdlib only (fnmatch, os, pathlib, unicodedata).
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import unicodedata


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


def custom_persian_to_finglish(text: str) -> str:
    persian_map = {
        "ا": "a",
        "آ": "a",
        "ب": "b",
        "پ": "p",
        "ت": "t",
        "ث": "s",
        "ج": "j",
        "چ": "ch",
        "ح": "h",
        "خ": "kh",
        "د": "d",
        "ذ": "z",
        "ر": "r",
        "ز": "z",
        "ژ": "zh",
        "س": "s",
        "ش": "sh",
        "ص": "s",
        "ض": "z",
        "ط": "t",
        "ظ": "z",
        "ع": "a",
        "غ": "gh",
        "ف": "f",
        "ق": "gh",
        "ک": "k",
        "گ": "g",
        "ل": "l",
        "م": "m",
        "ن": "n",
        "ه": "h",
    }
    words = text.split(" ")
    processed_words = []
    for word in words:
        if not word:
            processed_words.append("")
            continue
        processed_word = ""
        chars = list(word)
        for i, char in enumerate(chars):
            if char == "و":
                if i == 0:
                    processed_word += "v"
                else:
                    processed_word += "o"
            elif char == "ی":
                if i == 0 or i == len(chars) - 1:
                    processed_word += "y"
                else:
                    processed_word += "i"
            else:
                processed_word += persian_map.get(char, char)
        processed_words.append(processed_word)
    return "_".join(processed_words)


def convert_filenames_with_pathlib(directory: str = ".") -> None:
    start_path = Path(directory)
    for path in rglob(start_path, "*"):
        original_filename_stem = path.stem
        original_extension = path.suffix
        normalized_stem = unicodedata.normalize("NFKD", original_filename_stem)
        finglish_stem = custom_persian_to_finglish(normalized_stem)
        finglish_stem_cleaned = "_".join(filter(None, finglish_stem.split("_")))
        new_filename = finglish_stem_cleaned + original_extension
        if new_filename != path.name:
            new_path = path.with_name(new_filename)
            try:
                path.rename(new_path)
                print(f"Renamed: {path} -> {new_path}")
            except OSError as e:
                print(f"Error renaming {path}: {e}")


if __name__ == "__main__":
    convert_filenames_with_pathlib()
