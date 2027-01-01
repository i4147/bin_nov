#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement spdf2.py, a tool that shrinks PDFs in the current directory by re-linearizing them with qpdf, keeping whichever version is smaller.

## Interface
- Module constant MAX_WORKERS = 4 (parallel runner width).
- def process_file(path: Path) -> None.
- def main() -> None; wrapped in raise SystemExit(main()).

## Behavior and invariants
process_file: a missing input prints "Input file not found." to stderr and exits 1 (a hard exit even when called from the pool). Snapshot the file size, print "NAME Before : SIZE" (dh.fsz formatting), then run the qpdf command ["qpdf", "--linearize", "--object-streams=generate", SRC, TMP] via dh.runcmd(cmd, show_output=True), TMP being "temp_qpdf_" plus the original name, a sibling of the source. When TMP exists: print "NAME After  : SIZE"; when the temp is smaller, atomically replace the original with it (Path.replace) and print "Saved  : -DELTA" where DELTA is before minus after, human-readable; otherwise print "original file is smaller" and unlink the temp with missing_ok=True.
main: files from argv or dh.get_files on the cwd filtered to .pdf; a single file is processed inline and exits 0; several run through dh.mpf. Measure the total cwd size before and after with dh.gsz and, when it changed, print "space freed: DELTA".

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib pathlib, sys; dh.fsz, dh.get_files, dh.gsz, dh.mpf, dh.runcmd (returns rc, stdout, stderr). The qpdf binary must be installed on the device.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import fsz, get_files, gsz, mpf, runcmd


MAX_WORKERS = 4


def process_file(path: Path) -> None:
    path = Path(path)
    if not path.exists():
        print("Input file not found.", file=sys.stderr)
        sys.exit(1)
    temp_qpdf = path.with_name(f"temp_qpdf_{path.name}")
    before = path.stat().st_size
    print(f"{path.name} Before : {fsz(before)}")
    qpdf_cmd = ["qpdf", "--linearize", "--object-streams=generate", str(path), str(temp_qpdf)]
    runcmd(qpdf_cmd, show_output=True)
    if temp_qpdf.exists():
        after = temp_qpdf.stat().st_size
        print(f"{path.name} After  : {fsz(after)}")
        diff = before - after
        sign = "-" if diff >= 0 else "+"
        if after < before:
            temp_qpdf.replace(path)
            print(f"Saved  : {sign}{fsz(abs(diff))}")
        else:
            print("original file is smaller")
            temp_qpdf.unlink(missing_ok=True)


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
        print(f"space freed: {fsz(dsz)}")


if __name__ == "__main__":
    raise SystemExit(main())
