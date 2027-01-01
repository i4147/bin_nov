#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement ufa.py, a Termux script that decodes lines of text as Unicode escape bodies and prints raw and decoded forms.

## Goal
For each line of each selected text file, interpret the line as the payload of a unicode escape sequence, as if it were prefixed with the backslash-u marker, and print both the constructed escape string and its decoded text.

## Interface
- unicode_unescape(text: str) -> str: bytes(text, "utf-8").decode("unicode_escape").
- process_file(path: Path) -> None: read the file UTF-8 and splitlines; for each line build the marker string: the two-character sequence backslash followed by u, concatenated with the stripped line; decode it with unicode_unescape; print the constructed string, then print the decoded string.
- main() -> None: file selection: CLI args that are existing files pass a dh.is_binary(p) check and directories are expanded with dh.get_nobinary(dir); with no arguments use dh.get_nobinary(Path.cwd()). Files are processed sequentially in order.
- Entry: raise SystemExit(main()).

## Behavior
A line that does not form a valid escape body after the marker (for example non-hex digits) raises UnicodeDecodeError, terminating the run uncaught. Blank lines produce the marker alone and print an empty decode.

## Constraints
dh helpers: is_binary(path) binary detector; get_nobinary(root) yields text files under root. ; from __future__ import annotations; stdlib pathlib and sys plus dh. Never emit literal backslash escape sequences in output; describe them in words.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import get_nobinary, is_binary


def unicode_unescape(text: str) -> str:
    return bytes(text, "utf-8").decode("unicode_escape")


def process_file(path: Path) -> None:
    lines = path.read_text(encoding="utf-8").splitlines()
    path = Path(path)
    for line in lines:
        nl = r"\u" + str(line.strip())
        decoded = unicode_unescape(nl)
        print(nl)
        print(decoded)


def main() -> None:
    args = sys.argv[1:]
    cwd = Path.cwd()
    files = []
    if args:
        for arg in args:
            p = Path(arg)
            if p.is_file() and (not is_binary(p)):
                files.append(p)
            if p.is_dir():
                files.extend(get_nobinary(p))
    else:
        files = get_nobinary(cwd)
    for f in files:
        process_file(f)


if __name__ == "__main__":
    raise SystemExit(main())
