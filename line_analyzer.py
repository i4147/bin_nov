#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Analyze Python files under a directory for line-level duplication.

## Goal
Discover every *.py file below a directory, strip boilerplate lines, and evaluate duplication against three thresholds; the visible contract is discovery, validation and progress reporting, with the analysis returning a dict of findings.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: the common scandir-based matcher (symlinks skipped, standard heavy-dir skip set pruned, unreadable dirs silent, slashed patterns delegate to Path.rglob).
- get_python_files(directory: Path) -> list[Path]: sorted rglob "*.py".
- read_lines(path: Path) -> list[str]: utf-8 read with trailing newlines stripped; any failure prints "Warning: Could not read {path}: {e}" to stderr and returns [].
- is_skip_line(line: str) -> bool: True for blank lines, shebang lines, and lines starting "import " or "from ".
- get_clean_lines(lines: list[str]) -> set[str]: the non-skipped lines as a set.
- analyze_files(files: list[Path], threshold: float, low_var_limit: int, freq_limit: int) -> dict: must return a dict of duplication findings built from per-file clean-line sets: files whose share of lines duplicated across files exceeds threshold (a 0..1 fraction), files with fewer than low_var_limit distinct lines, and lines appearing in more than freq_limit files.
- main().

## CLI contract
description "Analyze Python files for duplication."; -t/--threshold float default 85; -l/--low-variance int default 20; -f/--frequency int default 100; positional path nargs="?" default ".". Path not a directory → stderr "Error: {path} is not a directory", exit 1. No files → stderr "No Python files found.", exit 1. Otherwise stderr "Found {n} Python files. Analyzing..." then analyze_files(files, threshold=args.threshold/100, low_var_limit=args.low_variance, freq_limit=args.frequency).

## Constraints
Shebang and annotations future import; stdlib only: argparse, fnmatch, os, pathlib, sys.

## Known Issues
The source analyze_files body is an unimplemented stub returning None and main discards the result; implement the dict-returning analysis described above.
"""

from __future__ import annotations
import argparse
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


def get_python_files(directory: Path) -> list[Path]:
    return sorted(rglob(directory, "*.py"))


def read_lines(path: Path) -> list[str]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return [line.rstrip("\n") for line in f]
    except Exception as e:
        print(f"Warning: Could not read {path}: {e}", file=sys.stderr)
        return []


def is_skip_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped or stripped.startswith("#!"):
        return True
    return bool(stripped.startswith(("import ", "from ")))


def get_clean_lines(lines: list[str]) -> set[str]:
    return {line for line in lines if not is_skip_line(line)}


def analyze_files(files: list[Path], threshold: float, low_var_limit: int, freq_limit: int) -> dict:
    pass


def main():

    parser = argparse.ArgumentParser(description="Analyze Python files for duplication.")
    parser.add_argument("-t", "--threshold", type=float, default=85, help="Threshold % for common lines (default: 85)")
    parser.add_argument("-l", "--low-variance", type=int, default=20, help="Limit for low-variance files (default: 20)")
    parser.add_argument(
        "-f", "--frequency", type=int, default=100, help="Frequency limit for repeated lines (default: 100)"
    )
    parser.add_argument("path", nargs="?", default=".", help="Directory to analyze (default: current directory)")
    args = parser.parse_args()
    path = Path(args.path)
    if not path.is_dir():
        print(f"Error: {path} is not a directory", file=sys.stderr)
        sys.exit(1)
    files = get_python_files(path)
    if not files:
        print("No Python files found.", file=sys.stderr)
        sys.exit(1)
    print(f"Found {len(files)} Python files. Analyzing...", file=sys.stderr)
    results = analyze_files(
        files, threshold=args.threshold / 100, low_var_limit=args.low_variance, freq_limit=args.frequency
    )


if __name__ == "__main__":
    raise SystemExit(main())
