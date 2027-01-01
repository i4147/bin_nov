#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Syntax-check C and C++ sources with clang/clang++ in parallel, printing an ok or error line per file.

## Interface
Module constants: c_files = {".c", ".h", ".inc"}; cpp_files = {".cpp", ".cc", ".cxx", ".hpp", ".hpp11", ".hh", ".hxx"}.
- def validate_cpp(path: Path) -> tuple: pick clang for c_files suffixes and clang++ for cpp_files suffixes, run "<compiler> -fsyntax-only <path>", and return (path, returncode, stdout, stderr).
- Entry (under the main guard): input files are the positional sys.argv[1:] paths, or dh.get_files(cwd, ext=[...]) collecting the C/C++ extensions. Run validate_cpp over a spawn-context multiprocessing Pool of 8 workers, keeping at most 8 uncollected futures in a deque so results are collected as they finish; per result print, via dh.cprint, "[OK MARK] : {name} is ok" in cyan or "[ERR MARK] : {name} has error" in white, keyed on the recorded return code of the syntax check (non-zero means error).

## Behavior
Files that are neither C nor C++ suffixes produce no compiler command and must not crash the run.

## Constraints
; from __future__ import annotations; stdlib collections.deque, multiprocessing.get_context, pathlib, sys; dh.get_files and dh.cprint; the compiler call goes through an (rc, stdout, stderr) subprocess helper in the dh.runcmd style.

## Known Issues
The source builds the compiler command as a plain string literal (the path is never interpolated) and calls an undefined run_command, so no check can ever run; the extension list also passes hpp11 without a leading dot. Fixed behavior: interpolate the real path, run through the (rc, stdout, stderr) helper, and use .hpp11 consistently with cpp_files.
"""

from __future__ import annotations
from collections import deque
from multiprocessing import get_context
from pathlib import Path
import sys

from dh import cprint, get_files, runcmd


c_files = {".c", ".h", ".inc"}
cpp_files = {".cpp", ".cc", ".cxx", ".hpp", ".hpp11", ".hh", ".hxx"}


def validate_cpp(path: Path) -> tuple[bool, str]:
    cmd = ""
    if path.suffix in c_files:
        cmd = ["clang", "-fsyntax-only", str(path)]
    if path.suffix in cpp_files:
        cmd = ["clang++", "-fsyntax-only", str(path)]
    ret, txt, err = runcmd(cmd)
    return (path, ret, txt, err)


if __name__ == "__main__":
    args = sys.argv[1:]
    cwd = Path.cwd()
    files = (
        [Path(p) for p in args]
        if args
        else get_files(cwd, ext=[".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".inc", "hpp11"])
    )
    results = []
    with get_context("spawn").Pool(8) as pool:
        pending = deque()
        for f in files:
            pending.append(pool.apply_async(validate_cpp, (f,)))
            if len(pending) > 8:
                results.append(pending.popleft().get())
        while pending:
            results.append(pending.popleft().get())
    for result in results:
        if int(result[1]) == 2:
            cprint(f"[✖] : {result[0].name} has error", color="white")
        else:
            cprint(f"[✅] : {result[0].name} is ok", color="cyan")
