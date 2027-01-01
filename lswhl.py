#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a wheel inspector for Termux: list the .whl files in the current directory, highlight those that declare entry points, and optionally folderize them by entry-point presence and by purity.

## Interface
- has_entry_point(whl_path: Path) -> bool: open the wheel as a zip; for every member ending in .dist-info/entry_points.txt decode utf-8 errors=replace and scan lines; the wheel has an entry point when any line is non-blank, is not a comment starting with # or a group header starting with [, and contains an equals sign.
- is_pure(whl_path: Path) -> bool: in the wheel filename the last two dash-separated fields of the stem are the abi and platform tags; pure means abi tag "none" and platform tag "any".
- parse_args(): argparse, description "List and sort wheels."; flags -f/--folderize and -p/--pure, both store_true.
- main() -> None. Constants HIGHLIGHT = (206, 236, 132) and DIM = (90, 90, 90) as RGB tuples for dh.cprint.

## Behavior & Invariants
Wheels are sorted Path().glob("*.whl") in the cwd. None found: cprint "No .whl files found in the current directory." in DIM and return. Per wheel compute has_entry_point and is_pure; zipfile.BadZipFile prints "<name> (invalid wheel)" in DIM and skips. Otherwise cprint the name in HIGHLIGHT when it has an entry point, DIM when not. With -f move into with/ or without/; with -p into pure/ or nonpure/; both flags nest (for example with/pure/). Targets are created with mkdir(parents=True, exist_ok=True), then shutil.move. zipfile and typing.TYPE_CHECKING may be imported lazily.

## Constraints
; from __future__ import annotations; stdlib argparse/pathlib/shutil/typing/zipfile; external dh.cprint(text, color=(r, g, b)) prints colorized text.
"""

from __future__ import annotations
import argparse
from pathlib import Path
import shutil
from typing import TYPE_CHECKING

from dh import cprint


HIGHLIGHT: tuple[int, int, int] = (206, 236, 132)
DIM: tuple[int, int, int] = (90, 90, 90)  # adjust to whatever "dim" should look like in your terminal


def has_entry_point(whl_path: Path) -> bool:

    import zipfile

    with zipfile.ZipFile(whl_path) as zf:
        for name in zf.namelist():
            if not name.endswith(".dist-info/entry_points.txt"):
                continue
            text = zf.read(name).decode("utf-8", errors="replace")
            for line in text.splitlines():
                line = line.strip()
                # skip blanks, comments, and group headers like [console_scripts]
                if not line or line.startswith(("#", "[")) or "=" not in line:
                    continue
                return True
    return False


def is_pure(whl_path: Path) -> bool:
    # Wheel filename: name-version[-build]-pytag-abitag-plattag.whl
    # Pure Python wheels have abi tag "none" and platform tag "any".
    abi_tag, plat_tag = whl_path.stem.split("-")[-2:]
    return abi_tag == "none" and plat_tag == "any"


def parse_args():

    parser = argparse.ArgumentParser(description="List and sort wheels.")
    parser.add_argument(
        "-f",
        "--folderize",
        action="store_true",
        help="move wheels into 'with/' and 'without/' folders based on entry points",
    )
    parser.add_argument("-p", "--pure", action="store_true", help="move wheels into 'pure/' and 'nonpure/' folders")
    return parser.parse_args()


def main() -> None:

    import zipfile

    args = parse_args()
    wheels = sorted(Path().glob("*.whl"))
    if not wheels:
        cprint("No .whl files found in the current directory.", color=DIM)
        return

    for whl in wheels:
        try:
            matched = has_entry_point(whl)
            pure = is_pure(whl)
        except zipfile.BadZipFile:
            cprint(f"{whl.name} (invalid wheel)", color=DIM)
            continue

        color = HIGHLIGHT if matched else DIM
        cprint(whl.name, color=color)

        if not (args.folderize or args.pure):
            continue

        target = Path()
        if args.folderize:
            target = target / ("with" if matched else "without")
        if args.pure:
            target = target / ("pure" if pure else "nonpure")

        target.mkdir(parents=True, exist_ok=True)
        shutil.move(str(whl), str(target / whl.name))


if __name__ == "__main__":
    raise SystemExit(main())
