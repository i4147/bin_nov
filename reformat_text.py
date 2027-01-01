#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Reformat a text file so each sentence sits on its own line, backing up the original first.

## Goal
Rewrite a UTF-8 text file so that within every paragraph each sentence becomes one line, and sentences longer than 120 characters are wrapped at punctuation. A .bak backup of the original is written before any modification.

## Interface
Constants: MAX_LEN = 120; BREAK_PUNCTS = [",", ";", ":", "?"].
- split_sentences(text: str): findall of regex [^.!]+[.!] with MULTILINE and DOTALL; returns stripped, non-empty sentence strings. Only "." and "!" terminate sentences; "?" does not (it is only a wrap point).
- break_long_sentence(sentence: str, max_len: int = MAX_LEN): repeatedly splits an over-long sentence. In each window of the first max_len characters, break after the last occurrence of any BREAK_PUNCTS character; if none is present, break exactly at max_len. Appended pieces are stripped; the final remainder is appended if non-empty. Returns the list of pieces.
- restructure_paragraph(paragraph: str) -> str: split into sentences, break each with MAX_LEN, join all resulting lines with newline characters.
- restructure_file(path: Path) -> None: reads with encoding utf-8, errors=ignore; writes the original text to path with suffix .bak appended (same suffix kept); splits paragraphs on blank-line runs (a newline, optional whitespace, another newline, MULTILINE) of the stripped text; restructures each paragraph; joins paragraphs with blank lines and adds one trailing newline; writes back in-place.
- main() -> None: argv-driven; entry raise SystemExit(main()) with exit code 0 on success.

## Behavior & Invariants
- CLI: one positional filename. Missing argument prints "Usage: python restructure_text.py <filename>" and exits 1. Nonexistent path prints "Error: file '{path}' does not exist." and exits 1.
- Backup is always written before rewriting, even if the new text equals the old.

## Constraints
Stdlib only: __future__ annotations, pathlib, re, sys. Termux shebang required.
"""

from __future__ import annotations
from pathlib import Path
import re
import sys


MAX_LEN = 120
BREAK_PUNCTS = [",", ";", ":", "?"]


def split_sentences(text: str):
    pattern = re.compile(r"[^.!]+[.!]", re.MULTILINE | re.DOTALL)
    sentences = pattern.findall(text)
    return [s.strip() for s in sentences if s.strip()]


def break_long_sentence(sentence: str, max_len: int = MAX_LEN):
    parts = []
    while len(sentence) > max_len:
        break_pos = -1
        window = sentence[:max_len]
        for p in BREAK_PUNCTS:
            pos = window.rfind(p)
            break_pos = max(break_pos, pos)
        if break_pos < 0:
            break_pos = max_len
        parts.append(sentence[: break_pos + 1].strip())
        sentence = sentence[break_pos + 1 :].strip()
    if sentence:
        parts.append(sentence.strip())
    return parts


def restructure_paragraph(paragraph: str) -> str:
    sentences = split_sentences(paragraph)
    lines = []
    for s in sentences:
        lines.extend(break_long_sentence(s, MAX_LEN))
    return "\n".join(lines)


def restructure_file(path: Path) -> None:
    backup = path.with_suffix(path.suffix + ".bak")
    text = path.read_text(encoding="utf-8", errors="ignore")
    backup.write_text(text, encoding="utf-8")
    paragraphs = re.split(r"\n\s*\n", text.strip(), flags=re.MULTILINE)
    new_paragraphs = [restructure_paragraph(p) for p in paragraphs]
    new_text = "\n\n".join(new_paragraphs) + "\n"
    path.write_text(new_text, encoding="utf-8")


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python restructure_text.py <filename>")
        sys.exit(1)
    file_arg = Path(sys.argv[1])
    if not file_arg.exists():
        print(f"Error: file '{file_arg}' does not exist.")
        sys.exit(1)
    restructure_file(file_arg)


if __name__ == "__main__":
    raise SystemExit(main())
