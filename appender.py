#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Append a fixed prompt text to every .txt file in the current directory.

## Goal
Reads the user's prompt file once and appends its content to each *.txt file in the working directory — a bulk "add the prompt to my notes" helper.

## Interface
No functions and no CLI arguments: the source file is always Path.home() / "prompt.txt"; targets are every *.txt in the current directory via Path.cwd().glob("*.txt") (non-recursive). All logic runs under a main guard.

## Behavior & Invariants
- Read prompt.txt once as UTF-8.
- For each matching file: read its current text (UTF-8) and rewrite it as old text plus the prompt text, then print a confirmation line consisting of a check mark (U+2713), a space, "Updated: ", and the file name.
- Per-file try/except Exception: on any failure (unreadable, decode error, permission) print a cross mark (U+2717), a space, "Error: ", the file name, " - ", and the exception message; then continue with the remaining files.
- prompt.txt itself is never modified; the glob does not match it unless it sits in the cwd with a .txt name.

## Constraints
- .
- Do NOT include from __future__ import annotations (not used).
- Stdlib only: pathlib. No argparse, no sys, no third-party dependencies.
"""

from pathlib import Path


if __name__ == "__main__":
    fn = Path.home() / "prompt.txt"  # (sys.argv[1])
    text = fn.read_text(encoding="utf-8")

    for py_file in Path.cwd().glob("*.txt"):
        try:
            py_file.write_text(py_file.read_text(encoding="utf-8") + text, encoding="utf-8")
            print(f"✓ Updated: {py_file.name}")
        except Exception as e:
            print(f"✗ Error: {py_file.name} - {e}")
