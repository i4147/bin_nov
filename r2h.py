#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement r2h.py, a Termux CLI tool that converts reStructuredText files to HTML in place.

## Goal
Convert each .rst file named on the command line (or, with no arguments, every .rst file under the current directory) into an .html file with the same stem, then delete the original .rst. Runs on Termux/Android against the current working directory.

## Interface
- rst_to_html(content: str) -> str: render reStructuredText to an HTML body fragment using docutils.core.publish_parts with writer_name "html" and settings_overrides initial_header_level 2, warning_stream None, report_level 5 (suppresses warnings); return parts["html_body"]. On any conversion failure print "Conversion error details: {e}" to stdout and re-raise.
- process_file(path): accept str or Path; read the file as UTF-8, convert via rst_to_html, write the result to path.with_suffix(".html") as UTF-8, then unlink the source .rst.
- main() -> None: the file list is the command-line arguments as Paths when any are given, otherwise dh.get_files(Path.cwd(), ext=[".rst"]).
- Entry: raise SystemExit(main()).

## Behavior
- Exactly one file found: convert it, then exit with status 1.
- Multiple files: convert each in order and exit 0.

## Known Issues
Single-file success currently exits 1. The corrected behavior is exit 0 after a successful conversion; keep the convert-then-stop flow.

## Constraints
; from __future__ import annotations; stdlib pathlib and sys; third-party docutils as used above; dh is a device-side helper lib where get_files(root, ext=[...]) returns Path objects of matching files found recursively under root.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import get_files


def rst_to_html(content: str) -> str:
    from docutils.core import publish_parts

    try:
        parts = publish_parts(
            source=content,
            writer_name="html",
            settings_overrides={"initial_header_level": 2, "warning_stream": None, "report_level": 5},
        )
        html_content = parts["html_body"]
        return html_content
    except Exception as e:
        print(f"Conversion error details: {e}")
        raise


def process_file(path):
    path = Path(path)
    content = path.read_text(encoding="utf-8")
    html_content = rst_to_html(content)
    html_path = path.with_suffix(".html")
    html_path.write_text(html_content, encoding="utf-8")
    path.unlink()


def main() -> None:
    cwd = Path.cwd()
    args = sys.argv[1:]
    files = [Path(p) for p in args] if args else get_files(cwd, ext=[".rst"])
    if len(files) == 1:
        process_file(files[0])
        sys.exit(1)
    for f in files:
        process_file(f)


if __name__ == "__main__":
    raise SystemExit(main())
