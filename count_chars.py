#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Count the characters of a UTF-8 text file.

## Goal
Tiny Termux script: print how many characters a file contains. Input: a file path from the first command-line argument. Output: one line "Number of characters in '<file>': <count>".

## Interface
No functions; all logic runs under a main guard. Usage contract: exactly one argument; with any other count print "Usage: python count_chars_of_input_file.py <input_file>" and exit 1.

## Behavior & Invariants
- Open the file via Path.open(encoding="utf-8"), read the entire content, and print the count as the length of the decoded text (newline characters are included in the count).
- FileNotFoundError: print "Error: File '<file>' not found." and exit 1.
- Reading as UTF-8 means input that is not valid UTF-8 raises an unhandled UnicodeDecodeError.
- Exit code 0 on success; 1 on usage error or missing file.

## Constraints
- ; include from __future__ import annotations.
- Stdlib only: pathlib, sys. No argparse, no third-party dependencies.
"""

from __future__ import annotations
from pathlib import Path
import sys


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python count_chars_of_input_file.py <input_file>")
        sys.exit(1)
    input_file = sys.argv[1]
    try:
        with Path(input_file).open(encoding="utf-8") as file:
            content = file.read()
            char_count = len(content)
            print(f"Number of characters in '{input_file}': {char_count}")
    except FileNotFoundError:
        print(f"Error: File '{input_file}' not found.")
        sys.exit(1)
