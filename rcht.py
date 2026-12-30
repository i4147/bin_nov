#!/data/data/com.termux/files/usr/bin/env python

"""
Print a random cheatsheet from ~/.cheats, rendered as Markdown.

Picks a random file from the ~/.cheats tree and renders it to the
terminal with rich; exits with an error when the directory or its
files are missing.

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
