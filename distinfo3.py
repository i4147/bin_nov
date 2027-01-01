#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux script that removes leftover dist-info directories from the running interpreter's site-packages.

## Goal
Find site-packages directories that hold a single entry which looks like a dist-info metadata directory still carrying marker files, and delete them.

## Interface
- Version handling: unpack sys.version_info into major, minor and three ignored values; py_version = "<major>.<minor>".
- def process_dir(dr: Path) -> bool: prints dr.name, deletes qualifying dist-info directories, and always returns True.
- def main() -> None.
- Target root: /data/data/com.termux/files/usr/lib/python<py_version>/site-packages; if it does not exist, return immediately.

## Behavior & Invariants
- Consider only direct subdirectories of site-packages whose own listing contains exactly one entry.
- process_dir prints the directory name first; if "dist-info" appears in the name and the directory contains a file named top_level.txt or entry_points.txt, print "<directory> removed" in cyan via dh.cprint and shutil.rmtree it.
- Non-qualifying directories are listed but left untouched; main returns None, exit status 0.
- Removal errors propagate uncaught.

## Constraints
Stdlib: pathlib, shutil, sys. Third-party dh: cprint(text, color=...).  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path
import shutil
import sys

from dh import cprint


major, minor, _, _, _ = sys.version_info
py_version = f"{major}.{minor}"


def process_dir(dr: Path) -> bool:
    print(dr.name)
    if "dist-info" in dr.name:
        for k in dr.iterdir():
            if k.name in {"top_level.txt", "entry_points.txt"}:
                cprint(f"{dr} removed", color="cyan")
                shutil.rmtree(dr)
    return True


def main() -> None:
    cwd = Path(f"/data/data/com.termux/files/usr/lib/python{py_version}/site-packages")
    if not cwd.exists():
        return
    for path in cwd.iterdir():
        if path.is_dir() and len(list(path.iterdir())) == 1:
            process_dir(path)


if __name__ == "__main__":
    raise SystemExit(main())
