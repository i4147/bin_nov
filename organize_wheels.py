#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement organize_wheels.py, a stdlib-only Termux script that cleans up the current directory after wheels were extracted in place, moving each wheel's payload into its own numbered subdirectory.

## Goal
For each top-level *.dist-info directory that contains a RECORD file, read RECORD and move every listed entry (modules, package dirs, data files, plus the dist-info dir itself) into a new subdirectory wheel_001, wheel_002, and so on. Entries no longer on disk (compiled bytecode etc.) are ignored. No CLI arguments; acts on the current working directory captured at module load (constant HERE = absolute cwd).

## Interface
- find_dist_infos(): returns a list of absolute paths: sorted by name, each a directory directly under HERE whose name ends with .dist-info and containing a RECORD file.
- read_record(dist_info): generator of normalized absolute paths from the RECORD csv, one column per row.
- main(): returns 0 on success, 1 if no dist-info dirs with RECORD exist (after printing "No *.dist-info directories with a RECORD file found here."). Entry: raise SystemExit(main()).

## Behavior and Invariants
read_record: skip rows that are empty or whose first column is empty; convert backslashes in the recorded path to slashes, strip leading slashes, resolve relative to HERE; refuse entries whose normalized target is outside HERE (print "skip (outside directory): ..." to stderr).
Per wheel: pick the first free wheel_NNN name (three-digit zero-padded, incrementing from 1, skipping existing dirs). Create the target root. For each RECORD entry equal to or inside the dist-info dir: skip it here (the dist-info dir is moved as a whole at the end). Missing entries increment a missing counter. Destination computed by keeping the entry path relative to HERE; create parent dirs; if the destination already exists print "skip (already exists): {rel}" to stderr, otherwise shutil.move and count. After the payload, move the dist-info dir into the target and count it. Then delete now-empty source parent directories, deepest first, never removing HERE. Finally print "{name}: {moved} entries moved to {target_name} ({missing} missing entries ignored)".

## Constraints
. No __future__ import. Stdlib only: csv, os, shutil, sys.
"""

import csv
import os
import shutil
import sys


HERE = os.path.abspath(os.getcwd())


def find_dist_infos():
    infos = []
    for name in sorted(os.listdir(HERE)):
        path = os.path.join(HERE, name)
        if name.endswith(".dist-info") and os.path.isdir(path) and os.path.isfile(os.path.join(path, "RECORD")):
            infos.append(path)
    return infos


def read_record(dist_info):
    """Yield normalized absolute paths listed in the RECORD file."""
    record = os.path.join(dist_info, "RECORD")
    with open(record, newline="", encoding="utf-8") as f:
        for row in csv.reader(f):
            if not row or not row[0]:
                continue
            rel = row[0].replace("\\", "/").lstrip("/")
            target = os.path.normpath(os.path.join(HERE, rel))
            if not target.startswith(HERE + os.sep) and target != HERE:
                print(f"  skip (outside directory): {row[0]}", file=sys.stderr)
                continue
            yield target


def main():
    dist_infos = find_dist_infos()
    if not dist_infos:
        print("No *.dist-info directories with a RECORD file found here.")
        return 1

    next_num = 1
    for dist_info in dist_infos:
        name = os.path.basename(dist_info)
        target_root = os.path.join(HERE, f"wheel_{next_num:03d}")
        while os.path.exists(target_root):
            next_num += 1
            target_root = os.path.join(HERE, f"wheel_{next_num:03d}")
        next_num += 1

        moved, missing = 0, 0
        parents = set()
        os.makedirs(target_root, exist_ok=True)
        for src in read_record(dist_info):
            if src == dist_info or src.startswith(dist_info + os.sep):
                continue
            if not os.path.exists(src) and not os.path.islink(src):
                missing += 1
                continue
            rel = os.path.relpath(src, HERE)
            dst = os.path.join(target_root, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if os.path.exists(dst):
                print(f"  skip (already exists): {rel}", file=sys.stderr)
                continue
            shutil.move(src, dst)
            parents.add(os.path.dirname(src))
            moved += 1

        shutil.move(dist_info, os.path.join(target_root, os.path.basename(dist_info)))
        moved += 1

        for parent in sorted(parents, key=len, reverse=True):
            if parent != HERE and not os.listdir(parent):
                os.rmdir(parent)

        print(f"{name}: {moved} entries moved to {os.path.basename(target_root)} ({missing} missing entries ignored)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
