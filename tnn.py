#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement tnn.py, a Termux script that replaces tab characters with four spaces across text files.

## Goal
Convert tabs to four spaces in every file given as an argument (files or directories) or, with no arguments, every non-binary text file under the current directory, reporting each file's outcome in parallel.

## Interface
- process_file(path: str | Path) -> None: read the file UTF-8; new content = content with every tab character replaced by four spaces. If unchanged, print via dh.cprint("{file name} (no change)", color="grey") and return. Otherwise write back UTF-8 and print via dh.cprint("{file name} (updated)", color="cyan").
- main() -> None: argv entries that are existing files are used directly; directories are expanded with dh.get_nobinary(dir) (recursive non-binary text files); with no arguments the list is dh.get_nobinary(Path.cwd()). Exactly one file: process it then sys.exit(1). Otherwise dh.mpf(process_file, files), a parallel map.
- Entry: raise SystemExit(main()).

## Known Issues
Single-file success exits 1. Corrected behavior: exit 0 after processing, matching the multi-file path's success semantics.

## Constraints
dh helpers: get_nobinary(root) yields text files under root; mpf(func, items) parallel map; cprint(text, color=...) colored print. ; from __future__ import annotations; stdlib pathlib and sys plus dh. UTF-8 decode failures on nominally text files propagate uncaught.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import cprint, get_nobinary, mpf


def process_file(path: str | Path) -> None:
    path = Path(path)
    content = path.read_text(encoding="utf-8")
    new_content = content.replace("\t", "    ")
    if new_content == content:
        cprint(f"{path.name} (no change)", color="grey")
        return
    path.write_text(new_content, encoding="utf-8")
    cprint(f"{path.name} (updated)", color="cyan")


def main() -> None:
    cwd = Path.cwd()
    args = sys.argv[1:]
    files = []
    if args:
        for arg in args:
            p = Path(arg)
            if p.is_file():
                files.append(p)
            elif p.is_dir():
                files.extend(get_nobinary(p))
    else:
        files = get_nobinary(cwd)
    if len(files) == 1:
        process_file(files[0])
        sys.exit(1)
    mpf(process_file, files)


if __name__ == "__main__":
    raise SystemExit(main())
