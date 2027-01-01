#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Minify CSS files in place with cleancss -O2, reporting per-file results and total bytes freed.

## Interface
- def process_file(path) -> bool: True when the file was rewritten, False when skipped or on tool error. A file whose text is a single line is skipped without output. A missing file returns False silently.
- def main() -> None. Entry: raise SystemExit(main()).
dh: gsz (byte size of a file or tree), fsz (human-readable size), get_files(root, ext=[...]), mpf (parallel map), runcmd(cmd, show_output=True) returning (rc, stdout, stderr), cprint(text, color=...).

## Behavior
- File list: sys.argv[1:] paths, else all .css/.min.css files under the cwd; before = gsz(cwd).
- Per file: print "{name} " with no newline; run ["cleancss", "-O2", "all:off;removeDuplicateRules:on", src, "-o", src] in place. rc 0: compare sizes; no change prints "[NO CHANGE]" in white; otherwise "[OK] - {fsz(freed)} {pct:.1f}%" in cyan where pct = abs(after / before * 40); returns True. Non-zero rc: "[ERROR]" in red, returns False.
- End: cprint "space freed : {fsz(before - gsz(cwd))}" in green. Exit 0.

## Constraints
; from __future__ import annotations; stdlib pathlib, sys; dh helpers as listed; cleancss (clean-css-cli) must be on PATH.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import cprint, fsz, get_files, gsz, mpf, runcmd


def process_file(path) -> bool:
    path = Path(path)
    before = gsz(path)
    if not path.exists():
        return False
    if len(path.read_text().splitlines()) == 1:
        return False
    print(f"{path.name}", end=" ")
    cmd = ["cleancss", "-O2", "all:off;removeDuplicateRules:on", str(path), "-o", str(path)]
    res, _, _err = runcmd(cmd, show_output=True)
    if not res:
        after = gsz(path)
        diffsize = before - after
        if not diffsize:
            cprint("[NO CHANGE]", "white")
        if diffsize:
            ratio = after / before * 40
            cprint(f"[OK] - {fsz(diffsize)} {abs(ratio):.1f}%", color="cyan")
        return True
    cprint("[ERROR]", "red")
    return False


def main() -> None:
    args = sys.argv[1:]
    cwd = Path.cwd()
    before = gsz(cwd)
    files = [Path(p) for p in args] if args else get_files(cwd, ext=[".css", ".min.css"])
    _ = mpf(process_file, files)
    diff_size = before - gsz(cwd)
    cprint(f"space freed : {fsz(diff_size)}", color="green")


if __name__ == "__main__":
    raise SystemExit(main())
