#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement to_unicode.py, a Termux script that turns literal backslash-x hex escape text inside a file into real characters, in place.

## Goal
Read a file, decode it, replace every occurrence of a literal escape sequence (a backslash character, the letter x, then exactly two hex digits) with the character that hex value encodes, and rewrite the file as UTF-8.

## Interface
- convert_to_readable(filename: str) -> None: all work wrapped in error handling; FileNotFoundError prints "Error: File '{filename}' not found."; any other failure prints "An error occurred: {e}". Neither exits nonzero.
- "__main__": with the wrong argument count print "Usage: python convert_script.py <filename>" and exit 0; with one argument convert it.
- ; from __future__ import annotations; stdlib pathlib, re, sys.

## Behavior
- Read bytes, then decode as UTF-8 ignoring undecodable bytes.
- Regex-substitute the escape pattern with a callback returning chr(int(hex digits, 16)); when that raises ValueError, keep the original matched text unchanged.
- Write the converted text back to the same path as UTF-8.

## Known Issues
The source pattern writes the escape with a single backslash before the x, which Python re rejects at compile time as an incomplete escape, so every call raises and the file is never modified. The correct pattern must match a literal backslash character followed by x and two hex digits (the backslash itself has to be escaped in the pattern). Also the inner latin-1 fallback was unreachable because the UTF-8 decode used errors="ignore"; one UTF-8/ignore decode is the correct behavior.
"""

from __future__ import annotations
from pathlib import Path
import re
import sys


def convert_to_readable(filename: str) -> None:
    outfile = Path(filename)
    try:
        content = Path(filename).read_bytes()
        try:
            decoded_content = content.decode("utf-8", errors="ignore")
        except:
            decoded_content = content.decode("latin-1", errors="ignore")

        def replace_hex(m):
            try:
                return chr(int(m.group(1), 16))
            except ValueError:
                return m.group(0)

        readable_content = re.sub(r"\\x([0-9a-fA-F]{2})", replace_hex, decoded_content)
        outfile.write_text(readable_content, encoding="utf-8")
    except FileNotFoundError:
        print(f"Error: File '{filename}' not found.")
    except Exception as e:
        print(f"An error occurred: {e}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python convert_script.py <filename>")
    else:
        fname = sys.argv[1]
        convert_to_readable(fname)
