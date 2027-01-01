#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a CSS bundler: find all .css files under a path, merge them into one merged.css while removing Google Fonts imports and pointing remote font URLs at a local font directory.

## Interface
Constants: LOCAL_FONT_BASE = Path("/sdcard/_static/fonts"); FONTEXTS = {".woff", ".woff2", ".ttf", ".otf", ".eot"}; IMGEXTS = {.png, .jpg, .jpeg, .gif, .svg, .webp}; FAMILY_RULES mapping roboto, lato and opensans to themselves, open-sans to opensans, fontawesome and fa- to fa (declared contract constants).
- find_css(paths): accepts an iterable of path strings (the bundled entry point passes "." which yields the single entry "."); .css files are deduped by resolved path preserving first-seen order; directories contribute every **/*.css match in sorted order, deduped the same way; anything else prints "Skipping invalid path: <p>" to stderr.
- read_css(files) -> (charset_line or None, [(path, text)]): removes @import url rules targeting fonts.googleapis case-insensitively; rewrites remote font URLs (http or https, ending in a font extension) to url("<LOCAL_FONT_BASE>/<basename>") with double quotes; strips @charset lines, keeping the first as charset_line; each chunk is the cleaned text stripped.
- join_css(files, output: str) -> None: optional charset line first, then a "===== <file name> =====" banner comment before each chunk; result stripped plus one trailing newline, written atomically.
- main() -> None.

## Behavior & Invariants
No css found: "No CSS files found." to stderr and exit 1. Otherwise join to merged.css and print "Joined N files -> merged.css".

## Known Issues
The source calls atomic_write without importing it; the implementation must import atomic_write (from dh) and use it so the merge actually writes.

## Constraints
; from __future__ import annotations; stdlib pathlib/re/sys; external dh.atomic_write(dest_path, content) performing the final atomic write.
"""

from __future__ import annotations
from pathlib import Path
import re
import sys

from dh import atomic_write


LOCAL_FONT_BASE = Path("/sdcard/_static/fonts")
FONTEXTS = {".woff", ".woff2", ".ttf", ".otf", ".eot"}
IMGEXTS = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp"}
IMPORT_RE = re.compile(r"@import\s+url\([^)]+fonts\.googleapis[^)]+\);?", re.IGNORECASE)
FAMILY_RULES = {
    "roboto": "roboto",
    "lato": "lato",
    "opensans": "opensans",
    "open-sans": "opensans",
    "fontawesome": "fa",
    "fa-": "fa",
}
URL_RE = re.compile("url\\(([\\\"\\']?)(https?://[^)]+?\\.(?:woff2?|ttf|otf|eot))\\1\\)", re.IGNORECASE)


def find_css(paths: str):
    seen = set()
    result = []
    for p in paths:
        p = Path(p)
        if p.is_file() and p.suffix.lower() == ".css":
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                result.append(rp)
        elif p.is_dir():
            pattern = "**/*.css"
            for f in sorted(p.glob(pattern)):
                rp = f.resolve()
                if rp not in seen:
                    seen.add(rp)
                    result.append(rp)
        else:
            print(f"Skipping invalid path: {p}", file=sys.stderr)
    return result


def read_css(files):
    charset_line = None
    chunks = []

    def localize_font_url(match) -> str:
        url = match.group(2)
        filename = url.split("/")[-1]
        return f'url("{LOCAL_FONT_BASE}/{filename}")'

    for file in files:
        text = file.read_text(errors="ignore")
        text = IMPORT_RE.sub("", text)
        text = URL_RE.sub(localize_font_url, text)
        lines = text.splitlines()
        cleaned = []
        for line in lines:
            stripped = line.strip().lower()
            if stripped.startswith("@charset"):
                if charset_line is None:
                    charset_line = line.strip()
                continue
            cleaned.append(line)
        chunks.append((file, "\n".join(cleaned).strip()))
    return (charset_line, chunks)


def join_css(files, output: str) -> None:
    charset, chunks = read_css(files)
    parts = []
    if charset:
        parts.append(charset + "\n")
    for file, content in chunks:
        parts.append(f"\n/* ===== {file.name} ===== */\n{content}\n")
    final_css = "\n".join(parts).strip() + "\n"
    atomic_write(output, final_css)


def main() -> None:
    files = find_css(".")
    if not files:
        print("No CSS files found.", file=sys.stderr)
        sys.exit(1)
    join_css(files, "merged.css")
    print(f"Joined {len(files)} files -> merged.css")


if __name__ == "__main__":
    raise SystemExit(main())
