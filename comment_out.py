#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Comment out a range of lines in a file, choosing the comment opener by file extension.

## Interface
- EXTENSION_COMMENTS: module dict mapping lowercase extensions to comment openers: .py .sh .yaml .yml .rb -> "#", .js .ts .cpp .c .java .go -> "//", .html -> "<!--", .css -> "/*". Unknown extensions default to "#".
- main(): the entire CLI; entry raise SystemExit(main()).

## Behavior & Invariants
- CLI: python comment_range.py <filename> <start_line> <end_line> (1-based, inclusive). Fewer than 3 arguments prints "Error: Missing arguments." plus the usage line and exits 1. Non-integer line numbers print "Error: Start and end lines must be valid integers." and exit 1. start below 1 or end below start prints "Error: Line numbers must start from 1, and end line must be >= start line." and exits 1. Missing file prints "Error: The file '{path}' does not exist." and exits 1.
- The comment opener is looked up from the lowercased extension.
- Lines are read with readlines (line endings preserved, encoding utf-8). A start line beyond the file length prints "Error: Start line ({start}) exceeds file length ({total} lines)." and exits 1. The end line is clamped to the file length (actual_end = min(end, total)).
- Each line in [start, actual_end] whose stripped content does not already begin with the opener gets "opener space" prefixed once; already-commented lines are left untouched. Openers are not closed (html/css get only the leading marker).
- The file is rewritten in place and "Success: Commented out lines {start} to {actual_end} in '{path}' using '{opener}'." is printed; exit code 0.

## Constraints
Stdlib only: __future__ annotations, os, sys. Termux shebang.
"""

from __future__ import annotations
import os
import sys


EXTENSION_COMMENTS = {
    ".py": "#",
    ".sh": "#",
    ".yaml": "#",
    ".yml": "#",
    ".rb": "#",
    ".js": "//",
    ".ts": "//",
    ".cpp": "//",
    ".c": "//",
    ".java": "//",
    ".go": "//",
    ".html": "<!--",
    ".css": "/*",
}


def main():
    if len(sys.argv) < 4:
        print("Error: Missing arguments.\nUsage: python comment_range.py <filename> <start_line> <end_line>")
        sys.exit(1)
    path = sys.argv[1]
    try:
        start_line = int(sys.argv[2])
        end_line = int(sys.argv[3])
    except ValueError:
        print("Error: Start and end lines must be valid integers.")
        sys.exit(1)
    if start_line < 1 or end_line < start_line:
        print("Error: Line numbers must start from 1, and end line must be >= start line.")
        sys.exit(1)
    if not os.path.exists(path):
        print(f"Error: The file '{path}' does not exist.")
        sys.exit(1)
    _, ext = os.path.splitext(path.lower())
    comment_char = EXTENSION_COMMENTS.get(ext, "#")
    with open(path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    total_lines = len(lines)
    if start_line > total_lines:
        print(f"Error: Start line ({start_line}) exceeds file length ({total_lines} lines).")
        sys.exit(1)
    actual_end = min(end_line, total_lines)
    for i in range(start_line - 1, actual_end):
        if not lines[i].strip().startswith(comment_char):
            lines[i] = f"{comment_char} {lines[i]}"
    with open(path, "w", encoding="utf-8") as f:
        f.writelines(lines)
    print(f"Success: Commented out lines {start_line} to {actual_end} in '{path}' using '{comment_char}'.")


if __name__ == "__main__":
    raise SystemExit(main())
