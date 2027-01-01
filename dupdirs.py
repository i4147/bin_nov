#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a parallel duplicate-folder finder for the current directory tree that groups folders by content identity or, with -s, by tree structure alone.

## Goal
Compare every folder under the cwd (skipping .git, symlinks, anything deeper than 64 levels) and print groups of folders that share identical relative file paths AND identical file contents, or, with -s, identical structure (same subfolder paths and same relative file paths) regardless of content. Purely read-only tool.

## Interface
- Constants: NUM_WORKERS = 8; SKIP_DIR_NAMES = {".git"}; HASH_CHUNK_SIZE = 1048576; MAX_DEPTH = 64.
- _file_hash(path: Path) -> str: xxhash.xxh64 hexdigest over 1 MiB chunks.
- _collect_files(root: Path) -> list of (rel_posix, Path): iterative os.scandir DFS; skips symlinks, SKIP_DIR_NAMES and depth beyond MAX_DEPTH; unreadable directories or entries silently skipped.
- _collect_subdirs(root: Path) -> list of rel_posix: same traversal, relative directory paths only.
- folder_signature(args) -> (struct_key, content_key, path) or None: args = (path_str, mode); None for folders with no files or with no direct (top-level, non-nested) files; struct_key = xxh64 over "D" + rel + NUL for each sorted subdir and "F" + rel + NUL for each sorted file path; content_key (content mode) = xxh64 over rel + NUL + per-file hexdigest + byte 0x01, files sorted by rel, unreadable files contributing the literal hash string "unreadable"; in structure mode content_key is the empty string; third element is the resolved folder path string.
- find_all_folders(start: Path) -> list of Path: all qualifying folders under start (same skip rules).
- parse_args(): -s/--structure store_true, help "Report folders with the same tree structure (same filenames and subfolders) even if contents differ."
- main() -> None.

## Behavior & Invariants
- Header: "Scanning : {cwd}", "Mode     : {structure|content}", "Workers  : 8", "Found {n} folder(s) (pre-filter).".
- Signatures computed in multiprocessing.Pool(8) via apply_async; worker exceptions print "[warn] worker error: {e}" to stderr and skip that folder; None results skipped.
- Grouping key: content mode -> (struct_key, content_key); structure mode -> struct_key only. Single-member groups dropped.
- No duplicates -> "No duplicate folders found." preceded by a blank line. Otherwise a blank line, "Found {n} set(s) of folders with {identical content|same structure}:", then per group (sorted by first path): "--- Group {i} ({m} folders) ---", each path indented two spaces, blank line after each group.
- Hashing never modifies files; equal structure keys imply identical relative layouts.

## Constraints
Stdlib: argparse, collections.defaultdict, os, pathlib, sys; multiprocessing.Pool imported inside main. Third-party: xxhash (xxh64). Shebang only; no __future__ import in source.
"""

import argparse
from collections import defaultdict
import os
from pathlib import Path
import sys


NUM_WORKERS = 8
SKIP_DIR_NAMES = {".git"}
HASH_CHUNK_SIZE = 1 << 20
MAX_DEPTH = 64


def _file_hash(path: Path) -> str:
    import xxhash

    h = xxhash.xxh64()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(HASH_CHUNK_SIZE), b""):
            h.update(chunk)
    return h.hexdigest()


def _collect_files(root: Path):
    result = []
    root = root.resolve()
    stack = [(root, 0)]
    while stack:
        cur, depth = stack.pop()
        if depth > MAX_DEPTH:
            continue
        try:
            entries = list(os.scandir(cur))
        except (PermissionError, OSError):
            continue
        for entry in entries:
            try:
                if entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if entry.name in SKIP_DIR_NAMES:
                        continue
                    stack.append((Path(entry.path), depth + 1))
                elif entry.is_file(follow_symlinks=False):
                    rel = Path(entry.path).relative_to(root).as_posix()
                    result.append((rel, Path(entry.path)))
            except OSError:
                continue
    return result


def _collect_subdirs(root: Path):
    result = []
    root = root.resolve()
    stack = [(root, 0)]
    while stack:
        cur, depth = stack.pop()
        if depth > MAX_DEPTH:
            continue
        try:
            entries = list(os.scandir(cur))
        except (PermissionError, OSError):
            continue
        for entry in entries:
            try:
                if entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if entry.name in SKIP_DIR_NAMES:
                        continue
                    rel = Path(entry.path).relative_to(root).as_posix()
                    result.append(rel)
                    stack.append((Path(entry.path), depth + 1))
            except OSError:
                continue
    return result


def folder_signature(args):
    import xxhash

    path_str, mode = args
    root = Path(path_str).resolve()

    files = _collect_files(root)
    if not files:
        return None

    direct_files = [rel for rel, _ in files if "/" not in rel]

    if not direct_files:
        return None

    rel_files = sorted(rel for rel, _ in files)
    subdirs = sorted(_collect_subdirs(root))

    struct_h = xxhash.xxh64()
    for d in subdirs:
        struct_h.update(b"D")
        struct_h.update(d.encode("utf-8"))
        struct_h.update(b"\x00")
    for rp in rel_files:
        struct_h.update(b"F")
        struct_h.update(rp.encode("utf-8"))
        struct_h.update(b"\x00")
    struct_key = struct_h.hexdigest()

    if mode == "content":
        content_h = xxhash.xxh64()
        for rel, abs_path in sorted(files, key=lambda x: x[0]):
            try:
                fh = _file_hash(abs_path)
            except (PermissionError, OSError):
                fh = "unreadable"
            content_h.update(rel.encode("utf-8"))
            content_h.update(b"\x00")
            content_h.update(fh.encode("ascii"))
            content_h.update(b"\x01")
        content_key = content_h.hexdigest()
    else:
        content_key = ""

    return (struct_key, content_key, str(root))


def find_all_folders(start: Path):
    start = start.resolve()
    folders = []
    stack = [(start, 0)]
    while stack:
        cur, depth = stack.pop()
        if depth > MAX_DEPTH:
            continue
        folders.append(cur)
        try:
            entries = list(os.scandir(cur))
        except (PermissionError, OSError):
            continue
        for entry in entries:
            try:
                if entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if entry.name in SKIP_DIR_NAMES:
                        continue
                    stack.append((Path(entry.path), depth + 1))
            except OSError:
                continue
    return folders


def parse_args():
    p = argparse.ArgumentParser(description="Find duplicate folders in the current directory tree.")
    p.add_argument(
        "-s",
        "--structure",
        action="store_true",
        help="Report folders with the same tree structure (same filenames & subfolders) even if contents differ.",
    )
    return p.parse_args()


def main():
    from multiprocessing import Pool

    args = parse_args()
    mode = "structure" if args.structure else "content"

    start = Path.cwd()
    print(f"Scanning : {start}")
    print(f"Mode     : {mode}")
    print(f"Workers  : {NUM_WORKERS}")

    folders = find_all_folders(start)
    print(f"Found {len(folders)} folder(s) (pre-filter).")

    results = []
    with Pool(processes=NUM_WORKERS) as pool:
        async_results = [pool.apply_async(folder_signature, ((str(f), mode),)) for f in folders]
        for ar in async_results:
            try:
                res = ar.get()
            except Exception as e:
                print(f"[warn] worker error: {e}", file=sys.stderr)
                continue
            if res is not None:
                results.append(res)

    groups = defaultdict(list)
    if mode == "content":
        for struct_key, content_key, path in results:
            groups[(struct_key, content_key)].append(path)
    else:
        for struct_key, _, path in results:
            groups[struct_key].append(path)

    duplicates = {k: v for k, v in groups.items() if len(v) > 1}

    if not duplicates:
        print("\nNo duplicate folders found.")
        return

    label = "same structure" if mode == "structure" else "identical content"
    print(f"\nFound {len(duplicates)} set(s) of folders with {label}:\n")
    for i, (_, paths) in enumerate(sorted(duplicates.items(), key=lambda kv: kv[1][0]), start=1):
        print(f"--- Group {i} ({len(paths)} folders) ---")
        for p in sorted(paths):
            print(f"  {p}")
        print()


if __name__ == "__main__":
    raise SystemExit(main())
