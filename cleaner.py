#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement cleaner.py, a Termux script that sanitizes a captured terminal transcript in place.

## Goal
Strip terminal control noise from a transcript file, leaving clean readable text, overwriting the input file.

## Interface
- clean_terminal_transcript(path): read the file UTF-8 with errors="replace", clean it, rewrite the same path as UTF-8, and print "Cleaned: {path}".
- "__main__": require exactly one argument; otherwise print "Usage: {sys.argv[0]} <transcript_file>" and exit 1.
- ; from __future__ import annotations; stdlib re and sys only.

## Behavior
Cleaning passes, applied in order:
1. Remove ANSI escape sequences: ESC (hex 1B) followed by a CSI sequence (left bracket, optional digits and semicolons, final byte among m A B C D E F G H J K S T f h i l m n p r s u); OSC sequences (ESC right bracket through the terminating BEL, hex 07); and charset designators (ESC plus one of the parentheses characters followed by one of A B 0 1 2).
2. Convert CRLF and lone CR to LF.
3. Repeatedly delete a character immediately followed by a backspace until no backspace remains, emulating terminal overstrike.
4. Delete NUL bytes, then remove all remaining control characters in the ranges hex 01 to 08, hex 0B, hex 0C, hex 0E to 1F, and hex 7F, preserving tabs and newlines.
5. Collapse any run of three or more consecutive newlines to two.
6. Right-strip every line, strip trailing blank lines, and end the file with exactly one newline.
"""

from __future__ import annotations
import re
import sys


def clean_terminal_transcript(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        content = f.read()
    ansi_escape = re.compile(r"\x1b(\[[0-9;]*[mABCDEFGHJKSTfhilmnprsu]|\][^\x07]*\x07|[()][AB012])")
    content = ansi_escape.sub("", content)
    content = content.replace("\r\n", "\n")
    content = content.replace("\r", "\n")
    while "\x08" in content:
        content = re.sub(r".\x08", "", content)
    content = content.replace("\x00", "")
    content = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", "", content)
    content = re.sub(r"\n{3,}", "\n\n", content)
    content = "\n".join(line.rstrip() for line in content.splitlines())
    content = content.rstrip("\n") + "\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"Cleaned: {path}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <transcript_file>")
        sys.exit(1)
    clean_terminal_transcript(sys.argv[1])
