#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement fix_html_md_broken_links.py, a Termux script that rewrites dead relative links in Markdown/HTML files to files found under /sdcard/_static, keeping a backup.

## Goal
Walk the current directory recursively; for every .md and .html file, replace href targets that do not exist at their referenced path but do exist under the static directory with the resolved absolute path of that static file, backing up each edited file's original as .bak.

## Interface
- static_dir: module constant with the value "/sdcard/_static" (Android shared storage).
- fix_links(path: Path) -> None: read UTF-8 with errors="replace". Extract href attribute values: href= optionally followed by a quote character, the value running until a quote, space or greater-than sign. For each link: if the link does not exist as a filesystem path, and Path(static_dir) joined with the link exists, replace every occurrence of the link text in the content with the resolved absolute path of that static file. Backup: move the original file to path.with_suffix(".bak") via Path.replace, then write the updated content to the original path UTF-8.
- main() -> None: os.walk(".") over the whole tree; for files ending ".md" or ".html" call fix_links.
- Entry: raise SystemExit(main()).

## Known Issues
The source builds the candidate path as static_dir / link with static_dir a plain string, raising TypeError on the first missing link. Correct behavior: Path(static_dir) / link.

## Constraints
; from __future__ import annotations; stdlib os, pathlib and re only.
"""

from __future__ import annotations
import os
from pathlib import Path
import re


static_dir = "/sdcard/_static"


def fix_links(path: Path) -> None:
    content: str = path.read_text(encoding="utf-8", errors="replace")
    links = re.findall(r"href=[\'\"]?([^\'\" >]+)", content)
    for link in links:
        if not Path(link).exists():
            static_file = static_dir / link
            if static_file.exists():
                content = content.replace(link, str(static_file.resolve()))
    backup_path = path.with_suffix(".bak")
    Path(path).replace(backup_path)
    Path(path).write_text(content, encoding="utf-8")


def main() -> None:
    for root, _dirs, files in os.walk("."):
        for file in files:
            if file.endswith((".md", ".html")):
                path = Path(root) / file
                fix_links(path)


if __name__ == "__main__":
    raise SystemExit(main())
