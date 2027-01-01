#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Replace exotic Unicode whitespace in a file with plain spaces.

## Goal
In-place text cleaner for Termux: read a text file, normalize invisible and exotic whitespace characters to ordinary spaces or delete them, and rewrite the same file as UTF-8.

## Interface
- normalize_white_space(input_path: str) -> None — reads input_path, cleans it, and writes the cleaned text back to the same path.
Entry (main guard): the path comes from sys.argv[1]; no validation, so a missing argument raises an unhandled IndexError.

## Behavior & Invariants
- Read with encoding utf-8 and errors="ignore": undecodable bytes are silently dropped, never an exception.
- First substitution: replace each of the following characters with a single regular space (U+0020): non-breaking space U+00A0; the range U+2000 through U+200F (enquad through right-to-left mark); line separator U+2028; paragraph separator U+2029; narrow no-break space U+202F; medium mathematical space U+205F; ideographic space U+3000; byte order mark U+FEFF.
- Second substitution: delete (replace with the empty string) zero-width space, zero-width non-joiner, and zero-width joiner (U+200B, U+200C, U+200D) and any remaining U+FEFF.
- Write back with encoding utf-8; all other characters are unchanged; no backup copy is made.

## Constraints

- Stdlib only: pathlib, re, sys. No argparse, no third-party dependencies.
"""

from __future__ import annotations
from pathlib import Path
import re
import sys


def normalize_white_space(input_path: str) -> None:
    text = Path(input_path).read_text(encoding="utf-8", errors="ignore")
    cleaned = re.sub(r"[\u00A0\u2000-\u200F\u2028\u2029\u202F\u205F\u3000\uFEFF]", " ", text)
    cleaned = re.sub(r"[\u200B-\u200D\uFEFF]", "", cleaned)
    Path(input_path).write_text(cleaned, encoding="utf-8")


if __name__ == "__main__":
    fname = sys.argv[1]
    normalize_white_space(fname)
