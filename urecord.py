#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a maintenance CLI that strips .pyc, direct_url.json, INSTALLER and LICENSE rows from every RECORD file found inside the interpreter's site-packages directories.

## Goal
On Termux, walk site-packages trees (auto-detected or user-supplied), find dist-info RECORD files, rewrite each one without junk rows, and print per-file and summary counts.

## Interface
- _RGLIB_SKIP_DIRS: constant set of pruned directory names: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive walker matching the fnmatch pattern; never follows symlinks (symlinked entries are neither descended into nor returned); prunes skip_dirs; unreadable directories contribute nothing; patterns containing a slash delegate to Path.rglob.
- find_site_packages() -> list[str]: site.getsitepackages() minus None entries; when that is empty, the user site dir if it exists.
- update_record_file(record_path: Path) -> bool: True when the file was rewritten.
- scan_and_update(site_packages_dirs) -> tuple[int, int]: (RECORD files found, RECORD files updated).
- main() -> None.
CLI: description "Remove .pyc and direct_url.json references from RECORD files in site-packages"; --site-dir/-s (append): scan these dirs instead of auto-detection; --verbose/-v (store_true): more detailed output. No dirs resolvable: "Error: Could not find site-packages directory" on stderr and exit 1.

## Behavior & Invariants
- RECORD rows come from csv.reader; a row is dropped when blank, when its first field ends with .pyc, equals direct_url.json or INSTALLER, or starts with LICENSE.
- Rewrite with csv.writer (file opened with newline="") only when rows were removed, printing "  Updated: {path} (removed {n} entries)" and returning True; unchanged files return False silently. Any exception prints "  Error processing {path}: {e}" to stderr and returns False.
- scan_and_update prints "Directory does not exist: {dir}" for missing dirs and a "Scanning: {dir}" header per dir; every file named RECORD found by rglob is processed.
- main prints the Python version and the site dirs, then a summary block separated by 40 dashes: "Summary:", "  Total RECORD files found: {n}", "  Files that would be/are updated: {n}".

## Known Issues
- --verbose was accepted but had no effect; fixed behavior prints the removed entries of each updated RECORD when set.
- The found-RECORD counter was never incremented, so the summary always reported 0; fixed behavior counts every RECORD file seen.

## Constraints
 stdlib only: argparse, csv, fnmatch.fnmatchcase, os, pathlib, site, sys.
- Entry: raise SystemExit(main()).
"""

from __future__ import annotations
import argparse
import csv
from fnmatch import fnmatchcase
import os
from pathlib import Path
import site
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


def find_site_packages() -> list[str]:

    site_packages = site.getsitepackages()
    valid_paths = [p for p in site_packages if p is not None]
    if not valid_paths:
        user_site = site.getusersitepackages()
        if user_site and Path(user_site).exists():
            valid_paths = [user_site]
    return valid_paths


def update_record_file(record_path: Path) -> bool:
    try:
        with record_path.open(encoding="utf-8") as f:
            lines = list(csv.reader(f))
        original_count = len(lines)
        filtered_lines = []
        for row in lines:
            if not row:
                continue
            path = row[0] if row else ""
            if path.endswith(".pyc") or path in {"direct_url.json", "INSTALLER"} or path.startswith("LICENSE"):
                continue
            filtered_lines.append(row)
        if len(filtered_lines) == original_count:
            return False
        with record_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerows(filtered_lines)
        print(f"  Updated: {record_path} (removed {original_count - len(filtered_lines)} entries)")
        return True
    except Exception as e:
        print(f"  Error processing {record_path}: {e}", file=sys.stderr)
        return False


def scan_and_update(site_packages_dirs) -> tuple[int, int]:
    total_updated = 0
    total_files = 0
    for site_dir in site_packages_dirs:
        if not Path(site_dir).exists():
            print(f"Directory does not exist: {site_dir}")
            continue
        print(f"\nScanning: {site_dir}")
        for path in rglob(Path(site_dir), "*"):
            if path.name == "RECORD" and update_record_file(path):
                total_updated += 1
    return total_files, total_updated


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Remove .pyc and direct_url.json references from RECORD files in site-packages"
    )
    parser.add_argument(
        "--site-dir",
        "-s",
        action="append",
        help="Specific site-packages directory to scan (can be used multiple times)",
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="Print more detailed information")
    args = parser.parse_args()
    site_dirs = args.site_dir or find_site_packages()
    if not site_dirs:
        print("Error: Could not find site-packages directory", file=sys.stderr)
        sys.exit(1)
    print(f"Python version: {sys.version}")
    print(f"Site packages directories: {', '.join(site_dirs)}")
    total_files, total_updated = scan_and_update(site_dirs)
    print(f"\n{'=' * 40}")
    print("Summary:")
    print(f"  Total RECORD files found: {total_files}")
    print(f"  Files that would be/are updated: {total_updated}")


if __name__ == "__main__":
    raise SystemExit(main())
