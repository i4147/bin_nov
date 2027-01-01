#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Move a file into the ~/repos directory without overwriting anything there.

## Goal
Relocate the file named on the command line to the user's repositories folder ($HOME/repos) under the same file name; if that name is already taken, a fresh unique name is chosen instead of clobbering.

## Interface
No functions; all logic runs under a main guard. Input: sys.argv[1] is the source path, resolved with Path.resolve.

## Behavior & Invariants
- Destination directory is fixed: Path.home() / "repos"; the script does not create it (a missing directory surfaces as an error from shutil.move).
- Destination = repos / source.name; when it already exists, replace it with dh.unique_path(dst), which returns a path that does not exist, so existing files are never overwritten.
- Move with shutil.move (string paths), then print "<source name> --> <destination name>" (the final destination's name, unique one included).
- A missing argument raises an unhandled IndexError; exit 0 on success.

## Constraints

- Stdlib: pathlib, shutil, sys. External: dh, importing unique_path only — contract: given a Path that exists, returns a derived sibling Path that does not exist.

## Spec Gaps
- The exact unique-name scheme (suffix style) of dh.unique_path is not observable here; require only that the returned path does not exist.
"""

from __future__ import annotations
from pathlib import Path
import shutil
import sys

from dh import unique_path


if __name__ == "__main__":
    src = Path(sys.argv[1]).resolve()
    cwd = Path.home() / "repos"
    dst = cwd / src.name
    if dst.exists():
        dst = unique_path(dst)
    shutil.move(str(src), str(dst))
    print(f"{src.name} --> {dst.name}")
