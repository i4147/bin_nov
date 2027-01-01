#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement update_abi.py, a Termux CLI tool that rewrites the Python ABI tag in setup.py files below the current directory to match the running CPython.

## Goal
Derive the target ABI tag (cp3 plus the interpreter's minor version) and update every setup.py occurrence of a python abi="cp3N" build option that pins a different version, writing files atomically and reporting each touched file. No arguments; operates on the current working directory.

## Interface
- rglob(root, pattern="*", skip_dirs=None): recursive fnmatch matcher built on os.scandir; returns a list of Path; never follows or returns symlinks; silently ignores unreadable directories (OSError); does not descend into names in the skip-dir set (default _RGLIB_SKIP_DIRS: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); entries inside skipped dirs still match if their name fits the pattern; patterns containing a slash delegate to pathlib root.rglob(pattern).
- update_setup_files() -> None: performs the whole pass. Entry under the main guard simply calls it (no exit code).

## Behavior and Invariants
target tag = "cp3" followed by sys.version_info.minor. The search pattern matches a python, abi = "cp3N" fragment with flexible whitespace around the equals sign and inside the quotes, capturing the prefix and closing quote so only the digits are replaced. For each rglob(cwd, "setup.py") match: read as utf-8; when the pattern is present substitute the target tag; when the result differs from the original, write it with dh.atomic_write (accepting an encoding keyword) and print a check-mark line "Updated: {path relative to cwd}", counting it. Any exception while reading or writing one file prints a cross-mark "Error processing {path}: {error}" and processing continues with the remaining files. Finally print a blank line followed by "Finished! Updated {n} file(s) to match Python version '{tag}'.". Files whose ABI already matches are counted as untouched.

## Constraints
; from __future__ import annotations. Stdlib: fnmatch (fnmatchcase), os, pathlib, re, sys. External dh: atomic_write(path, text, encoding=...) writes a file atomically.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys

from dh import atomic_write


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


def update_setup_files() -> None:

    target_cp = f"cp3{sys.version_info.minor}"
    pattern = re.compile(r'(python,\s*abi\s*=\s*")cp3\d+(")')
    current_dir = Path.cwd()
    updated_files = 0
    for setup_file in rglob(current_dir, "setup.py"):
        try:
            content = setup_file.read_text(encoding="utf-8")
            if pattern.search(content):
                new_content = pattern.sub(rf"\g<1>{target_cp}\2", content)
                if new_content != content:
                    atomic_write(setup_file, new_content, encoding="utf-8")
                    print(f"✓ Updated: {setup_file.relative_to(current_dir)}")
                    updated_files += 1
        except Exception as e:
            print(f"❌ Error processing {setup_file}: {e}")
    print(f"\nFinished! Updated {updated_files} file(s) to match Python version '{target_cp}'.")


if __name__ == "__main__":
    update_setup_files()
