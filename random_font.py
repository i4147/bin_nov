#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux script that installs a randomly chosen large non-italic woff2 font as the terminal font.

## Goal
Pick a random eligible font from /sdcard/font and move its converted TTF into ~/.termux/font.ttf, replacing the current terminal font.

## Interface
- def convert_with_fonttools(src, dst) -> None: lazily import fontTools.ttLib.woff2 and call woff2.decompress(src, dst); any exception is swallowed and the function returns.
- def main() -> None; no CLI arguments.

## Behavior & Invariants
- Destination: Path.home() / ".termux" / "font.ttf"; delete it first when it exists.
- Candidates: /sdcard/font/*.woff2 whose name does not contain "italic" and whose size exceeds 400000 bytes.
- Choose index = secrets.randbelow(len(files)); this requires at least one candidate (an empty selection raises ValueError). Print "<indx>/<numfiles> -> <src.name> selected".
- If a TTF with the same stem already exists beside the chosen source, rename it onto the destination. When no converted TTF exists, nothing is installed and the destination stays absent.
- convert_with_fonttools is public API but is not invoked by main.

## Spec Gaps
Whether main should perform the woff2-to-TTF conversion itself when no sibling TTF exists is unspecified.

## Constraints
Stdlib: pathlib, secrets. Third-party fontTools: ttLib.woff2.decompress(src, dst).  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path
import secrets


def convert_with_fonttools(src, dst):

    from fontTools.ttLib import woff2

    try:
        woff2.decompress(src, dst)
    except Exception as e:
        return


def main():
    source_dir = Path("/sdcard/font")
    dst = Path.home() / ".termux" / "font.ttf"
    if dst.exists():
        dst.unlink()
    files = [p for p in source_dir.glob("*.woff2") if "italic" not in p.name and p.stat().st_size > 400_000]
    numfiles = len(files)
    indx = secrets.randbelow(numfiles)
    src = files[indx]
    print(f"{indx}/{numfiles} -> {src.name} selected")
    ttf_path = src.with_suffix(".ttf")
    if ttf_path.exists():
        ttf_path.rename(dst)


if __name__ == "__main__":
    raise SystemExit(main())
