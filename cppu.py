#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement cppu.py, a Termux script that runs clang-format in place over source files and reports the total size change.

## Goal
Format every file given as an argument (or every file under the current directory with one of the supported code extensions) using clang-format with LLVM style, then print the overall byte-size delta of the working directory.

## Interface
- EXT: module constant listing ".java", ".c", ".cpp", ".cxx", ".cc", ".h", ".hh", ".hpp", ".hxx", ".js", ".json".
- process_file(path): record dh.gsz(path) before; run ["clang-format", "-i", "--style=LLVM", str(path)] via dh.runcmd(show_output=False); record dh.gsz(path) after; call dh.rrs(path, before, after) to report the per-file change. Any failure is swallowed silently (bare except), leaving no output for that file.
- main() -> None: capture the baseline dh.gsz(Path.cwd()); the file list is the argv Paths, or dh.get_files(cwd, ext=EXT); print "{n} files found" in cyan via dh.cprint. Exactly one file: process it then sys.exit(1). Otherwise dh.mpf(process_file, files) (parallel map), then print "space change: {dh.fsz(baseline - end size)}".
- Entry: raise SystemExit(main()).

## Known Issues
Single-file success exits 1. Corrected behavior: exit 0 after processing, matching the multi-file path's success semantics.

## Constraints
dh helpers: gsz(path) recursive size in bytes; fsz(n) human-readable size string; rrs(path, before, after) size-change reporter; get_files(root, ext=[...]); mpf parallel map; runcmd(cmd, show_output=False) -> (rc, stdout, stderr); cprint(text, color=...). ; from __future__ import annotations; stdlib pathlib and sys plus dh; clang-format must be on PATH.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import cprint, fsz, get_files, gsz, mpf, rrs, runcmd


EXT = [".java", ".c", ".cpp", ".cxx", ".cc", ".h", ".hh", ".hpp", ".hxx", ".js", ".json"]


def process_file(path):
    path = Path(path)
    before = gsz(path)
    try:
        runcmd(["clang-format", "-i", "--style=LLVM", str(path)], show_output=False)
        after = gsz(path)
        rrs(path, before, after)
        del before, after
        return
    except:
        del before, after
        return


def main() -> None:
    files: list = []
    cwd = Path.cwd()
    before = gsz(cwd)
    args = sys.argv[1:]
    files = [Path(arg) for arg in args] if args else get_files(cwd, ext=EXT)
    all_count = len(files)
    cprint(f"{all_count} files found", color="cyan")
    if all_count == 1:
        process_file(files[0])
        sys.exit(1)
    mpf(process_file, files)
    after = gsz(cwd)
    dsz = before - after
    print(f"space change: {fsz(dsz)}")


if __name__ == "__main__":
    raise SystemExit(main())
