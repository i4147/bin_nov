#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement cleantext.py, a Termux script that strips control characters from a text file in place.

## Goal
Remove every control or format character from a file while preserving structure (newlines, carriage returns, tabs), rewriting the same file.

## Interface
- clean_file(filename: str) -> None: read all lines UTF-8; for each line drop every character whose unicodedata.category starts with "C" (control, format, surrogate, private-use, unassigned) except the newline, carriage return and tab characters, which are always kept; rewrite the file UTF-8 with the cleaned lines; print "Successfully cleaned: {filename}".
- Error handling: FileNotFoundError prints "Error: The file '{filename}' was not found."; any other exception prints "An error occurred: {e}". Neither path exits nonzero.
- "__main__": with fewer than two argv items print "Usage: python clean_text.py <filename>" (exit 0); otherwise clean argv[1].
- ; from __future__ import annotations; stdlib pathlib, sys and unicodedata only.

## Behavior
Line structure and indentation survive; only invisible and format characters vanish. The file is rewritten only after the whole content has been cleaned, so a crash mid-clean cannot truncate it partially. No third-party modules.
"""

from __future__ import annotations
from pathlib import Path
import sys
import unicodedata


def clean_file(filename: str) -> None:
    try:
        with Path(filename).open(encoding="utf-8") as f:
            lines = f.readlines()
        cleaned_lines = []
        for line in lines:
            cleaned_line = "".join(ch for ch in line if unicodedata.category(ch)[0] != "C" or ch in "\n\r\t")
            cleaned_lines.append(cleaned_line)
        with Path(filename).open("w", encoding="utf-8") as f:
            f.writelines(cleaned_lines)
        print(f"Successfully cleaned: {filename}")
    except FileNotFoundError:
        print(f"Error: The file '{filename}' was not found.")
    except Exception as e:
        print(f"An error occurred: {e}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python clean_text.py <filename>")
    else:
        target_file = sys.argv[1]
        clean_file(target_file)
