#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that rewrites a small text file as one brace-wrapped, quoted list of its lines and copies the result to the clipboard.

## Goal
Turn a file's lines into a single Python-literal-style expression (handy for pasting lists), update the file in place, and put that text on the Termux clipboard.

## Interface
- def main() -> None; CLI takes one positional: the file path (sys.argv[1]).

## Behavior & Invariants
- Read the file as UTF-8 and strip whitespace from each line.
- Quote each line: wrap it in single quotes when the line contains a double quote, otherwise in double quotes.
- Join the quoted items with a comma and a space inside braces, producing one line like {a, b, c}; an empty file becomes {}.
- Overwrite the original file with that single line (UTF-8).
- Copy the text by running termux-clipboard-set as a subprocess with the text on stdin (text mode, captured output); on success print "✓ Updated and copied: <path>".
- When the termux-clipboard-set binary is missing (FileNotFoundError) print "✓ File updated: <path>" then "⚠ Install termux-api for clipboard support".
- main returns None, so the exit status is 0; a missing argument raises IndexError uncaught.

## Constraints
Stdlib only: pathlib, subprocess, sys.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path
import subprocess
import sys


def main() -> None:
    fn = sys.argv[1]
    path = Path(fn)
    with path.open(encoding="utf-8") as f:
        lines = [line.strip() for line in f]
    items = []
    for line in lines:
        quote_char = "'" if '"' in line else '"'
        items.append(f"{quote_char}{line}{quote_char}")
    formatted_content = "{" + ", ".join(items) + "}"
    path.write_text(formatted_content, encoding="utf-8")
    try:
        subprocess.run(["termux-clipboard-set"], input=formatted_content, text=True, capture_output=True)
        print(f"✓ Updated and copied: {path}")
    except FileNotFoundError:
        print(f"✓ File updated: {path}")
        print("⚠ Install termux-api for clipboard support")


if __name__ == "__main__":
    raise SystemExit(main())
