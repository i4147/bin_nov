#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Beautify CSS files in place with cleancss --format beautify, reporting per-file results and total bytes freed.

## Interface
- def process_file(path) -> bool | None: a missing file returns False; otherwise the tool runs and the function returns None regardless of the styling outcome.
- def main() -> None. Entry: raise SystemExit(main()).
dh: gsz (byte size of a file or tree), fsz (human-readable size), get_files(root, ext=[...]), mpf (parallel map), runcmd(cmd, show_output=True) returning (rc, stdout, stderr), cprint(text, color=...).

## Behavior
- File list: sys.argv[1:] paths, else all .css/.min.css files under the cwd; before = gsz(cwd).
- Per file: print "{name} " with no newline; run ["cleancss", "--format", "beautify", src, "-o", src] in place. rc 0: compare sizes; no change prints "[NO CHANGE]" in white and returns; otherwise "[OK] - {fsz(freed)} {pct:.1f}%" in cyan where pct = abs(freed / before * 40). Non-zero rc prints "[ERROR]" in red.
- End: cprint "space freed : {fsz(before - gsz(cwd))}" in green; this may be negative when beautifying grew the files. Exit 0.

## Constraints
; from __future__ import annotations; stdlib pathlib, sys; dh helpers as listed; cleancss (clean-css-cli) must be on PATH.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import cprint, fsz, get_files, gsz, mpf, runcmd


def process_file(path) -> bool | None:
    path = Path(path)
    before = gsz(path)
    if not path.exists():
        return False
    print(f"{path.name}", end=" ")
    cmd = ["cleancss", "--format", "beautify", str(path), "-o", str(path)]
    res, _, _err = runcmd(cmd, show_output=True)
    if not res:
        after = gsz(path)
        diffsize = before - after
        if not diffsize:
            cprint("[NO CHANGE]", "white")
            return
        if diffsize:
            ratio = diffsize / before * 40
            cprint(f"[OK] - {fsz(diffsize)} {abs(ratio):.1f}%", color="cyan")
        return
    cprint("[ERROR]", "red")
    return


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
