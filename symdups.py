#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a reversible duplicate-file deduplicator that hashes files with xxHash64, replaces duplicates with symlinks to the shortest-named copy, records an undo journal, and can reverse the operation.

## Goal
Scan a directory tree for duplicate files (same size first, then same xxh64 digest), keep one per group, replace the rest with absolute symlinks to the keeper, save a JSON backup journal that enables --reverse to restore real files, and report space saved. --dry-run previews without changes.

## Interface
Constants: BACKUP_FILE = ".symlink_backup.json"; MIN_FILE_SIZE = 1. rglob plus _RGLIB_SKIP_DIRS: standard scandir-based recursive fnmatch walk (symlinks skipped, standard prune set, OSError silent).
Functions:
- calculate_file_hash(path, chunk_size=32768) -> str | None — xxh64 over 32 KiB chunks; non-files give None; OSError prints "[ERROR] Reading {path}: {e}" and returns None.
- find_duplicates(directory: str = ".") — returns a dict mapping hash to the list of paths sharing it, only for groups with more than one entry.
- choose_keeper(files) — min by (length of the stringified path, path).
- create_symlinks(duplicates, dry_run: bool = False) -> int
- reverse_symlinks(backup_file: str = BACKUP_FILE) -> bool
- main() -> None
CLI: positional directory (nargs "?", default "."); --dry-run (store_true); --reverse (store_true); --backup-file default BACKUP_FILE.

## Behavior & Invariants
- find_duplicates prints "[INFO] Scanning directory: {resolved}"; collects regular non-symlink files, skipping anything with .git in its parts and sizes below MIN_FILE_SIZE (the latter counted as skipped); groups by size; hashes only size-groups holding more than one file; returns hash groups larger than one.
- create_symlinks: per group pick the keeper and print "  Symlinking: {dup} -> {keeper_abs}" for every non-keeper. Dry run prints "  [DRY RUN] Would replace {dup} with symlink to {keeper}" and still counts the symlink and its size; otherwise append {"symlink", "target", "original_existed": True, "size"} to the journal, unlink the duplicate, create a symlink to the resolved keeper, count it and accumulate saved bytes; OSError prints "  [ERROR] {e}". When not a dry run and at least one symlink was made, write the journal {"timestamp": UTC ISO timestamp, "operations": [...]} with indent 2 to BACKUP_FILE and print "[INFO] Backup data saved to {file}". Always print "  Space saved: {mb:.2f} MB" (bytes divided by 1048576); dry run adds "[DRY RUN] No changes were made". Returns the symlink count (dry runs included).
- reverse_symlinks: missing backup prints "[ERROR] Backup file {f} not found!" and returns False. For each operation skip entries that are no longer symlinks or whose target has vanished; otherwise unlink the symlink and shutil.copy2 the target back over that path (OSError reported with "[ERROR] Restoring {path}: {e}"). Afterwards rename the journal to "{file}.restored.{YYYYmmdd_HHMMSS UTC}" and print "[INFO] Backup file renamed to: {name}"; return True.
- main: with --reverse call reverse_symlinks(args.backup_file); otherwise find_duplicates; no duplicates prints a "[INFO] No duplicates found!" line; otherwise print the group count, the total number of duplicate files, a dry-run banner when applicable, then create_symlinks.

## Constraints
Shebang; from __future__ import annotations; stdlib argparse, collections, datetime, fnmatch, json, os, pathlib, shutil; third-party xxhash (xxh64, imported lazily in calculate_file_hash).

## Known Issues
find_duplicates ignores its directory argument when walking and scans the process CWD instead. The intended behavior is to walk the directory given on the command line (or "." by default); the reimplemented version must do that.
"""

from __future__ import annotations
import argparse
from collections import defaultdict
from datetime import UTC, datetime
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import shutil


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


BACKUP_FILE = ".symlink_backup.json"
MIN_FILE_SIZE = 1


def calculate_file_hash(path, chunk_size=32768) -> str | None:
    from xxhash import xxh64

    if not path.is_file():
        return None
    hasher = xxh64()
    try:
        with Path(path).open("rb") as f:
            while chunk := f.read(chunk_size):
                hasher.update(chunk)
        return hasher.hexdigest()
    except OSError as e:
        print(f"[ERROR] Reading {path}: {e}")
        return None


def find_duplicates(directory: str = "."):
    print(f"[INFO] Scanning directory: {Path(directory).resolve()}")
    size_map = defaultdict(list)
    file_count = 0
    skipped_count = 0
    cwd = Path.cwd()
    for path in rglob(cwd, "*"):
        if path.is_symlink() or path.is_dir():
            continue
        if ".git" in path.parts:
            continue
        size = path.stat().st_size
        if size < MIN_FILE_SIZE:
            skipped_count += 1
            continue
        size_map[size].append(path)
        file_count += 1
    hash_map = defaultdict(list)
    potential_duplicates = [paths for paths in size_map.values() if len(paths) > 1]
    for paths in potential_duplicates:
        for path in paths:
            file_hash = calculate_file_hash(path)
            if file_hash:
                hash_map[file_hash].append(path)
    return {h: paths for h, paths in hash_map.items() if len(paths) > 1}


def choose_keeper(files):
    return min(files, key=lambda f: (len(str(f)), f))


def create_symlinks(duplicates, dry_run=False) -> int:
    backup_data = {"timestamp": datetime.now(tz=UTC).isoformat(), "operations": []}
    total_saved = 0
    symlink_count = 0
    for files in duplicates.values():
        keeper = choose_keeper(files)
        keeper_abs = Path(keeper).resolve()
        for duplicate in files:
            if duplicate == keeper:
                continue
            duplicate_abs = Path(duplicate).resolve()
            get_size = Path(duplicate).stat().st_size
            print(f"  Symlinking: {duplicate} -> {keeper_abs}")
            if not dry_run:
                backup_data["operations"].append({
                    "symlink": str(duplicate_abs),
                    "target": str(keeper_abs),
                    "original_existed": True,
                    "size": get_size,
                })
                try:
                    Path(duplicate).unlink()
                    Path(duplicate_abs).symlink_to(keeper_abs)
                    symlink_count += 1
                    total_saved += get_size
                except OSError as e:
                    print(f"  [ERROR] {e}")
            else:
                print(f"  [DRY RUN] Would replace {duplicate} with symlink to {keeper}")
                symlink_count += 1
                total_saved += get_size
    if not dry_run and symlink_count > 0:
        with Path(BACKUP_FILE).open("w", encoding="utf-8") as f:
            json.dump(backup_data, f, indent=2)
        print(f"\n[INFO] Backup data saved to {BACKUP_FILE}")
    print(f"  Space saved: {total_saved / (1024 * 1024):.2f} MB")
    if dry_run:
        print("[DRY RUN] No changes were made")
    return symlink_count


def reverse_symlinks(backup_file: str = BACKUP_FILE) -> bool:
    if not Path(backup_file).exists():
        print(f"[ERROR] Backup file {backup_file} not found!")
        return False
    with Path(backup_file).open(encoding="utf-8") as f:
        backup_data = json.load(f)
    restored_count = 0
    for op in backup_data["operations"]:
        symlink_path = op["symlink"]
        target_path = op["target"]
        if not Path(symlink_path).is_symlink():
            continue
        if not Path(target_path).exists():
            continue
        try:
            Path(symlink_path).unlink()

            shutil.copy2(target_path, symlink_path)
            restored_count += 1
        except OSError as e:
            print(f"[ERROR] Restoring {symlink_path}: {e}")
    backup_renamed = f"{backup_file}.restored.{datetime.now(tz=UTC).strftime('%Y%m%d_%H%M%S')}"
    Path(backup_file).rename(backup_renamed)
    print(f"[INFO] Backup file renamed to: {backup_renamed}")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Find duplicate files and replace with symlinks (reversible)")
    parser.add_argument("directory", nargs="?", default=".", help="Directory to scan (default: current directory)")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be done without making changes")
    parser.add_argument("--reverse", action="store_true", help="Reverse previous symlinking operation")
    parser.add_argument("--backup-file", default=BACKUP_FILE, help=f"Backup file path (default: {BACKUP_FILE})")
    args = parser.parse_args()
    if args.reverse:
        reverse_symlinks(args.backup_file)
    else:
        duplicates = find_duplicates(args.directory)
        if not duplicates:
            print("\n[INFO] No duplicates found!")
            return
        print(f"\n[INFO] Found {len(duplicates)} groups of duplicates")
        print(f"[INFO] Total duplicate files: {sum(len(files) - 1 for files in duplicates.values())}")
        if args.dry_run:
            print("\n[INFO] [DRY RUN MODE - No changes will be made]")
        create_symlinks(duplicates, dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
