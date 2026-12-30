#!/data/data/com.termux/files/usr/bin/env python

"""
Normalize permissions under a directory: dirs 755, files 644 or 755.

Walks the target recursively; directories become 755, files become
644, or 755 when any executable bit is already set.
The target directory itself is included.

"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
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


def normalize_chmod(target_dir: str) -> None:

    root = Path(target_dir)
    if not root.exists():
        print(f"Error: Path '{target_dir}' does not exist.")
        return

    for path in rglob(root, "*"):
        try:
            if path.is_dir():
                path.chmod(0o755)
            elif path.is_file():
                # Keep executable bits if already set, otherwise default to 644
                current_mode = path.stat().st_mode
                if current_mode & 0o111:
                    path.chmod(0o755)
                else:
                    path.chmod(0o644)
        except PermissionError as e:
            print(f"Skipped {path}: {e}")

    # Apply permissions to the root target itself
    if root.is_dir():
        root.chmod(0o755)
    elif root.is_file():
        root.chmod(0o644)
    print(f"Permissions normalized for: {target_dir}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python normalize_mods.py <path_to_mods_folder>")
        sys.exit(1)
    normalize_chmod(sys.argv[1])
