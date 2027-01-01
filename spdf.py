#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement spdf.py, a CLI that shrinks PDF files in place with Ghostscript at screen quality, processing single files directly or batches in parallel.

## Goal
For each target PDF, render a compressed copy beside it via gs, keep it only when smaller, delete it otherwise, and report per-file and total space savings.

## Interface
- MAX_WORKERS = 4 (module constant).
- process_file(path: Path) -> None: compress one PDF in place.
- main() -> None: CLI dispatch.
Script entry: run main() and exit with its return.

## Behavior and Invariants
- Targets: argv paths, else dh.get_files(cwd, ext=[".pdf"]).
- One target: process it, then exit 0 immediately. Multiple: snapshot dh.gsz(cwd), run dh.mpf(process_file, files) (parallel map), print the freed total via dh.fsz when nonzero.
- process_file works through a sibling temp file named temp_gs_<original name>. It prints the file name with Before and its dh.fsz size, then runs runcmd (dh.runcmd, show_output=True) with gs arguments: BATCH, sRGB color conversion, bicubic downsampling for color, gray, and mono images at 70 DPI each, compatibility 1.4, downsampling enabled for all image types, no embedded fonts, no transparency, NOPAUSE, Optimize, PDFSETTINGS /screen, subset fonts, pdfwrite device, output to the temp path, input last.
- When the temp file exists and is non-empty, print After with its size; when strictly smaller than the original, replace the original with it and print a Saved line with the sign-prefixed freed amount; otherwise print original file is smaller and delete the temp file (missing_ok tolerated).

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib: pathlib, sys. External dh names exactly: fsz, get_files, gsz, mpf, runcmd. Keep the constant and two-function structure.

## Known Issues
MAX_WORKERS is declared but never consulted (dh.mpf uses its own worker count); keep it defined for compatibility. The original entry also wrapped the exit value in a second SystemExit, forcing status 1; exit with main's return directly.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import fsz, get_files, gsz, mpf, runcmd


MAX_WORKERS = 4


def process_file(path: Path) -> None:
    path = Path(path)
    temp_gs = path.with_name(f"temp_gs_{path.name}")
    size_before = path.stat().st_size
    print(f"{path.name} Before : {fsz(size_before)}")
    gs_cmd = [
        "gs",
        "-dBATCH",
        "-dColorConversionStrategy=/sRGB",
        "-dColorImageDownsampleType=/Bicubic",
        "-dColorImageResolution=70",
        "-dCompatibilityLevel=1.4",
        "-dDownsampleColorImages=true",
        "-dDownsampleGrayImages=true",
        "-dDownsampleMonoImages=true",
        "-dEmbedAllFonts=false",
        "-dGrayImageDownsampleType=/Bicubic",
        "-dGrayImageResolution=70",
        "-dHaveTransparency=false",
        "-dMonoImageDownsampleType=/Bicubic",
        "-dMonoImageResolution=70",
        "-dNOPAUSE",
        "-dOptimize=true",
        "-dPDFSETTINGS=/screen",
        "-dSubsetFonts=true",
        "-sDEVICE=pdfwrite",
        f"-sOutputFile={temp_gs}",
        str(path),
    ]
    runcmd(gs_cmd, show_output=True)
    if temp_gs.exists():
        size_after = temp_gs.stat().st_size
        if size_after:
            print(f"{path.name} After  : {fsz(size_after)}")
            diff = size_before - size_after
            sign = "-" if diff >= 0 else "+"
            if size_after < size_before:
                temp_gs.replace(path)
                print(f"Saved  : {sign}{fsz(diff)}")
            else:
                print("original file is smaller")
                temp_gs.unlink(missing_ok=True)


def main() -> None:
    cwd = Path.cwd()
    before = gsz(cwd)
    args = sys.argv[1:]
    files = [Path(p) for p in args] if args else get_files(cwd, ext=[".pdf"])
    if len(files) == 1:
        process_file(files[0])
        sys.exit(0)
    mpf(process_file, files)
    after = gsz(cwd)
    dsz = before - after
    if dsz:
        print(f"space freed : {fsz(dsz)}")


if __name__ == "__main__":
    raise SystemExit(main())
