#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement reformatext.py, a Termux CLI tool that rewraps a plain-text file: sentences on their own lines, wrapped at a maximum width with comma-preferring break points, with a backup kept.

## Goal
Input: one text file path as the only CLI argument. The tool backs the file up, then rewrites it so each paragraph's sentences are split out and hard-wrapped, leaving the original untouched as a .bak copy. Output is progress/error messages on stdout; no exit codes beyond the usage check.

## Interface
- restructure_text_file(path: Path) -> None: performs backup, restructure, and rewrite; prints status messages; never raises for I/O problems.
- CLI: exactly one argument required; otherwise print "Usage: python script_name.py <filename>" and exit 1. Entry code sits under the main guard and calls restructure_text_file(Path(argv[1])).

## Behavior and Invariants
Missing file prints "Error: File not found at {path}" and returns. Read failures print an error and return. Backup: write the original content to a sibling file with ".bak" appended to the existing suffix (e.g. notes.txt becomes notes.txt.bak), print "Backup created at: {bak}"; backup failure prints an error and aborts without modifying the original.
Restructuring: split content into paragraphs on blank lines (double newline); blank paragraphs yield one empty output line each. Within a paragraph, split into sentences at whitespace that follows a sentence-ending punctuation (period, question mark, exclamation mark), but never at a period that is part of an abbreviation (word character, dot, word character, dot) or after a single capital initial followed by a lowercase word and a period. Empty sentences are dropped. Wrap each sentence greedily at 120 characters: when adding the next word would exceed the limit and the current line is nonempty, flush the line; if any word already on the line ends with a comma, break after the last such comma, carrying the remainder over; otherwise start the new line with the word. Join all produced lines with single newlines and overwrite the original file; print "File successfully restructured: {path}" or an error on write failure.

## Constraints
; from __future__ import annotations. Stdlib only: pathlib, re, sys.
"""

from __future__ import annotations
from pathlib import Path
import re
import sys


def restructure_text_file(path: Path) -> None:
    if not path.is_file():
        print(f"Error: File not found at {path}")
        return
    try:
        with path.open("r", encoding="utf-8") as f:
            content = f.read()
    except Exception as e:
        print(f"Error reading file {path}: {e}")
        return
    bak_path = path.with_suffix(path.suffix + ".bak")
    try:
        with path.open("r", encoding="utf-8") as src, bak_path.open("w", encoding="utf-8") as dst:
            dst.write(src.read())
        print(f"Backup created at: {bak_path}")
    except Exception as e:
        print(f"Error creating backup file {bak_path}: {e}")
        return
    restructured_lines = []
    paragraphs = content.split("\n\n")
    for paragraph in paragraphs:
        if not paragraph.strip():
            restructured_lines.append("")
            continue
        sentences = re.split(r"(?<!\w\.\w.)(?<![A-Z][a-z]\.)(?<=\.|\?|!)\s+", paragraph)
        for sentence in sentences:
            if not sentence.strip():
                continue
            processed_sentence_parts = []
            current_line_length = 0
            words = sentence.split()
            current_line_words = []
            for word in words:
                potential_line_length = current_line_length + len(word) + (1 if current_line_words else 0)
                if potential_line_length > 120 and current_line_length > 0:
                    break_point = -1
                    for i, w in enumerate(current_line_words):
                        if w.endswith(","):
                            break_point = i
                    if break_point != -1:
                        processed_sentence_parts.append(" ".join(current_line_words[: break_point + 1]))
                        current_line_words = current_line_words[break_point + 1 :]
                        current_line_length = len(" ".join(current_line_words))
                    else:
                        processed_sentence_parts.append(" ".join(current_line_words))
                        current_line_words = [word]
                        current_line_length = len(word)
                else:
                    current_line_words.append(word)
                    current_line_length = potential_line_length
            if current_line_words:
                processed_sentence_parts.append(" ".join(current_line_words))
            restructured_lines.extend(processed_sentence_parts)
    try:
        with path.open("w", encoding="utf-8") as f:
            f.write("\n".join(restructured_lines))
        print(f"File successfully restructured: {path}")
    except Exception as e:
        print(f"Error writing to file {path}: {e}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python script_name.py <filename>")
        sys.exit(1)
    filename = sys.argv[1]
    path = Path(filename)
    restructure_text_file(path)
