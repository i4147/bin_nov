#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement pdfnumpages.py, a Termux script that renames PDF files so their names embed the page count.

## Goal
Walk the current directory recursively, find .pdf files, and rename each to stem + page count + ".pdf" using pdfplumber's page count, in parallel across 8 worker processes.

## Interface
- process_file(path) -> None: ignore paths that do not exist or are symlinks. Open the file with pdfplumber.open, count pdf.pages, and compute the target name as path.stem + str(count) + ".pdf" in the same directory; print the target name. If the current stem already contains that decimal page count, do nothing further. If a file with the target name already exists, print "{target name} exists."; otherwise rename the file and print "{old name} --> {new name}".
- main() -> None: collect paths from fastwalk.walk_files(".") that are files with suffix ".pdf"; process the list with a multiprocessing pool created from get_context("spawn").Pool(8) using imap_unordered.
- Entry: raise SystemExit(main()).

## Behavior
Renaming is skipped when the stem already contains the count, so repeated runs are idempotent; collisions with an existing target are reported, never overwritten. Per-file failures surface as pool worker errors.

## Constraints
; from __future__ import annotations; stdlib pathlib and multiprocessing; third-party pdfplumber (pdfplumber.open(path) is a context manager exposing .pages); fastwalk.walk_files(root) yields file paths recursively.
"""

from __future__ import annotations
from pathlib import Path

from fastwalk import walk_files


def process_file(path) -> None:
    import pdfplumber

    path = Path(path)
    if path.exists() and not path.is_symlink():
        with pdfplumber.open(path) as pdf:
            numpages = len(pdf.pages)
            new_name = path.stem + str(numpages) + ".pdf"
            print(new_name)
            np = Path(f"{path.parent}/{new_name}")
            if str(numpages) in path.stem:
                return
            if not np.exists():
                Path(path).rename(np)
                print(f"{path.name} --> {np.name}")
            else:
                print(f"{np.name} exists.")
    return


def main() -> None:
    from multiprocessing import get_context

    files = []
    for pth in walk_files("."):
        path = Path(pth)
        if path.is_file() and path.suffix == ".pdf":
            files.append(path)
    with get_context("spawn").Pool(8) as pool:
        for _ in pool.imap_unordered(process_file, files):
            pass


if __name__ == "__main__":
    raise SystemExit(main())
