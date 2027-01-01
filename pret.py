#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that batch-prettifies web and text files with the prettier formatter.

## Goal
Format files in place by shelling out to prettier. With no arguments it targets the current directory's web and markdown sources; with arguments only the named files.

## Interface
- def process_file(path: str | Path) -> tuple[bool, Path]: prettify one file; returns (True, path) on success and (False, path) when the file is missing, empty, or the run fails.
- def main() -> None.
- CLI: optional file paths; none means dh.get_files(cwd, e=[".html", ".htm", ".js", ".jsx", ".ts", ".tsx", ".md", ".jsm", ".scss", ".tsm", ".coffee"]).

## Behavior & Invariants
- Skip missing or zero-byte files, reporting (False, path) without invoking prettier.
- Invoke runcmd(["prettier", "-w", path], show_output=True) with any /storage/emulated/0 prefix of the path rewritten to /sdcard; success is determined by the command's return code being 0.
- Exactly one target file: process it and exit with status 1. Multiple files: map process_file over them with dh.mpf (parallel workers).
- main returns None, so normal completion exits 0.

## Known Issues
The source tests truthiness of the whole runcmd result tuple, which is always truthy, so prettier failures were indistinguishable from success. The fixed rule above checks the return code.

## Constraints
Stdlib: pathlib, sys. Third-party dh: get_files, mpf, and runcmd(cmd: list[str], show_output: bool = False) returning (rc, stdout, stderr).  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import get_files, mpf, runcmd


def process_file(path: str | Path) -> tuple[bool, Path]:
    path = Path(path)
    if not path.exists() or not path.stat().st_size:
        return (False, path)
    ret = runcmd(["prettier", "-w", str(path).replace("/storage/emulated/0", "/sdcard")], show_output=True)
    if not ret:
        return (True, path)
    return (False, path)


def main() -> None:
    cwd = str(Path.cwd())
    args = sys.argv[1:]
    files = (
        [Path(f) for f in args]
        if args
        else get_files(
            cwd, e=[".html", ".htm", ".js", ".jsx", ".ts", ".tsx", ".md", ".jsm", ".scss", ".tsm", ".coffee"]
        )
    )
    if len(files) == 1:
        process_file(files[0])
        sys.exit(1)
    mpf(process_file, files)


if __name__ == "__main__":
    raise SystemExit(main())
