#!/data/data/com.termux/files/usr/bin/env python

"""Convert font files in the current directory to WOFF, WOFF2, or TTF.

Usage:
    python fontconv.py -t woff
    python fontconv.py -t woff2 --keep
    python fontconv.py -t ttf
"""

from __future__ import annotations
from pathlib import Path

from fontTools.ttLib import TTFont


CWD = Path.cwd()
SOURCE_EXTS: list[str] = [".otf", ".ttf", ".woff", ".woff2"]
TARGETS: list[str] = ["woff", "woff2", "ttf"]


def outlines_to_truetype(font: TTFont) -> None:
    """Rebuild CFF/CFF2 outlines as TrueType quadratic glyf outlines."""
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib import newTable

    glyph_order = font.getGlyphOrder()
    glyph_set = font.getGlyphSet()
    glyphs = {}
    for name in glyph_order:
        pen = TTGlyphPen(glyph_set)
        glyph_set[name].draw(pen)
        glyphs[name] = pen.glyph()

    for tag in ("CFF ", "CFF2", "VORG"):
        if tag in font:
            del font[tag]

    font["loca"] = newTable("loca")
    font["glyf"] = glyf = newTable("glyf")
    glyf.glyphOrder = glyph_order
    glyf.glyphs = glyphs

    font["maxp"] = maxp = newTable("maxp")
    maxp.tableVersion = 0x00010000
    maxp.numGlyphs = len(glyph_order)
    maxp.maxZones = 1
    maxp.maxTwilightPoints = 0
    maxp.maxStorage = 0
    maxp.maxFunctionDefs = 0
    maxp.maxInstructionDefs = 0
    maxp.maxStackElements = 0
    maxp.maxSizeOfInstructions = 0
    maxp.maxComponentElements = 0

    font.sfntVersion = "\x00\x01\x00\x00"


def convert(path: Path, target: str, keep: bool) -> None:
    from dh import cprint, unique_path

    path = Path(path)
    out_path = path.with_suffix(f".{target}")
    if out_path.exists() and out_path.stat().st_size:
        out_path = unique_path(out_path)
    try:
        font = TTFont(path)
        if target == "ttf":
            if "CFF " in font or "CFF2" in font:
                outlines_to_truetype(font)
            font.flavor = None
        else:
            font.flavor = target
        font.save(out_path)
    except Exception:
        cprint(f"error converting {path.name}")
        return

    print(f"{path.name} converted to {out_path.name}.")
    if not keep:
        try:
            path.unlink()
        except OSError:
            cprint(f"could not remove {path.name}")


def main() -> int:
    import argparse
    from functools import partial
    from dh import cprint, get_files, mpf

    parser = argparse.ArgumentParser(description="Convert .otf/.ttf/.woff/.woff2 files in the current directory.")
    parser.add_argument(
        "-t",
        "--target",
        required=True,
        choices=TARGETS,
        help="output format: woff, woff2, or ttf",
    )
    parser.add_argument(
        "-k",
        "--keep",
        action="store_true",
        help="keep source files after successful conversion",
    )
    args = parser.parse_args()

    files = [Path(f) for f in get_files(CWD, ext=SOURCE_EXTS) if Path(f).suffix.lower() != f".{args.target}"]
    if not files:
        cprint("no font files found to convert")
        return 1

    worker = partial(convert, target=args.target, keep=args.keep)
    if len(files) == 1:
        worker(files[0])
    else:
        mpf(worker, files)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
