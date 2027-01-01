#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Strip invisible and bidi-control Unicode characters from text files in the current directory, rewriting files that contained any.

## Interface
- INVISIBLE_CHARS: module-level set holding the zero-width space, zero-width non-joiner, zero-width joiner, non-breaking space, soft hyphen, BOM (U+FEFF) and the five bidi control characters U+202A through U+202E.
- def clean_text(text: str) -> str: drop every character in INVISIBLE_CHARS (zero-width non-joiner is additionally matched by codepoint) while always keeping newlines; all other characters pass through.
- def process_file(path: Path) -> None: read as UTF-8 ignoring decode errors, clean, removed = difference in character count; when positive print "{n} invisible characters removed" and write back in UTF-8; otherwise print "No invisible characters found".
- def main() -> None: the file list comes from sys.argv[1:] paths or dh.get_nobinary(cwd) (the non-binary files under cwd); process each sequentially.
Entry: raise SystemExit(main()). Exit 0.

## Constraints
; from __future__ import annotations; stdlib pathlib, sys; dh.get_nobinary as described.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import get_nobinary


INVISIBLE_CHARS = {
    "\u200b",
    "\u200c",
    "\u200d",
    "\xa0",
    "\xad",
    "\ufeff",
    "\u202a",
    "\u202b",
    "\u202c",
    "\u202d",
    "\u202e",
}


def clean_text(text: str) -> str:
    cleaned = ""
    for c in text:
        if ord(c) == 8204:
            continue
        if c == "\n":
            cleaned += c
            continue
        if c in INVISIBLE_CHARS:
            continue
        cleaned += c
    return cleaned


def process_file(path: Path) -> None:
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="ignore")
    cleaned = clean_text(text)
    removed = len(text) - len(cleaned)
    if removed:
        print(f"{removed} invisible characters removed")
        path.write_text(cleaned, encoding="utf-8")
        return
    print("No invisible characters found")
    return


def main() -> None:
    cwd = Path.cwd()
    args = sys.argv[1:]
    files = [Path(p) for p in args] if args else get_nobinary(cwd)
    for f in files:
        process_file(f)


if __name__ == "__main__":
    raise SystemExit(main())
