#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a filename spell-checker that finds misspelled words in file names below a directory and can rename files using hunspell's best suggestion.

## Goal
Recursively scan a directory, split each file's stem into words (splitting on non-letters and on camel-case boundaries), check the words with hunspell, list every file containing a misspelled word, and with -a rename each such file to its corrected name. Exit 0 normally; exit 1 when the directory or a dictionary is missing.

## Interface
_RGLIB_SKIP_DIRS: heavy directory set: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir walk, skip symlinks and skip dirs, fnmatchcase name matching, slash-containing patterns delegate to Path.rglob; same contract as the other rglib-family scripts.
- DICT_PATHS: ordered pairs — first the Termux en_US pair under /data/data/com.termux/files/usr/share/hunspell/, then the fa_IR pair under /data/data/com.termux/files/home/.local/share/hunspell/.
- WORD_SPLIT_RE splits on runs of characters outside A-Z and a-z; CAMEL_SPLIT_RE splits between a lowercase letter and a following uppercase letter.
- load_spellchecker(): import hunspell; return hunspell.HunSpell(dic, aff) for the first pair whose dic and aff files both exist; otherwise print a stderr error suggesting installing a hunspell dictionary (example: hunspell-en-us) and sys.exit(1).
- split_words(stem: str) -> list[str]: split on WORD_SPLIT_RE, then each chunk on CAMEL_SPLIT_RE, skipping empty pieces.
- find_misspelled(words, checker) -> list: skip words of length at most 2 or all digits; include a word when not checker.spell(w).
- suggest_fix(stem: str, misspelled_words, checker) -> str: per misspelled word take the first checker.suggest(w) result; all-caps words get an upper-cased suggestion, words starting uppercase get a capitalized one; substitute the first occurrence (re.escape) into the stem.
- scan(root: Path, checker, autofix: bool) -> None: sorted rglob(root, "*") files only; print each affected file's name; with autofix compute the suggested stem, and when it differs rename to new_stem plus the original suffix — an existing target prints "  [skip] target already exists: {name}" to stderr, otherwise "  -> renamed to: {name}". No findings print "No misspelled filenames found.".
- main() -> None. Entry: raise SystemExit(main()).

## CLI contract
argparse: positional path (nargs "?", default "."), the root directory to scan; -a/--autofix (store_true): automatically rename files using best spelling suggestions. A non-directory root prints "Error: {root} is not a directory" to stderr and exits 1.

## Constraints
; from __future__ import annotations. Stdlib: argparse, fnmatch, os, pathlib, re, sys. Third-party: hunspell (HunSpell(dic, aff); spell(word) -> bool; suggest(word) -> list of strings; imported inside load_spellchecker).
"""

from __future__ import annotations
import argparse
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


DICT_PATHS = [
    (
        "/data/data/com.termux/files/usr/share/hunspell/en_US.dic",
        "/data/data/com.termux/files/usr/share/hunspell/en_US.aff",
    ),
    (
        "/data/data/com.termux/files/home/.local/share/hunspell/fa_IR.dic",
        "/data/data/com.termux/files/home/.local/share/hunspell/fa_IR.aff",
    ),
]
WORD_SPLIT_RE = re.compile(r"[^A-Za-z]+")
CAMEL_SPLIT_RE = re.compile(r"(?<=[a-z])(?=[A-Z])")


def load_spellchecker():
    import hunspell

    for dic, aff in DICT_PATHS:
        if Path(dic).exists() and Path(aff).exists():
            return hunspell.HunSpell(dic, aff)
    print(
        "Error: could not find a hunspell dictionary (en_US.dic/.aff). "
        "Install one, e.g.: sudo apt-get install hunspell-en-us",
        file=sys.stderr,
    )
    sys.exit(1)


def split_words(stem: str):
    words = []
    for chunk in WORD_SPLIT_RE.split(stem):
        if not chunk:
            continue
        for sub in CAMEL_SPLIT_RE.split(chunk):
            if sub:
                words.append(sub)
    return words


def find_misspelled(words, checker):
    misspelled = []
    for w in words:
        if len(w) <= 2 or w.isdigit():
            continue
        if not checker.spell(w):
            misspelled.append(w)
    return misspelled


def suggest_fix(stem: str, misspelled_words, checker):
    new_stem = stem
    for w in misspelled_words:
        suggestions = checker.suggest(w)
        if suggestions:
            best = suggestions[0]
            if w.isupper():
                best = best.upper()
            elif w[0].isupper():
                best = best.capitalize()
            new_stem = re.sub(re.escape(w), best, new_stem, count=1)
    return new_stem


def scan(root: Path, checker, autofix: bool):
    found_any = False
    for path in sorted(rglob(root, "*")):
        if not path.is_file():
            continue
        stem = path.stem
        words = split_words(stem)
        misspelled = find_misspelled(words, checker)
        if misspelled:
            found_any = True
            print(f"{path.name}")
            if autofix:
                new_stem = suggest_fix(stem, misspelled, checker)
                if new_stem != stem:
                    new_path = path.with_name(new_stem + path.suffix)
                    if new_path.exists():
                        print(f"  [skip] target already exists: {new_path.name}", file=sys.stderr)
                    else:
                        path.rename(new_path)
                        print(f"  -> renamed to: {new_path.name}")
    if not found_any:
        print("No misspelled filenames found.")


def main():
    parser = argparse.ArgumentParser(description="Detect misspelled words in filenames recursively.")
    parser.add_argument("path", nargs="?", default=".", help="Root directory to scan (default: current directory)")
    parser.add_argument(
        "-a", "--autofix", action="store_true", help="Automatically rename files using best spelling suggestions"
    )
    args = parser.parse_args()
    root = Path(args.path).resolve()
    if not root.is_dir():
        print(f"Error: {root} is not a directory", file=sys.stderr)
        sys.exit(1)
    checker = load_spellchecker()
    scan(root, checker, args.autofix)


if __name__ == "__main__":
    raise SystemExit(main())
