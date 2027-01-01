#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a wheel janitor: recursively find .whl files whose archives contain no Python modules or extensions and move them into an empty_wheels folder.

## Interface
- rglob(root, pattern="*", skip_dirs=None): standard scandir recursive matcher (fnmatchcase patterns, never follows symlinks, skips _RGLIB_SKIP_DIRS, ignores unreadable dirs, slash patterns delegate to pathlib rglob).
- is_empty_wheel(whl_path: Path) -> bool | None: open as zip (zipfile may be imported locally); the wheel is empty when no member name ends with .py, .so or .pyi case-insensitively; any such member makes it non-empty. zipfile.BadZipFile prints "Warning: <path> is not a valid ZIP file. Skipping." and returns False.
- main() -> None.

## Behavior & Invariants
Scan rglob(cwd, "*.whl") keeping only regular files; collect those where is_empty_wheel is truthy. When any are found: print a leading blank line then "Found <n> empty wheel(s).", create ./empty_wheels with exist_ok=True, and for each print its path relative to the cwd and rename it to empty_wheels/<name>. When none are found print "No empty wheels found." and create nothing.

## Constraints
; from __future__ import annotations; stdlib only: fnmatch, os, pathlib, zipfile.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path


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


def is_empty_wheel(whl_path: Path) -> bool | None:
    import zipfile

    try:
        with zipfile.ZipFile(whl_path, "r") as zf:
            for name in zf.namelist():
                if name.lower().endswith((".py", ".so", ".pyi")):
                    return False
    except zipfile.BadZipFile:
        print(f"Warning: {whl_path} is not a valid ZIP file. Skipping.")
        return False
    return True


def main() -> None:
    empty_wheels = []
    cwd = Path.cwd()
    target = cwd / "empty_wheels"
    for whl in rglob(cwd, "*.whl"):
        if whl.is_file():
            is_empty = is_empty_wheel(whl)
            if is_empty:
                empty_wheels.append(whl)
    if empty_wheels:
        print(f"\nFound {len(empty_wheels)} empty wheel(s).")
        target.mkdir(exist_ok=True)
        for k in empty_wheels:
            print(k.relative_to(cwd))
            new_path = target / k.name
            k.rename(new_path)
    else:
        print("No empty wheels found.")


if __name__ == "__main__":
    raise SystemExit(main())
