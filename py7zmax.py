#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement py7zmax.py, a CLI that compresses one file into a .7z archive with maximum LZMA2 settings, replaces the file with the archive atomically, and removes the original once the archive is complete.

## Interface
- def main() -> int: exit-code function; wrapped in raise SystemExit(main()).

## Behavior and invariants
CLI: exactly one argument. Wrong count: print "Usage: ARGV0 <file>" to stderr, return 2. Source not a regular file: print "Error: 'SRC' is not a regular file" to stderr, return 1. Target is the source name plus .7z, a sibling of the source; if it already exists, print "Error: 'DST' already exists" to stderr and return 1 — existing archives are never overwritten. Compression uses py7zr with the filter list {"id": py7zr.FILTER_LZMA2, "preset": 9 bitwise-or lzma.PRESET_EXTREME} into a temporary sibling DST.7z.tmp via py7zr.SevenZipFile(tmp, "w", filters=filters), storing the file under arcname equal to its own name. The finished temp archive's bytes are moved onto the final path with dh.atomic_write(dst, tmp.read_bytes(), format="bytes") (atomic temp-file-then-replace). On any exception, including BaseException: suppress FileNotFoundError and unlink the temp archive, then re-raise — the original file is never deleted in that case. On success unlink the source, print "OK: 'SRC' -> 'DST' (original removed)", return 0.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib contextlib, lzma, os, pathlib, sys; py7zr imported inside main; dh.atomic_write as the only dh helper.
"""

from __future__ import annotations
import contextlib
import lzma
import os
from pathlib import Path
import sys

from dh import atomic_write


def main() -> int:

    import py7zr

    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <file>", file=sys.stderr)
        return 2
    src = Path(sys.argv[1])
    if not src.is_file():
        print(f"Error: '{src}' is not a regular file", file=sys.stderr)
        return 1
    dst = src.with_name(src.name + ".7z")
    if dst.exists():
        print(f"Error: '{dst}' already exists", file=sys.stderr)
        return 1
    filters = [{"id": py7zr.FILTER_LZMA2, "preset": 9 | lzma.PRESET_EXTREME}]
    tmp = dst.with_name(dst.name + ".tmp")
    try:
        with py7zr.SevenZipFile(tmp, "w", filters=filters) as z:
            z.write(src, arcname=src.name)

        atomic_write(dst, tmp.read_bytes(), format="bytes")
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            tmp.unlink()
        raise
    src.unlink()
    print(f"OK: '{src}' -> '{dst}' (original removed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
