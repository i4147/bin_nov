#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement fixindent.py, a heuristic re-indenter for Python source files that rebuilds indentation from block keywords alone.

## Goal
Read a Python file, discard any existing indentation, and re-emit every line at an indent level derived from block-starting and block-ending keywords, writing the result in place (or to an explicit output path).

## Interface
- fix_python_indentation(input_path: Path, output_path: Path | None = None, indent_size=4) -> bool: performs the fix; true on success.
Script entry (main guard, no main function): input file from argv[1]; the output path is the input with its stem suffixed to <stem>_fixed; when the function returns false print There was an error modifying the file.

## Behavior and Invariants
- Missing input: print the Persian error message meaning input file not found (with the path) and return False.
- Processing rules per line, tracking current_indent_level starting at 0: blank lines are emitted as bare newlines. A line whose first word is return, break, continue, pass, or raise, when the level is above zero and the previous non-empty-checked line does not end with a colon, decrements the level (never below zero) before emission. Every stripped line is emitted prefixed by indent_size spaces per level, plus a trailing newline. A line ending with a colon whose first word (splitting on spaces only) is def, class, if, for, while, with, try, except, finally, elif, or else, or is lambda with a colon present, increments the level after emission.
- Output file: output_path when given, else the input path itself; write UTF-8; success prints the Persian message meaning the file was fixed successfully (with the path) and returns True. OSError on write prints the Persian write-error message with the exception and returns False.
- All messages are in Persian exactly as specified behaviorally above.

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib only: pathlib, sys. No argparse, no external dependencies, single function plus main guard.

## Known Issues
The source contained a dead no-op startswith expression after the colon rule; it has no effect and must not be reproduced.
"""

from __future__ import annotations
from pathlib import Path
import sys


def fix_python_indentation(input_path: Path, output_path: Path | None = None, indent_size=4) -> bool:
    if not Path(input_path).exists():
        print(f"خطا: فایل ورودی یافت نشد: {input_path}")
        return False
    fixed_lines = []
    current_indent_level = 0
    block_starters = ["def", "class", "if", "for", "while", "with", "try", "except", "finally", "elif", "else"]
    block_enders = ["return", "break", "continue", "pass", "raise"]
    with Path(input_path).open(encoding="utf-8") as f:
        lines = f.readlines()
    for i, line in enumerate(lines):
        stripped_line = line.strip()
        if not stripped_line:
            fixed_lines.append("\n")
            continue
        if (
            (any(stripped_line.startswith(end_word) for end_word in block_enders) and current_indent_level > 0)
            and i > 0
            and not lines[i - 1].strip().endswith(":")
        ):
            current_indent_level = max(0, current_indent_level - 1)
        fixed_lines.append(" " * (current_indent_level * indent_size) + stripped_line + "\n")
        if stripped_line.endswith(":"):
            first_word = stripped_line.split(" ")[0]
            if first_word in block_starters or (first_word == "lambda" and ":" in stripped_line):
                current_indent_level += 1
        stripped_line.startswith(("elif", "else"))
    final_output_path = output_path or input_path
    try:
        with Path(final_output_path).open("w", encoding="utf-8") as f:
            f.writelines(fixed_lines)
        print(f"فایل با موفقیت اصلاح شد: {final_output_path}")
        return True
    except OSError as e:
        print(f"خطا در نوشتن فایل خروجی: {e}")
        return False


if __name__ == "__main__":
    inf = Path(sys.argv[1])
    outf = inf.with_stem(inf.stem + "_fixed")
    if not fix_python_indentation(inf, outf):
        print("There was an error modifying the file.")
