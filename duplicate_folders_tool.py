#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a duplicate-folder finder whose find subcommand groups folders under a root by content or structure signature, with parallel workers, nested-group pruning and optional JSON export.

## Goal
Termux tree-analysis tool: every non-junk directory under a root (the root included) gets a signature built from relative file names plus per-file content hashes in content mode, or file names only in structure mode; folders sharing a signature are reported as groups.

## Interface
Constants: _RGLIB_SKIP_DIRS (skip-name set); CHUNK_SIZE 1048576 (1 MiB).

- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: the shared scandir-based recursive walk (symlinks skipped, skip dirs pruned, unreadable dirs ignored).
- file_digest(path: Path) -> str: streaming content hash in CHUNK_SIZE chunks; xxhash.xxh64 when available, otherwise hashlib.blake2b with digest_size 8; an unreadable file returns the literal string "unreadable".
- folder_files(folder: Path) -> list[Path]: all files under the folder, sorted, dropping any path whose parts intersect dh.SKIP_DIRS.
- folder_signature(job: tuple[Path, str]) -> tuple[Path, str]: builds one line per file (the relative path in structure mode, "rel:content-digest" in content mode) and returns (folder, hashlib.blake2b hexdigest of the newline-joined lines with digest_size 16); a folder with no files signs as the literal string "empty".
- all_folders(root: Path) -> list[Path]: the root plus every directory whose parts avoid SKIP_DIRS, deduplicated and sorted.
- is_nested_pair(a: Path, b: Path) -> bool: True when one path is an ancestor of the other.
- prune_nested_groups(groups: dict[str, list[Path]]) -> dict[str, list[Path]]: per group keep only its top-most folders (those not contained in any other duplicate folder anywhere); groups left with a single folder are dropped entirely.
- cmd_find(args: argparse.Namespace) -> int; build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int (dispatches to the stored handler). Guard: raise SystemExit(main()).
- Parser: subparsers required (dest "command"); subcommand find ("Scan a tree for duplicate folders"). root (nargs "?", type Path, default Path.cwd()). -m/--mode choices content|structure, default content. -s/--structure store_const const "structure" dest "mode" (shortcut for --mode structure). -p/--prune-nested store_true. -j/--workers int default MAX_WORKERS (8, from dh). -o/--output Path default None.

## Behavior & Invariants
The root is resolved; not a directory prints "Error: not a directory: <p>" on stderr and exits 1. Signatures are computed with ProcessPoolExecutor(max_workers=max(1, workers)) over (folder, mode) jobs; "empty" signatures never form groups; single-folder groups are dropped; the remaining group paths are sorted; -p prunes nested groups before reporting. No groups prints "No duplicate folders found." and exits 0. The report prints "Duplicate folder groups (<mode>): N", then per group "Group <digest>:" with "  - <path>" lines. With -o, JSON {digest: [paths]} is written through dh.atomic_write (indent 2, trailing newline) and "Wrote <path>" is printed. Exit 0.

## Known Issues
The original imported xxhash outside its try block, so the documented stdlib blake2b fallback never engaged when xxhash was absent and the tool crashed with ImportError; the fixed behavior performs the xxhash import inside the guarded block and falls back to hashlib.blake2b(digest_size=8).

## Constraints
; from __future__ import annotations. Stdlib: argparse, collections, collections.abc, fnmatch, hashlib, json, os, pathlib, sys, typing, concurrent.futures (ProcessPoolExecutor). Third-party: dh (MAX_WORKERS int default 8; SKIP_DIRS set of directory names; atomic_write(path, text, encoding=...) temp-then-replace writer); xxhash (optional; xxh64 streaming hasher).
"""

from __future__ import annotations
import argparse
from collections import defaultdict
from collections.abc import Sequence
from fnmatch import fnmatchcase
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import TYPE_CHECKING

from dh import MAX_WORKERS, SKIP_DIRS, atomic_write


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


CHUNK_SIZE: int = 1 << 20


def file_digest(path: Path) -> str:
    """Return a content hash of one file (xxhash if available)."""

    import xxhash

    try:
        hasher = xxhash.xxh64()
    except ImportError:
        hasher = hashlib.blake2b(digest_size=8)
    try:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(CHUNK_SIZE), b""):
                hasher.update(chunk)
    except OSError:
        return "unreadable"
    return str(hasher.hexdigest())


def folder_files(folder: Path) -> list[Path]:
    """Return all files inside *folder* (sorted), skipping junk dirs."""

    files: list[Path] = []
    for path in sorted(rglob(folder, "*")):
        if path.is_file() and not SKIP_DIRS.intersection(path.parts):
            files.append(path)
    return files


def folder_signature(job: tuple[Path, str]) -> tuple[Path, str]:
    """Return (folder, signature) for content or structure mode."""

    folder, mode = job
    lines: list[str] = []
    for path in folder_files(folder):
        rel: str = str(path.relative_to(folder))
        lines.append(rel if mode == "structure" else f"{rel}:{file_digest(path)}")
    digest: str = hashlib.blake2b("\n".join(lines).encode(), digest_size=16).hexdigest()
    return folder, digest if lines else "empty"


def all_folders(root: Path) -> list[Path]:
    """Return every non-junk directory under *root* (including *root*)."""

    folders: list[Path] = [root]
    for path in rglob(root, "*"):
        if path.is_dir() and not SKIP_DIRS.intersection(path.parts):
            folders.append(path)
    return sorted(set(folders))


def is_nested_pair(a: Path, b: Path) -> bool:
    """Return True if one folder contains the other."""
    return a in b.parents or b in a.parents


def prune_nested_groups(groups: dict[str, list[Path]]) -> dict[str, list[Path]]:
    """Drop groups whose folders are all nested inside another group."""

    kept: dict[str, list[Path]] = {}
    all_dupes: list[Path] = [p for paths in groups.values() for p in paths]
    for digest, paths in groups.items():
        outer: list[Path] = [p for p in paths if not any(other != p and other in p.parents for other in all_dupes)]
        if len(outer) > 1:
            kept[digest] = outer
    return kept


def cmd_find(args: argparse.Namespace) -> int:
    """Run the ``find`` subcommand."""

    from concurrent.futures import ProcessPoolExecutor

    root: Path = args.root.resolve()
    if not root.is_dir():
        print(f"Error: not a directory: {root}", file=sys.stderr)
        return 1
    folders: list[Path] = all_folders(root)
    jobs: list[tuple[Path, str]] = [(folder, args.mode) for folder in folders]
    by_digest: dict[str, list[Path]] = defaultdict(list)
    with ProcessPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for folder, digest in pool.map(folder_signature, jobs):
            if digest != "empty":
                by_digest[digest].append(folder)
    groups: dict[str, list[Path]] = {d: sorted(ps) for d, ps in by_digest.items() if len(ps) > 1}
    if args.prune_nested:
        groups = prune_nested_groups(groups)
    if not groups:
        print("No duplicate folders found.")
        return 0
    print(f"Duplicate folder groups ({args.mode}): {len(groups)}")
    for digest, paths in sorted(groups.items()):
        print(f"\nGroup {digest}:")
        for path in paths:
            print(f"  - {path}")
    if args.output is not None:
        payload: dict[str, list[str]] = {d: [str(p) for p in ps] for d, ps in groups.items()}
        atomic_write(args.output, json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"\nWrote {args.output}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="Find duplicate folders by content or structure.")
    sub = parser.add_subparsers(dest="command", required=True)
    find = sub.add_parser("find", help="Scan a tree for duplicate folders")
    find.add_argument("root", nargs="?", type=Path, default=Path.cwd(), help="Root dir (default: .)")
    find.add_argument(
        "-m",
        "--mode",
        choices=("content", "structure"),
        default="content",
        help="content: names+hashes; structure: names only (default: content)",
    )
    find.add_argument(
        "-s", "--structure", action="store_const", const="structure", dest="mode", help="Shortcut for --mode structure"
    )
    find.add_argument(
        "-p", "--prune-nested", action="store_true", help="Hide duplicate groups nested inside other duplicates"
    )
    find.add_argument("-j", "--workers", type=int, default=MAX_WORKERS, help="Workers (default: 8)")
    find.add_argument("-o", "--output", type=Path, default=None, help="Also write groups as JSON")
    find.set_defaults(handler=cmd_find)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
