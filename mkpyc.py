#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Byte-compile Python files in parallel with compileall and report the total size change.

## Interface
- MAX_QUEUE = 4 (module constant bounding uncollected worker futures).
- def process_file(path) -> bool | None: a nonexistent path returns False; any path containing a .git part returns None; otherwise compileall.compile_file(path, legacy=False, optimize=0) runs and True is returned.
- def main() -> None: imports multiprocessing.get_context inside; before = dh.gsz(cwd); the file list comes from sys.argv[1:] paths or dh.get_files(cwd, ext=[".py"]); process in a spawn-context Pool of 8 workers with a deque holding at most MAX_QUEUE pending results, collecting as it goes; then print "space changed : {sign} {fsz(delta)}" where delta = before - after and the sign is "+" when the tree grew and "-" when it shrank.
dh: fsz, get_files, gsz.

## Constraints
; from __future__ import annotations; stdlib collections.deque, compileall, pathlib, sys, multiprocessing (inside main); dh helpers as listed.

## Known Issues
The source leaves the sign variable unbound when the size is unchanged, crashing on the final print with NameError. Correct behavior: handle the unchanged case so the report always prints (for example defaulting the sign or reporting no change); it must never crash.
"""

from __future__ import annotations
from collections import deque
import compileall
from pathlib import Path
import sys

from dh import fsz, get_files, gsz


MAX_QUEUE = 4


def process_file(path) -> bool | None:
    path = Path(path)
    if not path.exists():
        return False
    if ".git" in path.parts:
        return None
    compileall.compile_file(path, legacy=False, optimize=0)
    return True


def main() -> None:
    from multiprocessing import get_context

    cwd = Path.cwd()
    before = gsz(cwd)
    args = sys.argv[1:]
    files = [Path(f) for f in args] if args else get_files(cwd, ext=[".py"])
    with get_context("spawn").Pool(8) as pool:
        pending = deque()
        for f in files:
            pending.append(pool.apply_async(process_file, (f,)))
            if len(pending) > MAX_QUEUE:
                pending.popleft().get()
        while pending:
            pending.popleft().get()
    after = gsz(cwd)
    diff_size = before - after
    if after > before:
        sign = "+"
    elif before > after:
        sign = "-"
    print(f"space changed : {sign} {fsz(diff_size)}")


if __name__ == "__main__":
    raise SystemExit(main())
