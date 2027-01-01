#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement an in-place renamer that transliterates non-ASCII file and directory names into safe ASCII names across Persian, Cyrillic, Chinese, Japanese and other scripts, with dry-run mode and collision-safe targets.

## Goal
Termux filesystem hygiene tool: walk a tree, find entries whose names contain non-ASCII characters, convert each name to ASCII (script-aware when possible), rename in place deepest-first, and report; -n previews without touching the filesystem.

## Interface
Constants: _RGLIB_SKIP_DIRS (skip-name set); MAX_NAME 255; KANA regex over the hiragana/katakana ranges; HAN regex over the CJK ideograph ranges; FA_MARKS regex over the Arabic diacritic ranges; RU_TABLE mapping Cyrillic and Ukrainian codepoints to romanizations (uppercase forms capitalized, hard and soft signs empty); FA_TABLE mapping Persian and Arabic letters (alef variants to a or e, zhe to zh, kaf variants to k, ye variants to y, ghayn and qaf to gh, gutturals dropped), Arabic-Indic and Extended Arabic-Indic digits to ASCII digits, ZWNJ to underscore, tatweel dropped, Arabic punctuation mapped; BAD_CHARS covering the characters Windows forbids in file names plus control characters; RESERVED = {CON, PRN, AUX, NUL, COM1 through COM9, LPT1 through LPT9}.

Optional transliterators loaded with try/except and possibly None: pypinyin.lazy_pinyin, a pykakasi converter instance, unidecode.unidecode.

- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: the shared scandir-based walk (symlinks skipped, skip dirs pruned, unreadable dirs ignored).
- _japanese(text: str) -> str: per kakasi conversion item, keep the original when it is ASCII, else the hepburn romaji followed by an underscore; concatenates.
- _chinese(text: str) -> str: each Han run becomes an underscore, the underscore-joined pinyin syllables, and an underscore.
- _ascii_fallback(text: str) -> str: unidecode when available; else NFKD decomposition, combining marks dropped, remaining non-ASCII replaced by underscore.
- _clean(name: str, original: str) -> str: forbidden characters become underscores; repeated underscores collapse; repeated spaces collapse; underscores before dots are removed; leading and trailing underscores are stripped unless the original name had them; trailing spaces and dots are stripped; an empty result becomes "unnamed"; a first segment matching RESERVED case-insensitively gains a leading underscore; names longer than MAX_NAME are cut to 255 characters keeping up to 20 characters of the suffix.
- transliterate(name: str) -> str: NFKC normalize, strip Arabic diacritics, Japanese conversion when kana is present and kakasi available, Chinese conversion when Han is present and pypinyin available, then the Cyrillic and Persian tables, then the ASCII fallback, then _clean.
- _key(path: Path) -> str: casefolded string form.
- unique_target(path: Path, claimed: set) -> Path: a target is free when its key is unclaimed, it does not exist and is not a symlink; otherwise candidates "<stem>_<n><suffix>" with n rising from 1 until one is free.
- main() -> int. Guard: raise SystemExit(main()).

CLI: positional root (Path, default "."), -n/--dry-run store_true ("show renames without doing them").

## Behavior & Invariants
stdout and stderr are reconfigured with errors backslashreplace when supported. Missing optional libraries print a warning naming pypinyin (Chinese) or pykakasi (Japanese). Root is resolved; not a directory prints an error and returns 1. Entries come from rglob minus any path whose parts intersect dh.SKIP_DIRS, sorted deepest first. Pure-ASCII names are skipped; unchanged transliterations are skipped. Targets are claimed in a casefolded set as they are printed. Each rename prints "<relative path>  ->  <new name>"; dry run counts renames without renaming; OSError prints the error to stderr and counts as failed. Summary "<would rename|renamed> N item(s), M error(s)."; exit 2 when any rename failed, else 0.

## Constraints
; from __future__ import annotations. Stdlib: argparse, fnmatch, os, pathlib, re, sys, typing, unicodedata. Third-party: dh (SKIP_DIRS, a set of directory names); optional pypinyin (lazy_pinyin(str) -> list of ascii syllables), pykakasi (kakasi().convert(text) -> dicts with orig and hepburn keys), unidecode (unidecode(text) -> ascii string).
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Any, cast
import unicodedata

from dh import SKIP_DIRS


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
    from pypinyin import lazy_pinyin
except ImportError:
    lazy_pinyin: Any = None
try:
    import pykakasi

    _KAKASI = pykakasi.kakasi()
except ImportError:
    _KAKASI = None
try:
    from unidecode import unidecode
except ImportError:
    unidecode: Any = None

MAX_NAME: int = 255
KANA = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff]")
HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002ebef]+")
FA_MARKS = re.compile(r"[\u064b-\u065f\u0670\u06d6-\u06ed]")
_RU: dict[str, str] = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "yo",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "y",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "kh",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "shch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
    "і": "i",
    "ї": "yi",
    "є": "ye",
    "ґ": "g",
    "ў": "u",
}
RU_TABLE: dict[int, str] = {}
for _k, _v in _RU.items():
    RU_TABLE[ord(_k)] = _v
    RU_TABLE[ord(_k.upper())] = _v.capitalize()
_FA: dict[str, str] = {
    "ا": "a",
    "آ": "a",
    "أ": "a",
    "إ": "e",
    "ء": "",
    "ئ": "",
    "ؤ": "",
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
    "ع": "",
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
    "ة": "h",
    "ی": "y",
    "ي": "y",
    "ى": "y",
    "\u200c": "_",
    "\u200d": "",
    "\u0640": "",
    "،": ",",
    "؛": ";",
    "؟": "",
}
for _i in range(10):
    _FA[chr(0x06F0 + _i)] = str(_i)
    _FA[chr(0x0660 + _i)] = str(_i)
FA_TABLE: dict[int, str] = {ord(k): v for k, v in _FA.items()}
BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED: set[Any] = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def _japanese(text: str) -> str:
    assert _KAKASI is not None  # only called when KANA matches and _KAKASI is set
    parts = []
    for item in _KAKASI.convert(text):
        orig = item["orig"]
        parts.append(orig if orig.isascii() else item["hepburn"] + "_")
    return "".join(parts)


def _chinese(text: str) -> str:
    return HAN.sub(lambda m: "_" + "_".join(lazy_pinyin(m.group())) + "_", text)


def _ascii_fallback(text: str) -> str:

    if unidecode:
        return unidecode(text)
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c if c.isascii() else "_" for c in decomposed if not unicodedata.combining(c))


def _clean(name: str, original: str) -> str:

    name = BAD_CHARS.sub("_", name)
    name = re.sub(r"_{2,}", "_", name)
    name = re.sub(r"\s{2,}", " ", name)
    name = re.sub(r"_+(?=\.)", "", name)
    if not original.startswith("_"):
        name = name.lstrip("_")
    if not original.endswith("_"):
        name = name.rstrip("_")
    name = name.rstrip(" .")
    if not name:
        name = "unnamed"
    if name.split(".")[0].upper() in RESERVED:
        name = "_" + name
    if len(name) > MAX_NAME:
        suffix = Path(name).suffix[:20]
        name = name[: MAX_NAME - len(suffix)] + suffix
    return name


def transliterate(name: str) -> str:

    text = unicodedata.normalize("NFKC", name)
    text = FA_MARKS.sub("", text)
    if KANA.search(text) and _KAKASI:
        text = _japanese(text)
    elif HAN.search(text) and lazy_pinyin:
        text = _chinese(text)
    text = text.translate(RU_TABLE).translate(FA_TABLE)
    text = _ascii_fallback(text)
    return _clean(text, name)


def _key(path: Path) -> str:
    return str(path).casefold()


def unique_target(path: Path, claimed: set) -> Path:

    def free(p: Path) -> bool:
        return _key(p) not in claimed and not p.exists() and not p.is_symlink()

    if free(path):
        return path
    n = 1
    while True:
        candidate = path.with_name(f"{path.stem}_{n}{path.suffix}")
        if free(candidate):
            return candidate
        n += 1


def main() -> int:

    parser = argparse.ArgumentParser(description="Transliterate non-ASCII file/dir names in place.")
    parser.add_argument("root", nargs="?", default=".", type=Path)
    parser.add_argument("-n", "--dry-run", action="store_true", help="show renames without doing them")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        cast("Any", sys.stdout).reconfigure(errors="backslashreplace")
        cast("Any", sys.stderr).reconfigure(errors="backslashreplace")
    for lib, label in ((lazy_pinyin, "pypinyin (Chinese)"), (_KAKASI, "pykakasi (Japanese)")):
        if lib is None:
            print(f"warning: {label} not installed; falling back to a rougher conversion", file=sys.stderr)
    root = args.root.resolve()
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 1
    entries = [p for p in rglob(root, "*") if not SKIP_DIRS.intersection(p.relative_to(root).parts)]
    entries.sort(key=lambda p: len(p.parts), reverse=True)
    claimed: set = set()
    renamed = failed = 0
    for old in entries:
        if old.name.isascii():
            continue
        new_name = transliterate(old.name)
        if new_name == old.name:
            continue
        new = unique_target(old.with_name(new_name), claimed)
        claimed.add(_key(new))
        print(f"{old.relative_to(root)}  ->  {new.name}")
        if args.dry_run:
            renamed += 1
            continue
        try:
            old.rename(new)
            renamed += 1
        except OSError as exc:
            failed += 1
            print(f"  error: {exc}", file=sys.stderr)
    verb = "would rename" if args.dry_run else "renamed"
    print(f"\n{verb} {renamed} item(s), {failed} error(s).")
    return 2 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
