#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations

import sys
from pathlib import Path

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
