#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Recursively remove macOS and Windows junk files and report the freed space.

## Goal
Scan a directory tree (default "."), delete files and directories matching Darwin junk names (.DS_Store, .AppleDouble, .LSOverride, .TemporaryItems, .Spotlight-V100, .Trashes, names starting "._", ".com.apple.*") and Windows junk (*.exe, *.dll, *.sys, *.bat, *.cmd, *.com, *.msi, *.scr, *.lnk, *.pyd, Thumbs.db, desktop.ini, $RECYCLE.BIN), printing "Removing: {path}" per victim, and return a stats dict.

## Interface
- matches_pattern(path: Path, patterns: set) -> bool: a name matches when the pattern starts with "*" and the name ends with the remainder; the pattern "._*" matches any name starting "._"; dotted patterns other than ".DS_Store" match by exact name equality; remaining literals match by equality or by the prefix before any "*".
- walk_directory(root_dir: Path): recursive generator over iterdir, descending into subdirectories; OSError/PermissionError prints "Error accessing {root_dir}: {e}" to stderr.
- process_path(path: Path) -> tuple[str, int]: files are unlinked and report st_size; directories are measured (sum of contained file sizes) then shutil.rmtree'd; errors print "Error deleting {path}: {e}" to stderr and report size 0.
- find_and_remove_files(root_dir: Path | None = None) -> dict: default cwd; a missing root prints "Error: {root} does not exist" to stderr and returns {}; no matches returns {"files_removed": 0, "total_freed_bytes": 0, "total_freed_human": "0 B"}; otherwise returns {"files_removed": count of removals with size above zero, "total_freed_bytes", "total_freed_human": dh.fsz(bytes), "details": [(path, size), ...]}.
- main(): argparse description "Remove Darwin and Windows related files recursively"; positional directory nargs="?" default "."; runs find_and_remove_files without printing the result. Constants DARWIN_PATTERNS, WINDOWS_PATTERNS, ALL_PATTERNS (their union).

## Constraints
Shebang and annotations future import; stdlib: argparse, pathlib, shutil, sys; external dh (fsz: byte count to human-readable string).

## Known Issues
Matched directories are deleted before their also-matching children are visited, so such children report size 0 and do not count as removed.
"""

from __future__ import annotations
import argparse
from pathlib import Path
import shutil
import sys

from dh import fsz


DARWIN_PATTERNS = {
    ".DS_Store",
    ".AppleDouble",
    ".LSOverride",
    ".TemporaryItems",
    ".Spotlight-V100",
    ".Trashes",
    "._*",
    ".com.apple.*",
}
WINDOWS_PATTERNS = {
    "*.exe",
    "*.dll",
    "*.sys",
    "*.bat",
    "*.cmd",
    "*.com",
    "*.msi",
    "*.scr",
    "*.lnk",
    "*.pyd",
    "Thumbs.db",
    "desktop.ini",
    "$RECYCLE.BIN",
}
ALL_PATTERNS = DARWIN_PATTERNS | WINDOWS_PATTERNS


def matches_pattern(path: Path, patterns: set) -> bool:
    name = path.name
    for pattern in patterns:
        if pattern.startswith("*"):
            if name.endswith(pattern[1:]):
                return True
        elif pattern.startswith("._"):
            if name.startswith("._"):
                return True
        elif pattern.startswith(".") and pattern != ".DS_Store":
            if name == pattern or (path.is_dir() and name == pattern):
                return True
        elif name == pattern or path.name.startswith(pattern.split("*")[0]):
            return True
    return False


def walk_directory(root_dir: Path):
    try:
        for entry in root_dir.iterdir():
            yield entry
            if entry.is_dir():
                yield from walk_directory(entry)
    except (OSError, PermissionError) as e:
        print(f"Error accessing {root_dir}: {e}", file=sys.stderr)


def process_path(path: Path) -> tuple[str, int]:
    try:
        if path.is_file():
            size = path.stat().st_size
            path.unlink()
            return (str(path), size)
        elif path.is_dir():
            total_size = 0
            for path in walk_directory(path):
                if path.is_file():
                    total_size += path.stat().st_size

            shutil.rmtree(path)
            return (str(path), total_size)
    except (OSError, PermissionError) as e:
        print(f"Error deleting {path}: {e}", file=sys.stderr)
    return (str(path), 0)


def find_and_remove_files(root_dir: Path | None = None) -> dict:
    if root_dir is None:
        root_dir = Path.cwd()
    else:
        root_dir = Path(root_dir)
    if not root_dir.exists():
        print(f"Error: {root_dir} does not exist", file=sys.stderr)
        return {}
    matching_paths = []
    for path in walk_directory(root_dir):
        if matches_pattern(path, ALL_PATTERNS):
            matching_paths.append(path)
    if not matching_paths:
        return {"files_removed": 0, "total_freed_bytes": 0, "total_freed_human": "0 B"}
    results = []
    for path in matching_paths:
        print(f"Removing: {path}")
        result = process_path(path)
        results.append(result)
    total_freed = sum((size for _, size in results))
    successful = sum((1 for _, size in results if size > 0))
    stats = {
        "files_removed": successful,
        "total_freed_bytes": total_freed,
        "total_freed_human": fsz(total_freed),
        "details": results,
    }
    return stats


def main():

    parser = argparse.ArgumentParser(description="Remove Darwin and Windows related files recursively")
    parser.add_argument("directory", nargs="?", default=".", help="Directory to scan (default: current directory)")
    args = parser.parse_args()
    stats = find_and_remove_files(args.directory)


if __name__ == "__main__":
    raise SystemExit(main())
