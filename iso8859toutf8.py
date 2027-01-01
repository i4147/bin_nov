#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Convert a Latin-1 (ISO-8859-1) text file to UTF-8 in place, keeping a backup.

## Goal
Re-encode one text file from ISO-8859-1 to UTF-8, saving the original bytes as a .bak copy beside it.

## Interface
- convert_in_place(filename) -> None — filename is a plain path string (no annotations on the parameter).
Entry (main guard): the file to convert is hardcoded to "script.sh" in the current directory; no CLI argument is read.

## Behavior & Invariants
- First copy filename to filename.bak with shutil.copy2 (metadata preserved); this backup is the read source, so the conversion cannot corrupt the original.
- Read the backup with codecs.open using encoding iso-8859-1 (Latin-1 decodes every possible byte, so reading never fails).
- Write the decoded text back over the original filename with codecs.open using encoding utf-8.
- Print "Converted <filename> (backup saved as <filename>.bak)".
- Running it on an already-UTF-8 file yields mojibake (each multibyte character becomes two Latin-1 characters); that is the caller's responsibility. A missing file raises FileNotFoundError from the copy step before anything is modified.

## Constraints

- Stdlib only: codecs, shutil. No argparse, no third-party dependencies.
"""

from __future__ import annotations
import codecs
import shutil


def convert_in_place(filename):
    backup = f"{filename}.bak"
    shutil.copy2(filename, backup)
    with codecs.open(backup, "r", encoding="iso-8859-1") as f:
        content = f.read()
    with codecs.open(filename, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"Converted {filename} (backup saved as {backup})")


if __name__ == "__main__":
    convert_in_place("script.sh")
