#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Convert HTML files to Markdown files beside them, using trafilatura with a BeautifulSoup plus markdownify fallback; -r deletes the originals.

## Interface
- Module constant remove_orig: True when "-r" appears anywhere in sys.argv (evaluated at import).
- process_file(path: str | Path) -> tuple[Path, bool]: imports bs4.BeautifulSoup, markdownify.markdownify, and trafilatura inside. Target is path with suffix .md; when it already exists, return (md_file, True) untouched. Reads utf-8, extracts with trafilatura.extract(html, output_format="markdown", include_links=True, include_images=True, include_tables=True, no_fallback=False); when that yields nothing, falls back to markdownify over a BeautifulSoup html.parser rendering. Non-empty markdown is written to the .md file, prints "✓ Converted: {src name} -> {md name}", and with -r unlinks the source; returns (md_file, True). No content prints "✗ No content extracted from {name}" and returns (path, False); any exception prints "✗ Error processing {name}: {e}" and returns (path, False). Never raises.
- Entry: __main__ block, no SystemExit wrapper.

## Behavior & Invariants
- Input selection: argv paths (minus any "-r" tokens) when more than one argument is given, otherwise dh.get_files(cwd, [".html", ".htm", ".xhtml", ".xhtm"]) — so a lone "-r" still processes the whole tree with deletion enabled.
- Single file: processed directly, then exit 0. Multiple files: dh.mpf(process_file, files) fans the work out across processes; exit code 0.
- Existing .md files are never regenerated.

## Constraints
Third-party: dh (get_files(root, ext list), mpf(func, files) multiprocess mapper), bs4, markdownify, trafilatura (heavy imports belong inside process_file). Stdlib: __future__ annotations, pathlib, sys. Termux shebang.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import get_files, mpf


remove_orig = "-r" in sys.argv


def process_file(path: str | Path) -> tuple[Path, bool]:
    from bs4 import BeautifulSoup
    from markdownify import markdownify
    import trafilatura

    path = Path(path)
    md_file = path.with_suffix(".md")
    if md_file.exists():
        return md_file, True
    try:
        html_content = path.read_text(encoding="utf-8")
        markdown = trafilatura.extract(
            html_content,
            output_format="markdown",
            include_links=True,
            include_images=True,
            include_tables=True,
            no_fallback=False,
        )
        if not markdown:
            soup = BeautifulSoup(html_content, "html.parser")
            markdown = markdownify(str(soup))
        if markdown and markdown.strip():
            md_file.write_text(markdown, encoding="utf-8")
            print(f"✓ Converted: {path.name} -> {md_file.name}")
            if remove_orig:
                path.unlink()
            return md_file, True
        print(f"✗ No content extracted from {path.name}")
        return path, False
    except Exception as e:
        print(f"✗ Error processing {path.name}: {e}")
        return path, False


if __name__ == "__main__":
    cwd = Path.cwd()
    args = sys.argv[1:]
    files = (
        [Path(p) for p in args if p.strip() != "-r"]
        if args and len(args) > 1
        else get_files(cwd, [".html", ".htm", ".xhtml", ".xhtm"])
    )
    numf = len(files)
    if numf == 1:
        process_file(files[0])
        sys.exit(0)
    mpf(process_file, files)
