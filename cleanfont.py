#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a CLI that removes CJK glyphs from font files in place and re-subsets base64-embedded fonts found inside CSS and HTML text files.

## Goal
For every target (default "."): font files (.ttf, .otf, .woff, .woff2) are subsetted in place, dropping every CJK code point; text files (.css, .min.css, .html, .htm) have their embedded data-URI fonts re-subsetted the same way. Per-file errors are reported but never abort the run.

## Interface
- Constants: FONT_EXTS = {".ttf", ".otf", ".woff", ".woff2"}; TEXT_EXTS = {".css", ".min.css", ".html", ".htm"}; FONT_MIME = {"ttf": "font/ttf", "otf": "font/otf", "woff": "font/woff", "woff2": "font/woff2"} (kept for import compatibility); CJK_BLOCKS, the ordered inclusive code-point ranges treated as CJK: 2E80-2EFF, 2F00-2FDF, 3000-303F, 31C0-31EF, 3200-32FF, 3300-33FF, 3400-4DBF, 4E00-9FFF, F900-FAFF, FE30-FE4F, FF00-FFEF, 20000-2A6DF, 2A700-2EBEF, 2F800-2FA1F, 30000-323AF.
- is_cjk(cp) -> bool: any CJK_BLOCKS range contains the code point.
- make_options(): fontTools.subset.Options with layout_features=["*"], name_IDs=["*"], name_languages=["*"], notdef_outline=True, recommended_glyphs=True, glyph_names=True.
- subset_font_data(data: bytes, ext: str) -> bytes | None: writes the bytes to a temp file (prefix ".cleanfont-", suffix ".{ext}"), loads it with those options, reads getBestCmap, and keeps the sorted non-CJK code points; returns None when nothing would be dropped; otherwise subsets, saves to a second temp file, and returns its bytes; both temp files are always cleaned up.
- process_text_file(path: str) -> bool: matches CSS url(...) data-URI fonts and HTML src/href data-URI fonts (case-insensitive regexes over base64 payloads); each payload is decoded, re-subsetted with the mime-derived extension (woff2, woff, ttf, else otf), and re-encoded preserving the original quote and prefix; failed conversions leave the original match untouched; when anything changed, write the text atomically via dh.atomic_write preserving the file's mode, print "{path}: cleaned embedded fonts", return True; otherwise return False.
- subset_inplace(path: str) -> None: with no CJK code points print "{path}: no CJK glyphs, skipping" and return; otherwise print "{path}: keeping {kept:,} code points (dropping {dropped:,})", subset, save to a temp file created in the file's own directory, and install it via dh.atomic_write(path, bytes, format="bytes", mode_from=path); font handle and temp files are always released.
- collect_targets(args: list) -> list: empty args mean ["."]; directories are walked with os.walk collecting names whose lowercase extension is in FONT_EXTS or TEXT_EXTS; everything is deduplicated by os.path.realpath preserving first occurrence; non-directories are appended as given.
- main(argv: list) -> int: no targets print "no font or text files found" to stderr and return 1; each file dispatches by lowercase extension (fonts to subset_inplace, text to process_text_file); exceptions print "{p}: ERROR: {e}" to stderr and count as failures; return 1 if any failures else 0. Entry: sys.exit(main(sys.argv[1:])).

## Behavior & Invariants
- Fonts are never rewritten when no CJK code point would be removed; embedded fonts whose re-subset is None are left byte-identical.
- All temp files carry the ".cleanfont-" prefix and are removed even on failure.

## Constraints
 Stdlib plus fontTools (subset module: Options, load_font, Subsetter with populate(unicodes=...) and subset, save_font) and dh.atomic_write — device-side helper called as atomic_write(path, text, encoding="utf-8", mode_from=path) for text and atomic_write(path, data, format="bytes", mode_from=path) for binary; it must write via a temp file plus rename and preserve the mode/permissions of the mode_from path.
"""

from __future__ import annotations
import base64
import contextlib
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

from dh import atomic_write


CJK_BLOCKS: list[tuple[Any, ...]] = [
    (0x2E80, 0x2EFF),
    (0x2F00, 0x2FDF),
    (0x3000, 0x303F),
    (0x31C0, 0x31EF),
    (0x3200, 0x32FF),
    (0x3300, 0x33FF),
    (0x3400, 0x4DBF),
    (0x4E00, 0x9FFF),
    (0xF900, 0xFAFF),
    (0xFE30, 0xFE4F),
    (0xFF00, 0xFFEF),
    (0x20000, 0x2A6DF),
    (0x2A700, 0x2EBEF),
    (0x2F800, 0x2FA1F),
    (0x30000, 0x323AF),
]

FONT_EXTS: set[str] = {".ttf", ".otf", ".woff", ".woff2"}
TEXT_EXTS: set[str] = {".css", ".min.css", ".html", ".htm"}

FONT_MIME: dict[str, str] = {"ttf": "font/ttf", "otf": "font/otf", "woff": "font/woff", "woff2": "font/woff2"}

CSS_URL_RE = re.compile(
    r"url\(\s*(['\"]?)(data:font/(?:ttf|otf|woff|woff2);base64,)([A-Za-z0-9+/=]+)\1\s*\)", re.IGNORECASE
)
HTML_SRC_RE = re.compile(
    r"(src|href)\s*=\s*(['\"])(data:font/(?:ttf|otf|woff|woff2);base64,)([A-Za-z0-9+/=]+)\2", re.IGNORECASE
)


def is_cjk(cp: Any) -> bool:
    return any(lo <= cp <= hi for lo, hi in CJK_BLOCKS)


def make_options():

    from fontTools import subset

    opts = subset.Options()
    opts.layout_features = ["*"]
    opts.name_IDs = ["*"]
    opts.name_languages = ["*"]
    opts.notdef_outline = True
    opts.recommended_glyphs = True
    opts.glyph_names = True
    return opts


def subset_font_data(data: bytes, ext: str) -> bytes | None:

    from fontTools import subset

    opts = make_options()
    fd, tmp = tempfile.mkstemp(prefix=".cleanfont-", suffix=f".{ext}")
    os.close(fd)
    try:
        Path(tmp).write_bytes(data)
        font = subset.load_font(tmp, opts)
        try:
            cmap = font.getBestCmap()
            keep = sorted(cp for cp in cmap if not is_cjk(cp))
            if len(keep) == len(cmap):
                return None
            sub = subset.Subsetter(options=opts)
            sub.populate(unicodes=keep)
            sub.subset(font)
            out_fd, out_tmp = tempfile.mkstemp(prefix=".cleanfont-out-", suffix=f".{ext}")
            os.close(out_fd)
            try:
                subset.save_font(font, out_tmp, opts)
                return Path(out_tmp).read_bytes()
            finally:
                with contextlib.suppress(OSError):
                    os.unlink(out_tmp)
        finally:
            font.close()
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp)


def process_text_file(path: str) -> bool:

    text = Path(path).read_text(encoding="utf-8", errors="replace")
    original = text
    changed = False

    def replace_css(m: re.Match) -> str:

        nonlocal changed

        ext = (
            "woff2"
            if "woff2" in m.group(2)
            else "woff"
            if "woff" in m.group(2)
            else "ttf"
            if "ttf" in m.group(2)
            else "otf"
        )
        try:
            data = base64.b64decode(m.group(3))
            new_data = subset_font_data(data, ext)
            if new_data is None:
                return m.group(0)
            changed = True
            return f"url({m.group(1)}{m.group(2)}{base64.b64encode(new_data).decode('ascii')}{m.group(1)})"
        except Exception:
            return m.group(0)

    def replace_html(m: re.Match) -> str:

        nonlocal changed

        ext = (
            "woff2"
            if "woff2" in m.group(3)
            else "woff"
            if "woff" in m.group(3)
            else "ttf"
            if "ttf" in m.group(3)
            else "otf"
        )
        try:
            data = base64.b64decode(m.group(4))
            new_data = subset_font_data(data, ext)
            if new_data is None:
                return m.group(0)
            changed = True
            return f"{m.group(1)}={m.group(2)}{m.group(3)}{base64.b64encode(new_data).decode('ascii')}{m.group(2)}"
        except Exception:
            return m.group(0)

    text = CSS_URL_RE.sub(replace_css, text)
    text = HTML_SRC_RE.sub(replace_html, text)

    if changed:
        atomic_write(path, text, encoding="utf-8", mode_from=path)
        print(f"{path}: cleaned embedded fonts")
        return True
    return False


def subset_inplace(path: str) -> None:

    from fontTools import subset

    opts = make_options()
    font = subset.load_font(path, opts)
    tmp = None
    try:
        cmap = font.getBestCmap()
        keep = sorted(cp for cp in cmap if not is_cjk(cp))
        dropped = len(cmap) - len(keep)
        if dropped == 0:
            print(f"{path}: no CJK glyphs, skipping")
            return

        print(f"{path}: keeping {len(keep):,} code points (dropping {dropped:,})")
        sub = subset.Subsetter(options=opts)
        sub.populate(unicodes=keep)
        sub.subset(font)

        ext = os.path.splitext(path)[1]
        d = os.path.dirname(os.path.abspath(path)) or "."
        fd, tmp = tempfile.mkstemp(prefix=".cleanfont-", suffix=ext, dir=d)
        os.close(fd)

        subset.save_font(font, tmp, opts)
        font.close()
        font = None

        atomic_write(path, Path(tmp).read_bytes(), format="bytes", mode_from=path)
        tmp = None
    finally:
        if font is not None:
            font.close()
        if tmp is not None and Path(tmp).exists():
            with contextlib.suppress(OSError):
                os.unlink(tmp)


def collect_targets(args: list[Any]):

    if not args:
        args = ["."]
    seen, out = set(), []
    for a in args:
        if Path(a).is_dir():
            for root, _dirs, names in os.walk(a):
                for n in names:
                    ext = os.path.splitext(n)[1].lower()
                    if ext in FONT_EXTS or ext in TEXT_EXTS:
                        p = os.path.join(root, n)
                        rp = os.path.realpath(p)
                        if rp not in seen:
                            seen.add(rp)
                            out.append(p)
        else:
            rp = os.path.realpath(a)
            if rp not in seen:
                seen.add(rp)
                out.append(a)
    return out


def main(argv: list[Any]) -> int:

    files = collect_targets(argv)
    if not files:
        print("no font or text files found", file=sys.stderr)
        return 1

    failures = 0
    for p in files:
        try:
            ext = os.path.splitext(p)[1].lower()
            if ext in FONT_EXTS:
                subset_inplace(p)
            elif ext in TEXT_EXTS:
                process_text_file(p)
        except Exception as e:
            print(f"{p}: ERROR: {e}", file=sys.stderr)
            failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
