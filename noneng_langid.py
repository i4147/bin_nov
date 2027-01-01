#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement noneng_langid.py, a Termux CLI tool that reports every sufficiently long line of text that is not English, using py3langid.

## Goal
Walk the current directory (ROOT = Path.cwd()), decode each candidate text file, classify every line of minimum length, and print non-English lines as "{relative_path}:{lineno} [{lang} {confidence:.2f}] {line}" with the path in yellow and the bracketed tag in magenta, flushing stdout after each hit.

## Interface
Constants: SKIP_EXTS - set of binary/media suffixes (.pyc, .pyo, .so, .dll, .dylib, .exe, .bin, .jpg, .jpeg, .png, .gif, .webp, .pdf, .zip, .tar, .gz, .7z, .rar, .mp3, .mp4, .mov, .avi, .ico); MIN_LEN = 12; MIN_CONF = 0.65; RESET, BOLD, YELLOW, MAGENTA - ANSI escape-string constants (reset, bold, yellow, magenta) used inline in printed lines.
- walk_files(root: Path) -> Iterator[Path]: one level at a time via iterdir; recursion skips directory names in dh.SKIP_DIRS and any name starting with a dot; skips files whose lowercase suffix is in SKIP_EXTS.
- decode_text(path: Path) -> str | None: read bytes; OSError means None; a NUL byte in the first 4096 bytes means binary, None; otherwise try decoding as utf-8, then utf-16, then latin-1; if all fail, None.
- iter_lines(text: str) -> Iterator[tuple[int, str]]: yields (lineno starting at 1, stripped line) for lines of length >= MIN_LEN containing at least one alphabetic character.
- detect(text: str) -> tuple: returns (language_code, confidence). Uses py3langid.rank: empty results give (None, 0.0); a single result gives confidence 1.0; otherwise confidence = 1.0 / (1.0 + exp(second_score - top_score)), with OverflowError mapping to 0.0.
- main() -> None. Entry: raise SystemExit(main()) under the main guard.

## Behavior and Invariants
main prints a bold "Scanning: {ROOT}" header. Files that fail decoding are silently skipped. Only lines where a language was detected, the language is not "en", and confidence >= MIN_CONF are printed. Detection runs per line, not per file.

## Constraints
; from __future__ import annotations. Stdlib: math, pathlib, sys, typing (Iterator, TYPE_CHECKING). External dh: SKIP_DIRS (set of directory names to ignore). Third-party: py3langid - rank(text) returns a list of (language, score) pairs ordered best first; imported lazily inside detect.
"""

from __future__ import annotations
import math
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Iterator

from dh import SKIP_DIRS


ROOT = Path.cwd()
SKIP_EXTS: set[str] = {
    ".pyc",
    ".pyo",
    ".so",
    ".dll",
    ".dylib",
    ".exe",
    ".bin",
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".7z",
    ".rar",
    ".mp3",
    ".mp4",
    ".mov",
    ".avi",
    ".ico",
}
MIN_LEN: int = 12
MIN_CONF: float = 0.65
RESET: str = "\033[0m"
BOLD: str = "\033[1m"
YELLOW: str = "\033[33m"
MAGENTA: str = "\033[35m"


def walk_files(root: Path) -> Iterator[Path]:

    for path in root.iterdir():
        if path.is_dir():
            if path.name in SKIP_DIRS or path.name.startswith("."):
                continue
            yield from walk_files(path)
        elif path.is_file():
            if path.suffix.lower() in SKIP_EXTS:
                continue
            yield path


def decode_text(path: Path) -> str | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in data[:4096]:
        return None
    for enc in ("utf-8", "utf-16", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return None


def iter_lines(text: str) -> Iterator[tuple[int, str]]:
    for lineno, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if len(line) >= MIN_LEN and any(ch.isalpha() for ch in line):
            yield lineno, line


def detect(text: str):

    import py3langid as langid

    results = langid.rank(text)
    if not results:
        return None, 0.0
    top_lang, top_score = results[0]
    if len(results) >= 2:
        second_score = results[1][1]
        try:
            conf = 1.0 / (1.0 + math.exp(second_score - top_score))
        except OverflowError:
            conf = 0.0
    else:
        conf = 1.0
    return top_lang, conf


def main() -> None:

    print(f"{BOLD}Scanning: {ROOT}{RESET}")
    for path in walk_files(ROOT):
        text = decode_text(path)
        if text is None:
            continue
        rel = path.relative_to(ROOT)
        for lineno, line in iter_lines(text):
            lang, conf = detect(line)
            if lang and lang != "en" and conf >= MIN_CONF:
                print(f"{YELLOW}{rel}:{lineno}{RESET} {MAGENTA}[{lang} {conf:.2f}]{RESET} {line}")
                sys.stdout.flush()


if __name__ == "__main__":
    raise SystemExit(main())
