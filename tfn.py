#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a font-file renamer that reads family and style from font metadata and renames font files to Family-Style.ext, dry-run by default.

## Goal
Walk the current directory recursively, find files whose extension is a known font extension (dh.FONTEXT, for example .ttf and .otf), extract the family name (nameID 1) and subfamily (nameID 2) from the font's name table, and rename each file to "{Family}-{Style}{ext}" with sanitized components. Dry-run by default; -w applies changes.

## Interface
STYLE_MAPPING, insertion-ordered: normal and regular to Regular; bold to Bold; italic to Italic; "bold italic" and "bolditalic" to BoldItalic; semibold to SemiBold; light to Light; thin to Thin; black to Black; medium to Medium; "ultra light" to UltraLight; "extra bold" to ExtraBold; condensed to Condensed; extended to Extended; narrow to Narrow.
- get_font_name_and_style(font_path) -> (family or None, style or None): fontTools.ttLib.TTFont; decode each name record's string as UTF-16-BE ignoring errors and strip it; nameID 1 gives the family, nameID 2 the subfamily; a missing name table returns (None, None). Style: scan STYLE_MAPPING in order and use the first key contained in the lowercased subfamily; when nothing matched and the subfamily is not literally "regular", use the raw subfamily name as the style; otherwise "Regular". Read errors print "  Warning: Could not read {name}: {e}" and return (None, None).
- sanitize_filename(name) -> str: empty input returns "Unknown"; characters outside alphanumerics, hyphen, underscore, and space become underscores; spaces become underscores; leading and trailing underscores are stripped; runs of underscores collapse to one.
- rename_font_file(font_path: Path, apply: bool = False) -> tuple[str | None, str | None]: no family prints "  Skipping {name}: Could not extract font family name" and returns (None, None); a target identical to the current name prints "  {name} -> already has correct name" and returns (None, None); an existing target is disambiguated with dh.unique_path; with apply, rename and return (old, new) — rename errors print "  Error renaming {name}: {e}" and return (None, None); without apply return (old, new) without touching disk.
- process_directory(directory: Path, recursive: bool = True, apply: bool = False) -> int: iterdir; font-extension files go through rename_font_file, printing "  {old} -> {new}" or "  [DRY-RUN] {old} -> {new}", counting toward the return value; subdirectories recurse when recursive.
- main() -> None. Entry: raise SystemExit(main()).

## CLI contract
argparse (RawDescriptionHelpFormatter with an examples epilog): -w/--write (store_true): apply the renames, default is dry-run; --no-recursive (store_true): do not process subdirectories. Banner: "Applying renames..." or "Dry-run mode (no changes will be made). Use -a to apply." plus a blank line. Footer: "{count} font file(s) renamed." or "{count} font file(s) would be renamed." plus "Use -a or --apply to apply these changes.".

## Known Issues
The dry-run banner, footer, and epilog reference -a/--apply, flags that do not exist; the real flag is -w/--write. Fixed behavior: all user-facing hints reference -w/--write.

## Constraints
; from __future__ import annotations. Stdlib: argparse, pathlib. Third-party exactly: dh (FONTEXT, a membership-testable collection of font extensions; unique_path(path) returning a non-existing sibling path), fontTools.ttLib (TTFont(font_path), font.get("name"), the name table's .names records with .nameID and bytes .string, font.close(); imported inside get_font_name_and_style).
"""

from __future__ import annotations
import argparse
from pathlib import Path

from dh import FONTEXT, unique_path


STYLE_MAPPING = {
    "normal": "Regular",
    "regular": "Regular",
    "bold": "Bold",
    "italic": "Italic",
    "bold italic": "BoldItalic",
    "bolditalic": "BoldItalic",
    "semibold": "SemiBold",
    "light": "Light",
    "thin": "Thin",
    "black": "Black",
    "medium": "Medium",
    "ultra light": "UltraLight",
    "extra bold": "ExtraBold",
    "condensed": "Condensed",
    "extended": "Extended",
    "narrow": "Narrow",
}


def get_font_name_and_style(font_path):
    from fontTools.ttLib import TTFont

    font_path.suffix.lower()
    try:
        font = TTFont(font_path)
        name_table = font.get("name")
        if not name_table:
            return (None, None)
        family_name = subfamily_name = None
        for record in name_table.names:
            name_str = record.string.decode("utf-16-be", errors="ignore").strip()
            if not name_str:
                continue
            if record.nameID == 1:
                family_name = name_str
            elif record.nameID == 2:
                subfamily_name = name_str
        font.close()
        style = "Regular"
        if subfamily_name:
            subfamily_lower = subfamily_name.lower().strip()
            for key, value in STYLE_MAPPING.items():
                if key in subfamily_lower:
                    style = value
                    break
            if style == "Regular" and subfamily_name.lower() != "regular":
                style = subfamily_name
        return (family_name, style)
    except Exception as e:
        print(f"  Warning: Could not read {font_path.name}: {e}")
        return (None, None)


def sanitize_filename(name) -> str:
    if not name:
        return "Unknown"
    sanitized = "".join(c if c.isalnum() or c in ("-", "_", " ") else "_" for c in name)
    sanitized = sanitized.replace(" ", "_").strip("_")
    while "__" in sanitized:
        sanitized = sanitized.replace("__", "_")
    return sanitized


def rename_font_file(font_path: Path, apply: bool = False) -> tuple[str | None, str | None]:
    family_name, style = get_font_name_and_style(font_path)
    if not family_name:
        print(f"  Skipping {font_path.name}: Could not extract font family name")
        return (None, None)
    family_name = sanitize_filename(family_name)
    style = sanitize_filename(style)
    ext = font_path.suffix
    new_name = f"{family_name}-{style}{ext}"
    new_path = font_path.parent / new_name
    if font_path == new_path:
        print(f"  {font_path.name} -> already has correct name")
        return (None, None)
    if new_path.exists():
        new_path = unique_path(new_path)
        new_name = new_path.name
    if apply:
        try:
            font_path.rename(new_path)
            return (font_path.name, new_name)
        except Exception as e:
            print(f"  Error renaming {font_path.name}: {e}")
            return (None, None)
    else:
        return (font_path.name, new_name)


def process_directory(directory: Path, recursive: bool = True, apply: bool = False) -> int:
    directory = Path(directory)
    renamed_count = 0
    for item in directory.iterdir():
        if item.is_file() and item.suffix.lower() in FONTEXT:
            original_name, new_name = rename_font_file(item, apply)
            if original_name and new_name:
                if apply:
                    print(f"  {original_name} -> {new_name}")
                else:
                    print(f"  [DRY-RUN] {original_name} -> {new_name}")
                renamed_count += 1
        elif item.is_dir() and recursive:
            renamed_count += process_directory(item, recursive, apply)
    return renamed_count


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Rename font files based on their internal metadata",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s
  %(prog)s -a
  %(prog)s --apply
        """,
    )
    parser.add_argument("-w", "--write", action="store_true", help="Apply the renames (default is dry-run)")
    parser.add_argument("--no-recursive", action="store_true", help="Don't process subdirectories")
    args = parser.parse_args()
    cwd = Path.cwd()
    if args.write:
        print("Applying renames...")
    else:
        print("Dry-run mode (no changes will be made). Use -a to apply.\n")
    renamed_count = process_directory(cwd, recursive=not args.no_recursive, apply=args.write)
    if args.write:
        print(f"\n{renamed_count} font file(s) renamed.")
    else:
        print(f"\n{renamed_count} font file(s) would be renamed.")
        print("Use -a or --apply to apply these changes.")


if __name__ == "__main__":
    raise SystemExit(main())
