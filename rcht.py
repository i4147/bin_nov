#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement rcht.py, a Termux CLI tool that prints a random cheatsheet from the ~/.cheats tree, rendered either as rich Markdown or with rainbow coloring.

## Goal
Pick one random file from the ~/.cheats directory tree, read it, and display it: with probability one half render it as Markdown via rich, otherwise print it through dh's rainbow effect. Missing directory, no files, or unreadable file each print an error to stderr and exit 1. No arguments.

## Interface
- rglob(root, pattern="*", skip_dirs=None): recursive fnmatch matcher built on os.scandir; returns a list of Path; never follows or returns symlinks; silently ignores unreadable directories (OSError); does not descend into names in the skip-dir set (default _RGLIB_SKIP_DIRS: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); entries inside skipped dirs still match if their name fits the pattern; patterns containing a slash delegate to pathlib root.rglob(pattern).
- select_random_cheat() -> str: returns the stripped utf-8 text of a random cheat file; on the error paths above it prints to stderr and calls sys.exit(1).
- rich_print(content: str) -> None: lazily imports rich Console and Markdown, prints Markdown(content, code_theme="monokai") on a fresh Console.
- rainbow_cheat(text: str) -> None: delegates to dh.rainbow(text), which prints the text with cycling colors.
- Entry under the main guard: draw choosen = randbelow(10000) from secrets, get the text, and choose renderer by choosen % 2 (odd means rich Markdown, even means rainbow).

## Behavior and Invariants
The cheatsheet directory is Path("~/.cheats").expanduser(); it must exist and be a directory, else error "The directory '{path}' does not exist." and exit 1. Candidate files are all rglob matches that are regular files; an empty list errors "No cheat files found in '{dir}'." and exits 1. Selection uses random.choice over that list. Read errors of any kind print "Error reading '{path}': {error}" and exit 1. The displayed text is the file content with surrounding whitespace stripped.

## Constraints
; from __future__ import annotations. Stdlib: fnmatch (fnmatchcase), os, pathlib, random, secrets (randbelow), sys. External dh: rainbow(text). Third-party rich, imported lazily inside rich_print (Console, Markdown).
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import random
from secrets import randbelow
import sys

from dh import rainbow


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


def select_random_cheat() -> str:

    cheat_dir = Path("~/.cheats").expanduser()

    if not cheat_dir.exists() or not cheat_dir.is_dir():
        print(f"Error: The directory '{cheat_dir}' does not exist.", file=sys.stderr)
        sys.exit(1)

    cheat_files = [f for f in rglob(cheat_dir, "*") if f.is_file()]

    if not cheat_files:
        print(f"Error: No cheat files found in '{cheat_dir}'.", file=sys.stderr)
        sys.exit(1)

    selected_cheat = random.choice(cheat_files)

    try:
        return selected_cheat.read_text(encoding="utf-8").strip()
    except Exception as e:
        print(f"Error reading '{selected_cheat}': {e}", file=sys.stderr)
        sys.exit(1)


def rich_print(content: str) -> None:

    from rich.console import Console
    from rich.markdown import Markdown

    console = Console()
    console.print(Markdown(content, code_theme="monokai"))


def rainbow_cheat(text: str) -> None:

    rainbow(text)


if __name__ == "__main__":
    choosen = randbelow(10_000)
    txt = select_random_cheat()
    if choosen % 2:
        rich_print(txt)
    else:
        rainbow_cheat(txt)
