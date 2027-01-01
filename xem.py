#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Extract data-URI base64 assets embedded in HTML files into a local directory, deduplicated by content.

## Goal
Scan HTML text for data:mime;base64 payloads, decode them, and write each unique asset into extracted_base64/ named by a 15-character sha256 prefix and an extension inferred from the MIME type. Repeated identical content across the run is saved once.

## Interface
Constants: OUTPUT_DIR = Path("extracted_base64"); DATA_URL_RE matches case-insensitively on data: followed by a MIME type (letters, digits, hyphen, dot, plus, slash, underscore), then ";base64," and the base64 alphabet plus whitespace.
- infer_extension(mime): looks up mime.lower() in dh.MIME2EXT and returns the first candidate of its value; unknown MIME falls back to the first character of the subtype after the last "/".
- decode_base64(data): strips all whitespace characters, then base64.b64decode with validate=False.
- content_hash(data): first 15 hex characters of sha256.
- extract_from_html(html): generator yielding (mime, decoded bytes) per regex match; matches whose decode raises are silently skipped.
- save_asset(mime, data) -> Path: creates OUTPUT_DIR (parents, exist_ok), writes {digest}.{ext} only when absent, returns the path.
- main(): returns None; entry raise SystemExit(main()), exit code 0.

## Behavior & Invariants
- Input selection: argv paths (wrapped as Path) if any are given, otherwise dh.get_nobinary(cwd), the non-binary text files under the current directory.
- A file whose read (utf-8, errors=ignore) raises is skipped entirely.
- Dedup is global across all files via a seen-hash set; the count printed is unique assets actually written candidates.
- Final line: "{n} elements extracted."

## Constraints
Stdlib: base64, collections.abc Iterable, hashlib, pathlib, re, sys. Third-party: dh (MIME2EXT mapping, get_nobinary). NO __future__ import in this module. Termux shebang.
"""

import base64
from collections.abc import Iterable
import hashlib
from pathlib import Path
import re
import sys

from dh import MIME2EXT, get_nobinary


OUTPUT_DIR = Path("extracted_base64")
DATA_URL_RE = re.compile("data:(?P<mime>[-\\w.+/]+);base64,(?P<data>[A-Za-z0-9+/=\\s]+)", re.IGNORECASE)


def infer_extension(mime):
    return MIME2EXT.get(mime.lower(), mime.rsplit("/", maxsplit=1)[-1])[0]


def decode_base64(data):
    cleaned = "".join(data.split())
    return base64.b64decode(cleaned, validate=False)


def content_hash(data):
    return hashlib.sha256(data).hexdigest()[:15]


def extract_from_html(html):
    for matchz in DATA_URL_RE.finditer(html):
        mime = matchz.group("mime")
        raw_data = matchz.group("data")
        try:
            decoded = decode_base64(raw_data)
        except Exception:
            continue
        yield (mime, decoded)


def save_asset(mime, data):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    ext = infer_extension(mime)
    digest = content_hash(data)
    filename = f"{digest}.{ext}"
    path = OUTPUT_DIR / filename
    if not path.exists():
        path.write_bytes(data)
    return path


def main():
    cwd = Path.cwd()
    seen_hashes = set()
    extracted_count = 0
    args = sys.argv[1:]
    files = [Path(p) for p in args] if args else get_nobinary(cwd)
    for html_file in files:
        try:
            html = html_file.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for mime, data in extract_from_html(html):
            digest = content_hash(data)
            if digest in seen_hashes:
                continue
            seen_hashes.add(digest)
            save_asset(mime, data)
            extracted_count += 1
    print(f"{extracted_count} elements extracted.")


if __name__ == "__main__":
    raise SystemExit(main())
