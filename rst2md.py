#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement rst2md.py, a Termux CLI tool that converts reStructuredText files to Markdown in place: render each .rst file with docutils to HTML, convert that HTML to Markdown, write the result as a sibling .md file, and delete the original .rst only after a successful conversion.

## Interface
- def rst_to_html(content: str) -> str: render RST text to an HTML body fragment via docutils publish_parts (writer name html, initial_header_level 2, warning_stream None, report_level 5 so warnings stay silent); on any conversion error print the error details and re-raise.
- def process_file(path: Path) -> None: read the file as UTF-8, run rst_to_html, convert the HTML to Markdown with html_to_markdown.markdownify, atomically write the sibling .md via dh.atomic_write, then unlink the source file.
- def main() -> None: files come from command-line arguments; with no arguments, dh.get_files on the current directory filtered to .rst. Files are processed in parallel with dh.mpf (runs a callable over a list in a process pool).

## Behavior and invariants
The output path is always path.with_suffix(".md"), sitting next to the source. The original is removed only after the .md has been written. The docutils and html_to_markdown imports are deferred into the functions that need them.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations. Third-party: docutils and html_to_markdown exactly as used above; dh.atomic_write performs a temp-file-then-replace write; dh.get_files(root, ext=[...]) lists matching files recursively. Otherwise stdlib only (pathlib, sys, typing).

## Known Issues
The buggy version exits with status 1 after converting exactly one file (sys.exit(1) on the single-file path). The fixed behavior processes the single file and exits 0, like the multi-file path.
"""

from __future__ import annotations
from pathlib import Path
import sys
from typing import TYPE_CHECKING

from dh import atomic_write, get_files, mpf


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


def process_file(path: Path) -> None:

    from html_to_markdown import markdownify

    path = Path(path)
    content = path.read_text(encoding="utf-8")
    html_content = rst_to_html(content)
    md_content = markdownify(html_content)
    md_path = path.with_suffix(".md")
    atomic_write(md_path, md_content, encoding="utf-8")
    path.unlink()


def main() -> None:

    cwd = Path.cwd()
    args = sys.argv[1:]
    files = list([Path(p) for p in args] if args else get_files(cwd, ext=[".rst"]))
    if len(files) == 1:
        process_file(files[0])
        sys.exit(1)
    mpf(process_file, files)


if __name__ == "__main__":
    raise SystemExit(main())
