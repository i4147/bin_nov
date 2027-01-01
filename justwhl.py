#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Reduce each top-level sub-directory of the current directory to exactly one wheel file, deleting everything else.

## Goal
For every non-hidden sub-directory of the cwd: locate its .whl file (in the sub-directory itself, else its dist/ folder), move it up to the sub-directory root when needed, then delete every other file and directory in that sub-directory. Sub-directories without a wheel are left untouched.

## Interface
- find_whl(subdir: Path) -> Path | None: checks subdir then subdir/dist (when each is a directory); returns the first *.whl glob match in the first location that has one, else None.
- clean_subdir(subdir: Path) -> None: applies the reduction to one sub-directory.
- main() -> None: lists cwd children that are directories and do not start with "."; runs clean_subdir on each. Entry: raise SystemExit(main()), exit code 0.

## Behavior & Invariants
- No wheel: print "[skip]  {subdir.name}: no .whl file" and change nothing.
- Wheel found in dist/: shutil.move it to subdir/{wheel name} and print "[move]  {relative path} -> {target name}".
- Deletion pass: iterate subdir entries; the kept wheel (compared via resolved paths) is never deleted; real directories are shutil.rmtree'd, everything else (including symlinks) unlinked; each deletion prints "[rm]    {subdir.name}/{entry.name}".
- Finishes with "[done]  {subdir.name}: kept {wheel name}".
- No sub-directories at all: print "No top-level subdirectories found." and return.
- Output prefixes align with two spaces after the bracket tag; the destructive deletes are unconditional once a wheel exists, so the tool is review-before-run by design.

## Constraints
Stdlib only: __future__ annotations, pathlib, shutil, typing.TYPE_CHECKING. Termux shebang required.
"""

from __future__ import annotations
from pathlib import Path
import shutil
from typing import TYPE_CHECKING


def find_whl(subdir: Path) -> Path | None:
    for location in (subdir, subdir / "dist"):
        if location.is_dir():
            for whl in location.glob("*.whl"):
                return whl
    return None


def clean_subdir(subdir: Path) -> None:

    whl = find_whl(subdir)
    if whl is None:
        print(f"[skip]  {subdir.name}: no .whl file")
        return
    target = subdir / whl.name
    if whl.parent != subdir:
        shutil.move(str(whl), str(target))
        print(f"[move]  {whl.relative_to(subdir)} -> {target.name}")
    for entry in subdir.iterdir():
        if entry.resolve() == target.resolve():
            continue
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink()
        print(f"[rm]    {subdir.name}/{entry.name}")
    print(f"[done]  {subdir.name}: kept {target.name}")


def main() -> None:

    cwd = Path.cwd()
    subdirs = [p for p in cwd.iterdir() if p.is_dir() and not p.name.startswith(".")]
    if not subdirs:
        print("No top-level subdirectories found.")
        return
    for subdir in subdirs:
        clean_subdir(subdir)


if __name__ == "__main__":
    raise SystemExit(main())
