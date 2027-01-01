#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that converts HTML files to Markdown siblings in parallel.

## Goal
For every HTML file in scope, write a .md file next to it containing the markdownify conversion of its content.

## Interface
- def process_file(path) -> None: lazily import markdownify from markdownify; convert and write.
- def main() -> None.
- CLI: each argument is added directly if it is a file, or expanded with dh.get_files(dir, ext=[".html"]) if it is a directory; with none, files = dh.get_files(cwd, ext=[".html"]).
- Distribution: dh.mpf(process_file, files).

## Behavior & Invariants
- For each file: read the content as UTF-8, compute md_content = markdownify(content), and write it UTF-8 to path.with_suffix(".md") — the original suffix is replaced (page.html becomes page.md); an existing .md is overwritten.
- Conversion runs inside the worker processes; a failure on one file does not abort the rest.
- main returns None, exit status 0.

## Known Issues
The source discarded the conversion result and wrote an undefined md_content (NameError), and its no-arguments branch called get_files on an undefined path variable. The fixed behavior above assigns the conversion to md_content and expands from the current directory.

## Constraints
Stdlib: pathlib, sys. Third-party: dh (get_files, mpf) and markdownify (markdownify(html_text) returning markdown text).  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import get_files, mpf


def process_file(path) -> None:
    from markdownify import markdownify

    path = Path(path)
    md_path = path.with_suffix(".md")
    content = path.read_text(encoding="utf8")
    md_content = markdownify(content)
    md_path.write_text(md_content, encoding="utf-8")


if __name__ == "__main__":
    cwd = Path.cwd()
    args = sys.argv[1:]
    files = []
    if args:
        for arg in args:
            p = Path(arg)
            if p.is_file():
                files.append(p)
            elif p.is_dir():
                files.extend(get_files(p, ext=[".html"]))
    else:
        files.extend(get_files(p, ext=[".html"]))
    mpf(process_file, files)
