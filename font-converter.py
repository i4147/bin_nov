#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Convert font files in the current directory to WOFF, WOFF2, or TTF.

## Goal
Collect .otf/.ttf/.woff/.woff2 files under the cwd (excluding files already in the target format), convert each with fontTools (CFF-based fonts are rebuilt as TrueType when the target is ttf), save beside the source, and delete the source unless -k; multiple files are processed in parallel through dh.mpf.

## Interface
Constants: CWD = Path.cwd(); SOURCE_EXTS = [".otf", ".ttf", ".woff", ".woff2"]; TARGETS = ["woff", "woff2", "ttf"].
- outlines_to_truetype(font: TTFont) -> None: lazily imports fontTools.pens.ttGlyphPen.TTGlyphPen; redraws every glyph from the glyph set as quadratic TrueType outlines, deletes the "CFF ", "CFF2" and "VORG" tables, creates fresh loca and glyf tables preserving glyph order and glyphs, builds a version-1.0 maxp (numGlyphs set, maxZones 1, the remaining max fields zero), and sets the sfntVersion to the TrueType four-byte tag (NUL, 0x01, NUL, NUL).
- convert(path: Path, target: str, keep: bool) -> None: output path = source with the new suffix; when it exists and is non-empty, dh.unique_path provides a free sibling; opens TTFont(path); for target "ttf" converts CFF/CFF2 fonts via outlines_to_truetype and clears the flavor; otherwise sets flavor to the target; font.save(out_path). Any exception prints dh.cprint("error converting {name}") and keeps the source. Success prints "{src} converted to {out}."; without keep the source is unlinked (OSError → cprint "could not remove {name}").
- main() -> int.

## CLI contract
description "Convert .otf/.ttf/.woff/.woff2 files in the current directory."; -t/--target required with choices TARGETS, help "output format: woff, woff2, or ttf"; -k/--keep store_true. Files come from dh.get_files(CWD, ext=SOURCE_EXTS) filtered to a suffix different from the target; none → cprint("no font files found to convert") and return 1; a single file converts inline, otherwise mpf(worker, files) runs convert with bound target and keep in parallel. Return 0.

## Constraints
 with the annotations future import; stdlib: argparse, functools, pathlib. External dh: cprint(msg, optional color kwarg) prints a styled message; get_files(path, ext) lists matching files; mpf maps a worker over items in parallel; unique_path(path) returns a non-existent numbered variant. Third-party: fontTools.ttLib (TTFont, newTable).
"""

from __future__ import annotations
import argparse
from functools import partial
from pathlib import Path

from dh import cprint, get_files, mpf, unique_path
from fontTools.ttLib import TTFont, newTable


CWD = Path.cwd()
SOURCE_EXTS: list[str] = [".otf", ".ttf", ".woff", ".woff2"]
TARGETS: list[str] = ["woff", "woff2", "ttf"]


def outlines_to_truetype(font: TTFont) -> None:
    """Rebuild CFF/CFF2 outlines as TrueType quadratic glyf outlines."""

    from fontTools.pens.ttGlyphPen import TTGlyphPen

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

    parser = argparse.ArgumentParser(description="Convert .otf/.ttf/.woff/.woff2 files in the current directory.")
    parser.add_argument("-t", "--target", required=True, choices=TARGETS, help="output format: woff, woff2, or ttf")
    parser.add_argument("-k", "--keep", action="store_true", help="keep source files after successful conversion")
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
