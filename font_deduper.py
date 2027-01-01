#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Find fonts sharing a PostScript name and keep only the largest copy.

## Goal
Walk "." recursively (os.walk), group .ttf/.woff/.woff2 files (FONT_EXT = (".ttf", ".woff2", ".woff")) by the PostScript name from their name table, keep the larger file of each duplicate pair, and delete the losers with os.remove unless DRY_RUN is set; summary "--- Scan Complete: Processed {n} fonts. Found {d} duplicates ---".

## Interface
Constants: DRY_RUN: bool (must default True — see Known Issues); FONT_EXT: the three extensions.
- get_font_ps_name(file_path: Path) -> str | None: lazily imports fontTools.ttLib.TTFont; opens TTFont(path, fontNumber=0, lazy=True); the PostScript name is name-table getDebugName(6), falling back to getDebugName(4) then getDebugName(1); closes the font; returns the stripped name or None; any exception → None.
- main() -> None.

## Behavior
Per candidate: unreadable metadata → "⚠️ Skipped (could not read metadata): {path}" and skip; size = st_size. The first sighting records (path, size). For a repeated PostScript name the larger file wins: the loser joins the duplicate list and "🏷️ Duplicate '{ps}': Keeping {winner} ({bytes} bytes) over {loser} ({bytes} bytes)" prints. Afterward DRY_RUN prints "[DRY-RUN] No files were deleted. Files marked for removal:" with "  - {dup}" lines plus a hint about flipping DRY_RUN; otherwise "Deleting duplicate fonts..." then "❌ Deleted: {dup}" per removal or "📁 Error deleting {dup}: {e}".

## Constraints
Shebang and annotations future import; stdlib: os, pathlib, typing; third-party fontTools.ttLib only (TTFont; name-table getDebugName ids 6, 4, 1).

## Known Issues
The source ships DRY_RUN = False, deleting duplicates by default even though its own hint assumes a True default; the correct default is True (preview, no deletion).
"""

from __future__ import annotations
import os
from pathlib import Path
from typing import TYPE_CHECKING


DRY_RUN: bool = False
FONT_EXT: tuple[str, str, str] = (".ttf", ".woff2", ".woff")


def get_font_ps_name(file_path: Path) -> str | None:

    from fontTools.ttLib import TTFont

    try:
        font = TTFont(file_path, fontNumber=0, lazy=True)
        name_table = font["name"]
        ps_name = name_table.getDebugName(6)
        if not ps_name:
            ps_name = name_table.getDebugName(4) or name_table.getDebugName(1)
        font.close()
        return ps_name.strip() if ps_name else None
    except Exception:
        return None


def main() -> None:

    seen_fonts = {}
    duplicates = []
    print("Scanning directories recursively...")
    font_count = 0
    for root, dirs, files in os.walk("."):
        for file_name in files:
            if file_name.lower().endswith(FONT_EXT):
                font_count += 1
                file_path = Path(root).joinpath(file_name)
                ps_name = get_font_ps_name(file_path)
                if not ps_name:
                    print(f"⚠️ Skipped (could not read metadata): {file_path}")
                    continue
                file_size = Path(file_path).stat().st_size
                if ps_name in seen_fonts:
                    existing_path, existing_size = seen_fonts[ps_name]
                    if file_size > existing_size:
                        duplicates.append(existing_path)
                        seen_fonts[ps_name] = (file_path, file_size)
                        print(
                            f"🏷️ Duplicate '{ps_name}': Keeping {file_path} ({file_size} bytes) over {existing_path} ({existing_size} bytes)"
                        )
                    else:
                        duplicates.append(file_path)
                        print(
                            f"🏷️ Duplicate '{ps_name}': Keeping {existing_path} ({existing_size} bytes) over {file_path} ({file_size} bytes)"
                        )
                else:
                    seen_fonts[ps_name] = (file_path, file_size)
    print(f"\n--- Scan Complete: Processed {font_count} fonts. Found {len(duplicates)} duplicates ---")
    if DRY_RUN:
        print("[DRY-RUN] No files were deleted. Files marked for removal:")
        for dup in duplicates:
            print(f"  - {dup}")
        print(
            "\n👉 To permanently delete these files, open the script and change 'DRY_RUN = True' to 'DRY_RUN = False'."
        )
    else:
        print("Deleting duplicate fonts...")
        for dup in duplicates:
            try:
                os.remove(dup)
                print(f"❌ Deleted: {dup}")
            except Exception as e:
                print(f"📁 Error deleting {dup}: {e}")


if __name__ == "__main__":
    raise SystemExit(main())
