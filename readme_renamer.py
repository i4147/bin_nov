#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement readme_renamer.py, a Termux CLI that renames README files to match their parent directory name.

## Goal
For every README.md and README.rst under the current directory, derive the parent folder's name, strip any trailing version marker from it, and rename the file to "<folder name><original suffix>". Skips, renames, and failures are logged via loguru; work runs in an interpreter pool.

## Interface
Constant: VERSION_SUFFIX is a compiled regex removing a trailing version marker: a hyphen or underscore, an optional v, one or more dot-separated digit groups, and an optional trailing prerelease or build segment starting with a hyphen or plus sign followed by alphanumerics, dots, or hyphens.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks; skips the fixed set of VCS/cache/venv/node_modules/build dirs; slashed patterns delegate to Path.rglob.
- rename_readme(source: Path) -> tuple[Path, Path, str]: returns (source, destination, status).
- main() -> None; entry under the main guard via raise SystemExit(main()).

## Behavior & Invariants
- Statuses: "unchanged" when source and destination are equal; "exists" when the destination exists or is a symlink; "renamed" after a successful Path.rename; or "error: <reason>" when the rename raises OSError.
- When stripping the version marker empties the folder name, fall back to the unstripped name.
- main() requires Python 3.14 or newer: with sys.version_info below (3, 14) it exits with "Error: This script requires Python 3.14 or newer (InterpreterPoolExecutor)." because it uses concurrent.futures.InterpreterPoolExecutor.
- Candidate files come from rglob(Path(), "*") filtered to files named README.md or README.rst, sorted by posix path string; none found logs an info message and stops.
- Renames run with InterpreterPoolExecutor(max_workers=4) via executor.map; results log as info for renamed, warning for exists (destination shown), info for unchanged, and error with the status detail otherwise.

## Constraints
Termux shebang; from __future__ import annotations; stdlib (fnmatch, os, pathlib, re, sys, typing, concurrent.futures imported inside main) plus loguru (logger.info/warning/error with brace formatting).
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING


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


VERSION_SUFFIX: re.Pattern[str] = re.compile(r"[-_]v?\d+(?:\.\d+)+(?:[-+][0-9A-Za-z.-]+)?$")


def rename_readme(source: Path) -> tuple[Path, Path, str]:

    folder_name: str = VERSION_SUFFIX.sub("", source.parent.name)
    if not folder_name:
        folder_name = source.parent.name

    destination: Path = source.parent / f"{folder_name}{source.suffix}"

    if source == destination:
        return source, destination, "unchanged"

    if destination.exists() or destination.is_symlink():
        return source, destination, "exists"

    try:
        source.rename(destination)
        return source, destination, "renamed"
    except OSError as error:
        return source, destination, f"error: {error}"


def main() -> None:

    from concurrent.futures import InterpreterPoolExecutor
    from loguru import logger

    if sys.version_info < (3, 14):
        sys.exit("Error: This script requires Python 3.14 or newer (InterpreterPoolExecutor).")

    files: list[Path] = [
        path for path in rglob(Path(), "*") if path.is_file() and path.name in {"README.md", "README.rst"}
    ]
    files.sort(key=lambda path: path.as_posix())

    if not files:
        logger.info("No README.md or README.rst files found.")
        return

    with InterpreterPoolExecutor(max_workers=4) as executor:
        results: list[tuple[Path, Path, str]] = list(executor.map(rename_readme, files))

    for source, destination, status in results:
        if status == "renamed":
            logger.info("Renamed {} -> {}", source, destination)
        elif status == "exists":
            logger.warning("Skipped {}: destination already exists ({})", source, destination)
        elif status == "unchanged":
            logger.info("Unchanged: {}", source)
        else:
            logger.error("Could not rename {}: {}", source, status)


if __name__ == "__main__":
    raise SystemExit(main())
