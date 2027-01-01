#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a multi-command CLI tool that lists and acts on files by size: the N largest files in a tree, files above a threshold, groups of same-sized files, top-level entries with recursive sizes (optionally as JSON), and copying the largest file out of a directory.

## Goal
Consolidate several size-oriented one-off scripts into one argparse tool with subcommands, built for Termux: quick "what is eating my storage" analysis over large trees without loading everything into memory (heap-based top-N), threshold searches, size-collision previews for deduplication, per-entry recursive sizes, and a rescue command that copies the single biggest file out of a cache directory. Every command exits 0 on success; copy-largest exits 1 when the source has no files.

## Interface
Constants: _RGLIB_SKIP_DIRS (skip set: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); DEFAULT_THRESHOLD = 1048576; TELEGRAM_CACHE = Path("/sdcard/Android/data/org.telegram.messenger/cache"); UNITS = ("B", "KB", "MB", "GB", "TB", "PB").

- rglob(root, pattern="*", skip_dirs=None): recursive os.scandir walk collecting fnmatches below root, never following symlinks, pruning skip_dirs names (defaults to _RGLIB_SKIP_DIRS), silently skipping unreadable directories; slashed patterns delegate to Path.rglob; returns list[Path].
- iter_files(root: Path) -> list[tuple[Path, int]]: (path, size) for every regular file under root, excluding anything with .git in its path parts, symlinks, and non-files; stat failures are skipped.
- cmd_largest(args: argparse.Namespace) -> int; cmd_above, cmd_similar, cmd_entries likewise; random_name(length: int = 6) -> str: random lowercase stem drawn from the secrets-backed ascii_lowercase; cmd_copy_largest(args) -> int.
- build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int, which parses argv (None means sys.argv) and returns the handler's return value.

dh contracts used: fsz(size_bytes: int) -> str human-readable size for display; gsz(path: Path) -> int recursive on-disk size of a file or directory tree; atomic_write(path: Path, text: str, encoding="utf-8") -> writes text via temp file plus rename.

CLI: subparsers with dest "command", required=True.
- largest: root positional (nargs "?", type Path, default Path.cwd()); -n/--number (int, default 11) how many.
- above: root positional (nargs "?", Path, default cwd); -m/--mb (float, default None) threshold in MiB; -b/--bytes (int, default DEFAULT_THRESHOLD) threshold in bytes.
- similar: root positional (nargs "?", Path, default cwd); -M/--min-bytes (int, default 1) ignore files below this size.
- entries: root positional (nargs "?", Path, default cwd); -a/--ascending (store_true) smallest first; -j/--json (nargs "?", const Path("-"), type Path, default None, metavar FILE) also write JSON.
- copy-largest: source positional (nargs "?", Path, default TELEGRAM_CACHE); -o/--dest (Path, default None) destination file.
Each subparser sets a handler default pointing at its cmd_ function.

## Behavior and Invariants
- largest: keep a min-heap of (size, path string) capped at max(1, number): push while under the cap, else heapreplace when the new file is larger; sort descending for display. Table with columns "No." (width 4), "File Path" (width = min of the longest path and 80), "Size" (right-aligned width 12, via fsz); paths longer than the column are shown as three dots followed by the last width-minus-three characters; a rule line of dashes spans the table. No files prints "No files found." and returns 0.
- above: threshold is int(mb times 1048576) when --mb is given, else --bytes; strictly greater-than comparison. Print "<label> : <fsz>" sorted by descending size, where label is the path relative to root when root is among its parents, else the full path; finish with a stderr line "# N file(s) above <fsz threshold>".
- similar: bucket file paths by exact byte size for sizes at or above min-bytes; iterate sizes ascending; groups with more than one file print "<fsz> (<size> bytes):" then "    - <path>" for each sorted path; stderr footer "# N same-size group(s)".
- entries: iterate sorted top-level children of root, skipping symlinks; size each with gsz and track a total; sort by size descending unless --ascending; print "<name> : <fsz>" then a blank line and "total: <fsz(total)>". With --json: a bare flag means the JSON file is named after the root directory ("<root name>.json"); write a JSON array of {"name", "size"} objects (indent 2) plus a trailing newline via dh.atomic_write and print "Wrote <out>".
- copy-largest: no files in the source prints "No files in <source>" to stderr and returns 1; otherwise pick the single largest file by size; destination defaults to "/sdcard/Download/<random_name>.mkv" with a 6-character random lowercase name; create the destination parent directories (parents, exist_ok), copy with metadata via shutil.copy2, and print "Largest (<fsz>): <source path> -> <dest>".

## Constraints
- ; from __future__ import annotations; typed signatures.
- Stdlib: argparse, collections (defaultdict), collections.abc (Sequence), fnmatch (fnmatchcase), heapq, json, os, pathlib, secrets, shutil, string, sys, typing. Third-party: dh (atomic_write, fsz, gsz) exactly as contracted above.
- Keep the design: heap-based top-N selection (bounded memory on huge trees), one full rglob pass per command, byte-exact grouping for similar, default paths preserved from the original scripts (Telegram cache source, /sdcard/Download destination).
- Entrypoint: under if __name__ == "__main__", raise SystemExit(main()).
"""

from __future__ import annotations
import argparse
from collections import defaultdict
from collections.abc import Sequence
from fnmatch import fnmatchcase
import heapq
import json
import os
from pathlib import Path
import secrets
import shutil
import string
import sys
from typing import TYPE_CHECKING

from dh import atomic_write, fsz, gsz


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


DEFAULT_THRESHOLD: int = 1024 * 1024
TELEGRAM_CACHE: Path = Path("/sdcard/Android/data/org.telegram.messenger/cache")
UNITS: tuple[str, ...] = ("B", "KB", "MB", "GB", "TB", "PB")


def iter_files(root: Path) -> list[tuple[Path, int]]:
    """Return (path, size) for every non-symlink file under *root*."""
    found: list[tuple[Path, int]] = []
    for path in rglob(root, "*"):
        if ".git" in path.parts or path.is_symlink() or not path.is_file():
            continue
        try:
            found.append((path, path.stat().st_size))
        except OSError:
            continue
    return found


def cmd_largest(args: argparse.Namespace) -> int:
    """Print the N largest files under a directory."""

    count: int = max(1, args.number)
    top: list[tuple[int, str]] = []
    for path, size in iter_files(args.root):
        item: tuple[int, str] = (size, str(path))
        if len(top) < count:
            heapq.heappush(top, item)
        elif size > top[0][0]:
            heapq.heapreplace(top, item)
    rows: list[tuple[int, str]] = sorted(top, reverse=True)
    if not rows:
        print("No files found.")
        return 0
    width: int = min(max(len(path) for _size, path in rows), 80)
    print(f"{'No.':<4} {'File Path':<{width}} {'Size':>12}")
    print("-" * (width + 20))
    for index, (size, path) in enumerate(rows, start=1):
        shown: str = path if len(path) <= width else "..." + path[-(width - 3) :]
        print(f"{index:<4} {shown:<{width}} {fsz(size):>12}")
    return 0


def cmd_above(args: argparse.Namespace) -> int:
    """Print files larger than a threshold."""

    threshold: int = int(args.mb * 1024 * 1024) if args.mb is not None else args.bytes
    hits: list[tuple[Path, int]] = [(p, s) for p, s in iter_files(args.root) if s > threshold]
    for path, size in sorted(hits, key=lambda item: item[1], reverse=True):
        label: object = path.relative_to(args.root) if args.root in path.parents else path
        print(f"{label} : {fsz(size)}")
    print(f"# {len(hits)} file(s) above {fsz(threshold)}", file=sys.stderr)
    return 0


def cmd_similar(args: argparse.Namespace) -> int:
    """Group files that share the exact same byte size."""

    by_size: dict[int, list[Path]] = defaultdict(list)
    for path, size in iter_files(args.root):
        if size >= args.min_bytes:
            by_size[size].append(path)
    groups: int = 0
    for size in sorted(by_size):
        paths: list[Path] = by_size[size]
        if len(paths) > 1:
            groups += 1
            print(f"{fsz(size)} ({size} bytes):")
            for path in sorted(paths):
                print(f"    - {path}")
    print(f"# {groups} same-size group(s)", file=sys.stderr)
    return 0


def cmd_entries(args: argparse.Namespace) -> int:
    """List top-level entries with (recursive) sizes, optionally as JSON."""

    items: list[dict[str, object]] = []
    total: int = 0
    for path in sorted(args.root.iterdir()):
        if path.is_symlink():
            continue
        size: int = gsz(path)
        total += size
        items.append({"name": path.name, "size": size})
    items.sort(key=lambda item: int(str(item["size"])), reverse=not args.ascending)
    for item in items:
        print(f"{item['name']} : {fsz(int(str(item['size'])))}")
    print(f"\ntotal: {fsz(total)}")
    if args.json is not None:
        out: Path = args.json if str(args.json) != "-" else Path(f"{args.root.resolve().name}.json")
        atomic_write(out, json.dumps(items, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {out}")
    return 0


def random_name(length: int = 6) -> str:
    """Random lowercase filename stem (outcast behaviour)."""

    return "".join(secrets.choice(string.ascii_lowercase) for _ in range(length))


def cmd_copy_largest(args: argparse.Namespace) -> int:
    """Copy the single largest file out of a directory."""

    files: list[tuple[Path, int]] = iter_files(args.source)
    if not files:
        print(f"No files in {args.source}", file=sys.stderr)
        return 1
    biggest, size = max(files, key=lambda item: item[1])
    dest: Path = args.dest or Path("/sdcard/Download") / f"{random_name()}.mkv"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(biggest, dest)
    print(f"Largest ({fsz(size)}): {biggest} -> {dest}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="Find/list files by size.")
    sub = parser.add_subparsers(dest="command", required=True)
    lg = sub.add_parser("largest", help="N largest files in a tree")
    lg.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    lg.add_argument("-n", "--number", type=int, default=11, help="How many (originals: 11 and 10)")
    lg.set_defaults(handler=cmd_largest)
    ab = sub.add_parser("above", help="Files over a size threshold")
    ab.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    ab.add_argument("-m", "--mb", type=float, default=None, help="Threshold in MiB (original default: 1)")
    ab.add_argument("-b", "--bytes", type=int, default=DEFAULT_THRESHOLD, help="Threshold in bytes")
    ab.set_defaults(handler=cmd_above)
    si = sub.add_parser("similar", help="Groups of files with identical sizes")
    si.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    si.add_argument("-M", "--min-bytes", type=int, default=1, help="Ignore tiny files (default: 1)")
    si.set_defaults(handler=cmd_similar)
    en = sub.add_parser("entries", help="Top-level entries sorted by recursive size")
    en.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    en.add_argument("-a", "--ascending", action="store_true", help="Smallest first (ssize order)")
    en.add_argument(
        "-j",
        "--json",
        nargs="?",
        const=Path("-"),
        type=Path,
        default=None,
        metavar="FILE",
        help="Also write JSON (no FILE = <dirname>.json)",
    )
    en.set_defaults(handler=cmd_entries)
    cl = sub.add_parser("copy-largest", help="Copy out the single largest file")
    cl.add_argument(
        "source", nargs="?", type=Path, default=TELEGRAM_CACHE, help="Source dir (original default: Telegram cache)"
    )
    cl.add_argument(
        "-o", "--dest", type=Path, default=None, help="Destination (original default: /sdcard/Download/<random>.mkv)"
    )
    cl.set_defaults(handler=cmd_copy_largest)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
