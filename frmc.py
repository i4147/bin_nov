#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement frmc.py, a Termux CLI that strips comment lines and inline comments from text files in the current directory (or named files), shrinking them in place.

## Goal
Remove full-line comments and trailing inline comments from every processed file, collapse the resulting blank lines, and rewrite files in place, printing per-file size deltas. Typical use: cleaning downloaded text/config dumps on Android.

## Interface
- process_file(path: Path) -> None: clean one file in place.
- main() -> None: CLI dispatch over sys.argv[1:].
Script entry: call main() and exit 0 when it exits early.

## Behavior and Invariants
- Arguments: each argv element is a file path; with no arguments process all non-binary files returned by dh.get_nobinary(cwd). No files: print no files found and return.
- Single argument: process it directly then exit 0. Multiple: capture dh.gsz(cwd) before, run dh.mpf(process_file, files) (parallel map), then print the total freed bytes via dh.fsz in cyan.
- process_file skips .md files, binary files (dh.is_binary), and files whose suffix is a source-code extension (dh.CODE_EXT), printing a skip message naming the file. Capture size before via gsz.
- Line rules: keep any line containing a hash character that is not a full-line comment, but truncate it at the first hash (counted as an inline removal); drop full-line comment lines (counted as removed); then remove blank lines via dh.remove_blank_lines.
- .py files: validate the cleaned text with ast.parse; on failure print result code invalid. in magenta and leave the file untouched; on success write and report freed bytes, removed and inline counts in yellow. Non-.py: write unconditionally and report the same stats.
- Print each processed file name followed by a pipe, no newline, before cleaning.

## Constraints
Shebang: Termux env python; from __future__ import annotations. Stdlib: ast, pathlib, sys. External dh names exactly: CODE_EXT, cprint, fsz, get_nobinary, gsz, is_binary, mpf, remove_blank_lines. Keep the two-function split and bare-except tolerance of invalid Python.

## Known Issues
The source referenced an undefined name SOURCE_CODE_EXT; the correct behavior uses the imported dh.CODE_EXT for the source-code suffix skip test.
"""

from __future__ import annotations
import ast
from pathlib import Path
import sys

from dh import CODE_EXT, cprint, fsz, get_nobinary, gsz, is_binary, mpf, remove_blank_lines


def process_file(path: Path) -> None:
    path = Path(path)
    if path.suffix == ".md":
        return
    removed: int = 0
    inline: int = 0
    if is_binary(path) or path.suffix in SOURCE_CODE_EXT:
        print(f"[skip] {path.name} is binary or source code")
        return
    before: int = gsz(path)
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    print(f"{path.name}", end="|")
    if not lines:
        return
    cleaned = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("#!") or "#!" in stripped:
            cleaned.append(line)
            continue
        if "#" in stripped and (not stripped.startswith("#")):
            indx = line.index("#")
            cleaned.append(line[:indx] + "\n")
            inline += 1
            continue
        if not stripped.startswith("#"):
            cleaned.append(line)
        else:
            removed += 1
    code = "".join(cleaned)
    code = remove_blank_lines(code)
    if path.suffix == ".py":
        try:
            _ = ast.parse(code)
            path.write_text(code, encoding="utf-8")
            diffsize = before - gsz(path)
            cprint(f"{fsz(diffsize)}|removed :{removed}|inline :{inline}", "yellow")
        except:
            cprint("result code invalid.", "magenta")
            return
    else:
        path.write_text(code, encoding="utf-8")
        diffsize = before - gsz(path)
        cprint(f"{fsz(diffsize)}|removed :{removed}|inline :{inline}", color="yellow")


def main() -> None:
    cwd = Path.cwd()
    args = sys.argv[1:]
    files = [Path(arg) for arg in args] if args else get_nobinary(cwd)
    if not files:
        print("no files found")
        return
    if len(files) == 1:
        process_file(files[0])
        sys.exit(0)
    before = gsz(cwd)
    _ = mpf(process_file, files)
    diffsize = before - gsz(cwd)
    cprint(f"{fsz(diffsize)}", color="cyan")


if __name__ == "__main__":
    raise SystemExit(main())
