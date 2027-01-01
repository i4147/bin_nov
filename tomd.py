#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Convert saved HTML pages to Markdown main-content files (.md), deleting the original on success.

## Interface
Module flag remove_orig = True.
- def process_file(path) -> tuple[Path, bool]: returns (markdown path, True) on success or skip, (original path, False) otherwise. Imports markdownify.markdownify and readability.Document inside.
dh: get_files(root, ext=[...]); mpf (parallel map).

## Behavior
- Target name is the source path with suffix .md. When it already exists, return (md_file, True) without touching anything.
- Read the HTML as UTF-8 ignoring decode errors, extract the readable main content with Document.summary(), convert it to Markdown. Empty or whitespace-only result: print "NO-CONTENT MARK {name}" (a cross-mark prefix) and return (path, False).
- Non-empty result: write the Markdown in UTF-8, print a check-mark line "Converted: {src} -> {md}", and unlink the original because remove_orig is True.
- Any exception: print an "Error: {e}" line and return (path, False).
- CLI: explicit sys.argv[1:] paths, else all .html/.htm/.xhtml/.xhtm files in the cwd. Exactly one file is processed directly then exit 0; multiple files go through mpf.

## Constraints
; from __future__ import annotations; stdlib pathlib, sys; third-party markdownify and readability (readability-lxml); dh.get_files and dh.mpf.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import get_files, mpf


remove_orig = True


def process_file(path) -> tuple[Path, bool]:
    from markdownify import markdownify as md
    from readability import Document

    path = Path(path)
    md_file = path.with_suffix(".md")
    if md_file.exists():
        return (md_file, True)
    try:
        html_content = path.read_text(encoding="utf-8", errors="ignore")
        doc = Document(html_content)
        main_content = doc.summary()
        markdown = md(main_content)
        if markdown and markdown.strip():
            md_file.write_text(markdown, encoding="utf-8")
            print(f"✓ Converted: {path.name} -> {md_file.name}")
            if remove_orig:
                path.unlink()
            return (md_file, True)
        print(f"✗ No content extracted from {path.name}")
        return (path, False)
    except Exception as e:
        print(f"✗ Error: {e}")
        return (path, False)


if __name__ == "__main__":
    cwd = Path.cwd()
    args = sys.argv[1:]
    files = [Path(p) for p in args] if args else get_files(cwd, ext=[".html", ".htm", ".xhtml", ".xhtm"])
    if len(files) == 1:
        process_file(files[0])
        sys.exit(0)
    mpf(process_file, files)
