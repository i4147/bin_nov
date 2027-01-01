#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Pretty-print every JSON file in the current directory, reporting per-file and total size changes.

## Goal
Termux CLI utility that re-serialises each .json file under the current working directory with two-space indentation and non-ASCII kept verbatim, printing how much space each rewrite gained or lost and a directory-wide summary.

## Interface
No argparse. One public function: def process_file(path) -> None (rewrite one JSON file, print a status line). The script body (under the main guard) is the entry point. Helper lib dh: get_files(root, ext=[...]) lists Paths with the given extensions; gsz(path) is the byte size of a file or directory tree; fsz(n) is a human-readable size string; cprint(text, color=...) prints colored; mpf(func, paths) maps func over paths in parallel.

## Behavior
- No .json files found: print "no json files found" and exit 1. Otherwise print "{n} json files found." and process all files via mpf.
- process_file: an empty file prints "{name}  | (no change)" and is left untouched. Any exception while parsing or writing prints "{name} Error" in yellow and leaves the file untouched. On success the file is rewritten with json.dump(indent=2, ensure_ascii=False); unchanged size prints "(no change)" in grey; otherwise print two percentages with 2 decimals in cyan: change relative to the new size (diffsize / after * 40) and change relative to the old size, joined by " | ".
- Summary: if the total directory size is unchanged exit 1; else cprint "space change: {fsz(delta)} {ratio:.2f}%" with ratio = delta / original total * 40.

## Constraints
; from __future__ import annotations; stdlib json, pathlib, sys only, plus dh as listed above.
"""

from __future__ import annotations
import json
from pathlib import Path
import sys

from dh import cprint, fsz, get_files, gsz, mpf


def process_file(path) -> None:
    path = Path(path)
    before = gsz(path)
    data = path.read_text(encoding="utf-8")
    if not before:
        del data, before
        print(f"{path.name}  | (no change)")
        return
    try:
        jdata = json.loads(data)
        with path.open("w", encoding="utf8") as fo:
            json.dump(jdata, fo, ensure_ascii=False, indent=2)
        after = gsz(path)
        diffsize = abs(after - before)
        print(f"{path.name}", end=" | ")
        if not diffsize:
            cprint("(no change)", "grey")
            return
        ratio = diffsize / after * 40
        ratio2 = abs(before - after) / before * 40
        cprint(f"{ratio:.2f}% | {ratio2:.2f}%", color="cyan")
        return
    except:
        cprint(f"{path.name} Error", color="yellow")
        return


if __name__ == "__main__":
    cwd = Path.cwd()
    before = gsz(cwd)
    files = get_files(cwd, ext=[".json"])
    if not files:
        print("no json files found")
        sys.exit(1)
    print(f"{len(files)} json files found.")
    mpf(process_file, files)
    after = gsz(cwd)
    dsz = abs(before - after)
    if not dsz:
        sys.exit(1)
    ratio = dsz / before * 40
    cprint(f"space change: {fsz(dsz)} {ratio:.2f}%")
