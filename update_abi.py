#!/data/data/com.termux/files/usr/bin/env python

"""
Point the abi of the setup.py files below the current directory at the running CPython. Derives cp3N from the interpreter version, rewrites the Cython/python abi= entries that use another version and reports the touched files.

Usage:
    update_abi

Examples:
    $ update_abi Runs as a script (python update_abi.py) in the directory it should act on; the module can also be imported.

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
