#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Pack a folder into a .tar archive next to it and, on success, delete the folder.

## Interface
- def compress_folder(folder_path: Path, output_path: Path) -> bool: create a tar archive of the folder at output_path; True on success, False on any exception (caught).
- def safe_remove(path: Path) -> None: unlink files and rmtree directories, printing "Removed file: {p}" or "Removed directory: {p}"; errors print "Error removing '{p}': {e}" and are swallowed.
CLI (no argparse): exactly one argument required, else print "Usage: python tar_folder.py <folder_path>" and exit 1. The path must exist ("Error: Folder '{p}' not found.") and be a directory ("Error: '{p}' is not a directory."), else exit 1. The output target is the sibling "{folder name}.tar"; on successful compression the original folder is removed with safe_remove; on failure the folder is kept and the exit status is still 0.

## Constraints
; from __future__ import annotations; stdlib pathlib, shutil, sys only. shutil.make_archive with format="tar" is the compression mechanism.

## Known Issues
The source passes the output path in make_archive's root_dir positional slot, so no archive is ever produced and compression always fails. Correct behavior: pass the archive base name (the output path without the .tar suffix) so the tar is written at output_path, letting the success/failure flow above work as intended.
"""

from __future__ import annotations
from pathlib import Path
import shutil
import sys


def compress_folder(folder_path: Path, output_path: Path) -> bool:
    try:
        shutil.make_archive(str(folder_path), str(output_path), format="tar")
        return True
    except Exception:
        return False


def safe_remove(path: Path) -> None:
    try:
        if path.is_file():
            path.unlink()
            print(f"Removed file: {path}")
        elif path.is_dir():
            shutil.rmtree(path)
            print(f"Removed directory: {path}")
    except Exception as e:
        print(f"Error removing '{path}': {e}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python tar_folder.py <folder_path>")
        sys.exit(1)
    folder_to_compress = Path(sys.argv[1])
    if not folder_to_compress.exists():
        print(f"Error: Folder '{folder_to_compress}' not found.")
        sys.exit(1)
    if not folder_to_compress.is_dir():
        print(f"Error: '{folder_to_compress}' is not a directory.")
        sys.exit(1)
    output_tar_path = folder_to_compress.parent / f"{folder_to_compress.name}.tar"
    if compress_folder(folder_to_compress, output_tar_path):
        safe_remove(folder_to_compress)
