#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that renders images as ASCII art in the terminal, in parallel when several are given.

## Goal
Display each found image as colored ASCII art sized to the terminal, either the single named image or every image in the working tree.

## Interface
- def process_file(image_path: Path) -> None: lazily import AsciiArt from ascii_magic; art = AsciiArt.from_image(image_path); then art.to_terminal(columns=os.get_terminal_size().columns, width_ratio=2, monochrome=False).
- def main() -> None.
- CLI: arguments become [Path(arg) for arg in args]; otherwise files = dh.get_files(cwd, ext=[".jpg", ".png", ".bmp", ".webp"]).

## Behavior & Invariants
- Exactly one file: render it and exit with status 0 via sys.exit(0).
- Multiple files: distribute process_file over a multiprocessing Pool of 8 workers using imap_unordered, discarding results, then pool.close() and pool.join().
- Rendering happens inside the worker; the terminal width is read at render time; image errors propagate from their worker.

## Known Issues
The source uses Pool without importing it, raising NameError in multi-file mode. The fixed implementation imports Pool from multiprocessing.

## Constraints
Stdlib: os, pathlib, sys, multiprocessing.Pool. Third-party: dh.get_files(root, ext=...) and ascii_magic (from_image(path), to_terminal(columns, width_ratio, monochrome)).  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
import os
from multiprocessing import Pool
from pathlib import Path
import sys

from dh import get_files


def process_file(image_path: Path) -> None:
    from ascii_magic import AsciiArt

    art = AsciiArt.from_image(image_path)
    art.to_terminal(columns=os.get_terminal_size().columns, width_ratio=2, monochrome=False)


def main() -> None:
    cwd = Path.cwd()
    args = sys.argv[1:]
    files = [Path(arg) for arg in args] if args else get_files(cwd, ext=[".jpg", ".png", ".bmp", ".webp"])
    if len(files) == 1:
        process_file(files[0])
        sys.exit(0)
    pool = Pool(8)
    for _ in pool.imap_unordered(process_file, files):
        pass
    pool.close()
    pool.join()


if __name__ == "__main__":
    raise SystemExit(main())
