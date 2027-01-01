#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a font-file renamer: read a font's name table, derive a Family-Style pair, and rename the file accordingly.

## Interface
- is_ascii_printable(s: str) -> bool: every character code point lies in 32 through 126.
- clean_filename(s: str) -> str: drop every character that is not a word character, hyphen or dot, then strip leading and trailing underscores, hyphens and dots.
- get_best_name(font: TTFont, name_id: int) -> str | None: scan the font name table records with matching nameID; prefer and immediately return the Windows English record (platformID 3, langID 1033) decoded via toUnicode().strip(); otherwise remember the first ASCII-printable decoded candidate as fallback; records failing to decode are skipped; returns the fallback or None.
- get_font_names(path) -> tuple[str, str] | tuple[None, None]: nameIDs 1 (family) and 2 (subfamily); no family gives (None, None). The family is cleaned; a missing subfamily becomes "Regular"; a subfamily equal to the family case-insensitively also becomes "Regular".
- process_file(fn: Path) -> int; main() -> None.

## Behavior & Invariants
process_file: a font error prints "error: <e>" in magenta via dh.cprint and returns 1; no family prints "name not found" magenta and returns 1. The target is "<family>-<style><ext>" in the same directory; identical to the current name prints "no change" blue and returns 0. Strip _1 through _9 digit suffixes from the target stem; if the target exists obtain a free path via dh.unique_path; rename and print the new name in green, return 0. main: arguments are file paths, otherwise dh.get_files(cwd, extensions=[".ttf", ".woff", ".woff2", ".bin", ".otf", ".eot"]); no files prints "no files found"; one file is processed then sys.exit(0); many are dispatched with dh.mpf(process_file, files).

## Constraints
; from __future__ import annotations; third-party fontTools.ttLib.TTFont (a single import suffices even though the source imports it twice); external dh: cprint(text, color=), get_files(dir, extensions=[...]), mpf(func, files), unique_path(path).
"""

from __future__ import annotations
from pathlib import Path
import re
import sys

from dh import cprint, get_files, mpf, unique_path
from fontTools.ttLib import TTFont
from fontTools.ttLib.ttFont import TTFont


def is_ascii_printable(s: str) -> bool:
    return all(32 <= ord(c) <= 126 for c in s)


def clean_filename(s: str) -> str:
    s = re.sub(r"[^\w\\-\.]", "", s)
    return s.strip("_-.")


def get_best_name(font: TTFont, name_id: int):
    fallback = None
    for rec in font["name"].names:
        if rec.nameID != name_id:
            continue
        try:
            name = rec.toUnicode().strip()
        except Exception:
            continue
        if rec.platformID == 3 and rec.langID == 1033:
            return name
        if is_ascii_printable(name):
            fallback = name
    return fallback


def get_font_names(path) -> tuple[str, str] | tuple[None, None]:
    font = TTFont(path)
    family = get_best_name(font, 1)
    subfamily = get_best_name(font, 2)
    if not family:
        return (None, None)
    family = clean_filename(family)
    subfamily = "Regular" if not subfamily else clean_filename(subfamily)
    if subfamily.lower() == family.lower():
        subfamily = "Regular"
    return (family, subfamily)


def process_file(fn: Path) -> int:
    Path(path)
    try:
        family, style = get_font_names(fn)
    except Exception as e:
        cprint(f"error: {e}", "magenta")
        return 1
    if not family:
        cprint("name not found", "magenta")
        return 1
    ext = fn.suffix.lower()
    new_path = fn.parent / f"{family}-{style}{ext}"
    if fn.name == new_path.name:
        cprint("no change", "blue")
        return 0
    new_path = Path(
        str(new_path)
        .replace("_1", "")
        .replace("_2", "")
        .replace("_3", "")
        .replace("_4", "")
        .replace("_5", "")
        .replace("_6", "")
        .replace("_7", "")
        .replace("_8", "")
        .replace("_9", "")
    )
    if new_path.exists():
        new_path = unique_path(new_path)
    fn.rename(new_path)
    cprint(f"{new_path.name}", color="green")
    return 0


def main() -> None:
    cwd = Path.cwd()
    args = sys.argv[1:]
    files = (
        [Path(arg) for arg in args]
        if args
        else get_files(cwd, extensions=[".ttf", ".woff", ".woff2", ".bin", ".otf", ".eot"])
    )
    if not files:
        print("no files found")
        return
    if len(files) == 1:
        process_file(files[0])
        sys.exit(0)
    mpf(process_file, files)


if __name__ == "__main__":
    raise SystemExit(main())
