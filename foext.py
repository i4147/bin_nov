#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Sort the working directory's files into folders named by file extension.

## Goal
File organizer for Termux: every regular file directly in the current directory is moved into a subdirectory named after its lowercase, dotless extension, e.g. report.PDF goes into pdf/.

## Interface
- main() -> None.
Entry: raise SystemExit(main()) under a main guard; main returns None so the exit code is 0.

## Behavior & Invariants
- Only entries of Path.cwd() itself (iterdir, non-recursive); skip anything that is not a file (is_file check), so directories are left alone.
- Bucket name: item.suffix lowercased with the leading dot removed; a file with no suffix goes into a folder named no_extension.
- Create the target directory with mkdir(exist_ok=True) before each move.
- Move with shutil.move to target_dir / item.name, preserving the original filename including its case.
- A name collision follows shutil.move/os.rename semantics: an existing target file is overwritten; moving onto an existing directory moves inside it.
- No output on success and no error handling around the move.

## Constraints

- Stdlib only: pathlib, shutil (no sys import). No argparse, no third-party dependencies.
"""

from __future__ import annotations
from pathlib import Path
import shutil


def main() -> None:

    cwd = Path.cwd()
    for item in cwd.iterdir():
        if not item.is_file():
            continue
        ext = item.suffix.lower().lstrip(".") or "no_extension"
        target_dir = cwd / ext
        target_dir.mkdir(exist_ok=True)
        shutil.move(str(item), target_dir / item.name)


if __name__ == "__main__":
    raise SystemExit(main())
