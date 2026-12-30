#!/data/data/com.termux/files/usr/bin/env python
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
