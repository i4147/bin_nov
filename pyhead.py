#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Print the first kilobyte of a file, with a raw-byte fallback.

## Goal
CLI: python pyhead.py FILE. Prints the first 1024 characters of the file read as UTF-8 with decode errors ignored; if that text read fails for any reason, falls back to printing the first 1024 raw bytes. Importing the module does nothing.

## Interface
No functions; script contract only. argv[1] is the file and is required; no flags. Output: the 1024-character (or 1024-byte) prefix, followed by the newline that print() appends.

## Behavior
- fn = Path(sys.argv[1]).
- First attempt, wrapped in try: fn.open(encoding="utf-8", errors="ignore") and print(f.read(1024)). Decode errors cannot occur because errors="ignore" silently drops bad bytes.
- The except is bare: ANY exception on the text path triggers the fallback fn.open("rb") and print(f.read(1024)), where the bytes object is printed in its Python bytes literal form.
- If the fallback also fails (for example the file does not exist, so both opens raise), that second exception propagates as an unhandled traceback.
- Files shorter than 1024 units print in full; the read is characters for text mode and bytes for binary mode.

## Constraints
- stdlib only: pathlib, sys.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import sys


if __name__ == "__main__":
    fn = Path(sys.argv[1])
    try:
        with fn.open(encoding="utf-8", errors="ignore") as f:
            print(f.read(1024))
    except:
        with fn.open("rb") as f:
            print(f.read(1024))
