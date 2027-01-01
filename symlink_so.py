#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement symlink_so.py, a script that creates version-suffixed symlinks for shared libraries in the user's local lib directory so tools expecting libname.so.0 or libname.so.1 find them.

## Goal
Scan ~/.local/lib for .so and .so.* files, derive each library's base soname, and ensure symlink names base.so.0 and base.so.1 point at the base file, replacing stale or wrong links.

## Interface
- should_skip(so_path): true for symlinks, names ending in the suffixes .0 or .1, and names matching the pattern of .so followed by a dot and one or more dot-separated digit groups at the end.
- get_base_name(so_path): the file name truncated to its base soname, i.e. everything up to and including the .so portion, with any trailing dot-and-digits version removed; names without such a suffix are returned unchanged.
- create_symlinks(): the whole operation.
Script entry: create_symlinks() under the main guard.

## Behavior and Invariants
- Library root is Path.home() / ".local" / "lib"; when absent print Error: <path> does not exist and return.
- Candidate set: glob results for *.so and *.so.* under the root, processed in sorted order.
- Per candidate that should_skip does not reject: resolve to an absolute path and compute the base name; each base name is handled once (a seen-set guard).
- For each of the version suffixes .0 and .1, build the link name base plus suffix in the lib dir. If that path is already a symlink whose target equals the base name or resolves to the same absolute path, print Exists: <link> -> <target> (correct) and continue; a wrong symlink target is unlinked. A non-symlink existing file at the link path is unlinked.
- Create the symlink pointing at the relative base name and print Created: <link> -> <target>; creation failures print Failed to create <link>: <reason> without aborting.

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib: glob, os, pathlib, re. No argparse, no external dependencies; keep the three-function split.

## Spec Gaps
None.
"""

from __future__ import annotations
import glob
import os
from pathlib import Path
import re


def should_skip(so_path):
    if so_path.is_symlink():
        return True
    name = so_path.name
    if name.endswith((".0", ".1")):
        return True
    return bool(re.search(r"\.so\.\d+(\.\d+)+$", name))


def get_base_name(so_path):
    name = so_path.name
    match = re.match(r"(.+\.so)(?:\.\d+)*$", name)
    if match:
        return match.group(1)
    return name


def create_symlinks():
    lib_dir = Path.home() / ".local" / "lib"
    if not lib_dir.exists():
        print(f"Error: {lib_dir} does not exist")
        return
    so_files = glob.glob(str(lib_dir / "*.so"))
    so_files.extend(glob.glob(str(lib_dir / "*.so.*")))
    processed_bases = set()
    for so_file in sorted(so_files):
        so_path = Path(so_file)
        if should_skip(so_path):
            continue
        abs_path = so_path.resolve()
        base_name = get_base_name(so_path)
        if base_name in processed_bases:
            continue
        processed_bases.add(base_name)
        for version in [".0", ".1"]:
            symlink_name = base_name + version
            symlink_path = lib_dir / symlink_name
            if symlink_path.is_symlink():
                target = os.readlink(symlink_path)
                if target == base_name or Path(target).resolve() == abs_path:
                    print(f"Exists: {symlink_path} -> {target} (correct)")
                    continue
                else:
                    symlink_path.unlink()
            elif symlink_path.exists():
                symlink_path.unlink()
            try:
                relative_path = base_name
                symlink_path.symlink_to(relative_path)
                print(f"Created: {symlink_path} -> {relative_path}")
            except Exception as e:
                print(f"Failed to create {symlink_path}: {e}")


if __name__ == "__main__":
    create_symlinks()
