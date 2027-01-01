#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement html_to_md.py, a tool that converts saved HTML pages to Markdown using readability main-content extraction plus html2text, optionally deleting the originals.

## Interface
- Module flag remove_orig = True: when true, the source file is deleted after a successful conversion.
- def process_file(path: str | Path) -> tuple[Path, bool]: returns (path, success) where the path is the produced .md on success or the untouched input on failure.

## Behavior and invariants
For one file: the target is path.with_suffix(".md"); when it already exists, return (md_path, True) immediately without re-converting. Read the source as UTF-8 ignoring errors, extract the main content with readability Document(html).summary(), and convert with an html2text.HTML2Text configured with ignore_links, ignore_images and ignore_tables all False and body_width 0 (no wrapping). Non-empty result: write the .md as UTF-8, print the success-marked message "Converted: NAME -> MDNAME" (checkmark glyph prefix), unlink the original when remove_orig, return (md_file, True). Empty result: print "No content extracted from NAME" (cross-mark glyph prefix) and return (path, False). Any exception: print the error with the cross prefix and return (path, False).
Script body under the main guard: files from argv or, when empty, dh.get_files on the cwd filtered to .html, .htm, .xhtml, .xhtm; a single file is processed inline and exits 0; multiple files run through dh.mpf (process pool).

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib pathlib, sys; dh.get_files and dh.mpf; third-party html2text and readability, imported inside process_file.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import get_files, mpf


remove_orig = True


def process_file(path: str | Path) -> tuple[Path, bool]:
    import html2text
    from readability import Document

    path = Path(path)
    md_file = path.with_suffix(".md")
    if md_file.exists():
        return (md_file, True)
    try:
        html_content = path.read_text(encoding="utf-8", errors="ignore")
        doc = Document(html_content)
        main_content = doc.summary()
        h = html2text.HTML2Text()
        h.ignore_links = False
        h.ignore_images = False
        h.ignore_tables = False
        h.body_width = 0
        markdown = h.handle(main_content)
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
    numf = len(files)
    if numf == 1:
        process_file(files[0])
        sys.exit(0)
    mpf(process_file, files)
