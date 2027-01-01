#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a dry-run-by-default CLI that recursively renames files and directories carrying Persian characters to safe ASCII names.

## Goal
Recursively transliterate Persian filenames and directory names under the given paths (default "."): Persian and Arabic letters become Latin equivalents, digits become ASCII digits, diacritics vanish, and every resulting name contains only ASCII letters, digits, dot, underscore and hyphen. -w performs real renames; otherwise only "old -> new" lines are printed.

## Interface
- PERSIAN_MAP: Persian and Arabic letter forms mapped to Latin digraphs or letters (alef variants to "a", the beh family across b/p/t/s/j/ch/h/kh/d/z/r/zh/sh, qaf and ghaf to "gh", kaf variants to "k", heh variants to "h", yeh variants to "y", hamza forms to "o" or empty); Persian digits U+06F0-U+06F9 and Arabic-Indic digits U+0660-U+0669 mapped to "0"-"9"; Arabic diacritics U+064B-U+0652 and superscript alef U+0670 mapped to ""; zero-width non-joiner U+200C to "_"; zero-width joiner U+200D to ""; space to "_".
- SAFE_CHARS: everything outside ASCII letters, digits, dot, underscore and hyphen becomes "_". MULTIPLE_UNDERSCORES: underscore runs collapse to one.
- transliterate(text: str) -> str: scans left to right; the lam-alef ligature (two characters) maps to "la" before single-character mapping; mapped characters come from PERSIAN_MAP; ASCII alphanumerics and ._- pass through; any other character is NFKD-normalized and stripped to ASCII, falling back to "_" when nothing remains; finally unsafe runs become "_", underscore runs collapse, leading/trailing ._- and spaces are stripped, and an empty result becomes "file".
- unique_path(path: Path, reserved: set[Path]) -> Path: returns path when it is neither reserved nor existing; otherwise stem_{n}suffix for n = 1, 2, ... until free.
- collect_entries(root: Path) -> list[Path]: rglob "*" sorted by descending path-part count, i.e. deepest entries first so children rename before their parents.
- rename_tree(root: Path, dry_run: bool) -> None: for each entry, files become transliterate(stem) plus the original suffix, directories transliterate the whole name; unchanged names skip; the destination is chosen via unique_path against a running reserved set so planned renames never collide; prints "{entry} -> {destination}"; unless dry_run, renames with Path.rename, failures print "FAILED: {entry}: {exc}" and release the reservation.
- parse_args() -> argparse.Namespace: description "Recursively transliterate Persian filenames/directories."; positional paths, nargs="*", type=Path ("files/directories to process; defaults to current directory"); -w / --write, store_true ("actually rename files/directories; default is dry-run").
- main() -> None: roots default to [Path()]; each expanduser; missing prints "NOT FOUND: {root}" and continues; a file root is renamed as transliterate(stem) plus suffix (skipped when unchanged, printed always, renamed only with -w, failures "FAILED: {root}: {exc}", uniqueness checked against the filesystem with an empty reserved set); a directory root goes through rename_tree(root, dry_run=not args.write). Entry: raise SystemExit(main()).

## Behavior & Invariants
- File suffixes (the last dot segment) are never transliterated; directory names are transliterated whole.
- Dry-run reserves planned destinations so the reported plan is collision-free; real renames propagate failures without aborting the walk.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive fnmatch over entry names below root returning Paths for files and directories; skips symlinks; prunes the default _RGLIB_SKIP_DIRS set (VCS, caches, venvs, node_modules, build/dist/target, IDE dirs); unreadable directories yield nothing; slashed patterns delegate to pathlib.Path.rglob.

## Constraints
- ; from __future__ import annotations; stdlib only (argparse, fnmatch, os, pathlib, re, typing, unicodedata).
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
import pathlib
from pathlib import Path
import re
from typing import TYPE_CHECKING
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


PERSIAN_MAP: dict[str, str] = {
    "ا": "a",
    "آ": "a",
    "أ": "a",
    "إ": "e",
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
    "ك": "k",
    "گ": "g",
    "ل": "l",
    "م": "m",
    "ن": "n",
    "و": "v",
    "ه": "h",
    "ی": "y",
    "ي": "y",
    "ئ": "y",
    "ء": "",
    "ة": "h",
    "ؤ": "o",
    "لا": "la",
    "ۀ": "h",
    "ہ": "h",
    "ے": "y",
    "۰": "0",
    "۱": "1",
    "۲": "2",
    "۳": "3",
    "۴": "4",
    "۵": "5",
    "۶": "6",
    "۷": "7",
    "۸": "8",
    "۹": "9",
    "٠": "0",
    "١": "1",
    "٢": "2",
    "٣": "3",
    "٤": "4",
    "٥": "5",
    "٦": "6",
    "٧": "7",
    "٨": "8",
    "٩": "9",
    "\u064b": "",
    "\u064c": "",
    "\u064d": "",
    "\u064e": "",
    "\u064f": "",
    "\u0650": "",
    "\u0651": "",
    "\u0652": "",
    "\u0670": "",
    "\u200c": "_",
    "\u200d": "",
    " ": "_",
}
SAFE_CHARS = re.compile(r"[^A-Za-z0-9._-]+")
MULTIPLE_UNDERSCORES = re.compile(r"_+")


def transliterate(text: str) -> str:

    result: list[str] = []
    i = 0
    while i < len(text):
        if text.startswith("لا", i):
            result.append("la")
            i += 2
            continue
        char = text[i]
        if char in PERSIAN_MAP:
            result.append(PERSIAN_MAP[char])
            i += 1
            continue
        if char.isascii() and (char.isalnum() or char in "._-"):
            result.append(char)
            i += 1
            continue
        normalized = unicodedata.normalize("NFKD", char)
        ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
        if ascii_text:
            result.append(ascii_text)
        else:
            result.append("_")
        i += 1
    name = "".join(result)
    name = SAFE_CHARS.sub("_", name)
    name = MULTIPLE_UNDERSCORES.sub("_", name)
    name = name.strip("._- ")
    return name or "file"


def unique_path(path: pathlib.Path, reserved: set[pathlib.Path]) -> pathlib.Path:
    if path not in reserved and not path.exists():
        return path
    parent = path.parent
    stem = path.stem
    suffix = path.suffix
    counter = 1
    while True:
        candidate = parent / f"{stem}_{counter}{suffix}"
        if candidate not in reserved and not candidate.exists():
            return candidate
        counter += 1


def collect_entries(root: pathlib.Path) -> list[pathlib.Path]:
    return sorted(rglob(root, "*"), key=lambda path: len(path.parts), reverse=True)


def rename_tree(root: pathlib.Path, dry_run: bool) -> None:

    entries = collect_entries(root)
    reserved: set[pathlib.Path] = set()
    for entry in entries:
        original_name = entry.name
        if entry.is_file():
            new_stem = transliterate(entry.stem)
            new_name = f"{new_stem}{entry.suffix}"
        else:
            new_name = transliterate(original_name)
        if new_name == original_name:
            continue
        destination = unique_path(entry.parent / new_name, reserved)
        reserved.add(destination)
        print(f"{entry} -> {destination}")
        if dry_run:
            continue
        try:
            entry.rename(destination)
        except OSError as exc:
            print(f"FAILED: {entry}: {exc}")
            reserved.discard(destination)


def parse_args() -> argparse.Namespace:

    parser = argparse.ArgumentParser(description="Recursively transliterate Persian filenames/directories.")
    parser.add_argument(
        "paths", nargs="*", type=pathlib.Path, help="files/directories to process; defaults to current directory"
    )
    parser.add_argument(
        "-w", "--write", action="store_true", help="actually rename files/directories; default is dry-run"
    )
    return parser.parse_args()


def main() -> None:

    args = parse_args()
    roots = args.paths or [pathlib.Path()]
    for root in roots:
        root = root.expanduser()
        if not root.exists():
            print(f"NOT FOUND: {root}")
            continue
        if root.is_file():
            new_name = transliterate(root.stem) + root.suffix
            if new_name == root.name:
                continue
            destination = unique_path(root.parent / new_name, set())
            print(f"{root} -> {destination}")
            if args.write:
                try:
                    root.rename(destination)
                except OSError as exc:
                    print(f"FAILED: {root}: {exc}")
        elif root.is_dir():
            rename_tree(root, dry_run=not args.write)


if __name__ == "__main__":
    raise SystemExit(main())
