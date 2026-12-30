#!/data/data/com.termux/files/usr/bin/env python
"""
Move files of wheels extracted into the current directory into
numbered subdirectories.

For each top-level *.dist-info directory, read its RECORD file and
move every file listed there (python modules, top-level package dirs,
data files, and the dist-info dir itself) into a subdirectory named
wheel_001, wheel_002, ...
Entries that no longer exist on disk (compiled .pyc files, etc.) are
ignored.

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
