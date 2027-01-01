#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Detect the language of every text file in the current tree with pycld2 and print a table.

## Goal
Walk the current directory (hidden entries ignored), read each file, guess its language with pycld2, and print one row per file: path, detected language, probability, and a snippet of the content.

## Interface
- detect_language(text: str) -> tuple[str, float]: calls pycld2.detect(text); returns (language name, probability) from the first details entry, or ("unknown", 0.0) when details is empty; any exception yields ("error ({exception})", 0.0). Never raises.
- scan_and_detect(root_dir: Path) -> None: prints a flush header "File Path" (40 wide) | "pycld2" (15 wide) | Snippet, then one row per file: f"{path:<40} | {lang:<7} ({prob:2.0f}%) | {snippet}" where snippet is the first 40 characters with newlines replaced by spaces, plus "..." when the content is longer. Each row prints flushed immediately.
- Entry: guarded __main__ that calls scan_and_detect(Path.cwd()); no exit-code wrapper.

## Behavior & Invariants
- os.walk with in-place pruning of directory names starting with "."; hidden files (starting with ".") skipped; any path containing a .git part or being a symlink skipped.
- Files read with utf-8 and errors=ignore; blank content after strip is skipped; unreadable files are silently ignored (never crash).
- Traversal is os.walk order; no sorting of output rows.

## Constraints
Third-party: pycld2 (pycld2.detect returning reliable, bytes-found, details; details entries are (language-code, name, probability, ...) tuples), imported inside detect_language. Stdlib: __future__ annotations, os, pathlib. Termux shebang.
"""

from __future__ import annotations
import os
from pathlib import Path


def detect_language(text: str) -> tuple[str, float]:

    import pycld2 as cld2

    try:
        _is_reliable, _text_bytes_found, details = cld2.detect(text)
        lang = details[0][1] if details else "unknown"
        prob = details[0][2] if details else 0.0
    except Exception as e:
        lang, prob = f"error ({e!s})", 0.0
    return lang, prob


def scan_and_detect(root_dir: Path) -> None:

    print(f"{'File Path':<40} | {'pycld2':<15} | Snippet", flush=True)

    for root, dirs, files in os.walk(root_dir):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for file in files:
            if file.startswith("."):
                continue
            file_path = Path(root).joinpath(file)
            if ".git" in file_path.parts or file_path.is_symlink():
                continue
            try:
                with file_path.open(encoding="utf-8", errors="ignore") as f:
                    content = f.read().strip()
                if not content:
                    continue

                lang, prob = detect_language(content)
                snippet = content[:40].replace("\n", " ") + ("..." if len(content) > 40 else "")

                print(f"{file_path:<40} | {lang:<7} ({prob:2.0f}%) | {snippet}", flush=True)

            except Exception:
                pass


if __name__ == "__main__":
    cwd = Path.cwd()
    scan_and_detect(cwd)
