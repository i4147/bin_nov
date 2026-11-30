#!/data/data/com.termux/files/usr/bin/env python
"""
Convert WOFF2 fonts to WOFF. Re-saves each font with the woff flavour through fontTools, gives a unique name when the target exists, deletes the source and converts in parallel.

Usage:
    woff22woff [fonts ...]

Examples:
    $ woff22woff fonts/ Runs as a script (python woff22woff.py) in the directory it should act on; the module can also be imported.

"""

from __future__ import annotations
from pathlib import Path


cwd = Path.cwd()


def process_file(path: Path) -> None:
    from dh import cprint
    from dh import unique_path
    from fontTools.ttLib import TTFont

    path = Path(path)
    woff_path = path.with_suffix(".woff")
    if woff_path.exists() and woff_path.stat().st_size:
        woff_path = unique_path(woff_path)
    try:
        font = TTFont(path)
        font.flavor = "woff"
        font.save(woff_path)
        print(f"{path.name} converted.")
        path.unlink()
    except:
        cprint(f"error convering {path.name}")


def main() -> None:
    import sys
    from dh import get_files
    from dh import mpf

    args = sys.argv[1:]
    files = [Path(p) for p in args] if args else get_files(cwd, ext=[".ttf", ".otf"])
    if len(files) == 1:
        process_file(files[0])
        sys.exit(1)
    mpf(process_file, files)


if __name__ == "__main__":
    raise SystemExit(main())
