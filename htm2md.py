#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement htm2md.py, a Termux script that converts HTML files to Markdown using the external rhtml2md command.

## Goal
For every .html or .htm file supplied as arguments (files or directories) or, with no arguments, every file found under the current directory, produce a sibling .md file by piping the file through rhtml2md, in parallel.

## Interface
- process_file(path) -> tuple[Path, bool]: if the lowercased suffix is not ".html" or ".htm" return (path, False) untouched. Otherwise call dh.runcmd(["rhtml2md", str(path)], show_output=False), write the returned stdout text to path.with_suffix(".md") as UTF-8, print "✓ Converted: {old name} -> {new name}", and return (md path, True). Any exception prints "✗ Unexpected error converting {path}: {e}" to stderr and returns (path, False).
- main() -> None: arguments that are existing files are used directly; directories are expanded with dh.get_files(dir); with no arguments the file list is dh.get_files(Path.cwd()). Run dh.mpf(process_file, files), a parallel map over the list.
- Entry: raise SystemExit(main()).

## Constraints
dh is a device-side helper lib: runcmd(cmd: list[str], show_output: bool = False) -> (rc, stdout, stderr), with stdout treated as the Markdown regardless of rc; get_files(root) lists files under a directory; mpf(func, items) maps func over items in worker processes. ; from __future__ import annotations; stdlib pathlib and sys plus dh only.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import get_files, mpf, runcmd


def process_file(path) -> tuple[Path, bool]:
    path = Path(path)
    if path.suffix.lower() in {".html", ".htm"}:
        md_file = path.with_suffix(".md")
    else:
        return (path, False)
    try:
        _, txt, _ = runcmd(["rhtml2md", str(path)], show_output=False)
        md_file.write_text(txt, encoding="utf-8")
        print(f"✓ Converted: {path.name} -> {md_file.name}")
        return (md_file, True)
    except Exception as e:
        print(f"✗ Unexpected error converting {path}: {e}", file=sys.stderr)
        return (path, False)


def main() -> None:
    cwd = Path.cwd()
    args = sys.argv[1:]
    files = []
    if args:
        for arg in args:
            p = Path(arg)
            if p.is_file():
                files.append(p)
            elif p.is_dir():
                files.extend(get_files(p))
    else:
        files = get_files(cwd)
    mpf(process_file, files)


if __name__ == "__main__":
    raise SystemExit(main())
