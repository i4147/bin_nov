#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Move a file into the shared Android documents folder /sdcard/doc.

## Goal
Termux CLI utility that acts as a "move to doc folder" command. Input: one path given as the first command-line argument. The file's bytes are placed in /sdcard/doc under the same name and the original is deleted.

## Interface
Single public function:
- process_file(path) -> None — copies the file at path to /sdcard/doc/<basename> and removes the original on success.
Script entry, under a main guard: build Path(sys.argv[1]) and call process_file with it.

## Behavior & Invariants
- The destination directory /sdcard/doc must exist; create it with mkdir(exist_ok=True) when missing.
- Copy bytes verbatim (read_bytes / write_bytes) so any file type is safe.
- If the target name already exists, never overwrite: print "target file : <target name> exists. remove it and try again", leave both files untouched, and exit normally with code 0.
- On success print "done." and delete the source file (unlink).
- A missing CLI argument is not handled: Path(sys.argv[1]) raises an unhandled IndexError.

## Constraints
- ; include from __future__ import annotations.
- Stdlib only: pathlib, sys. No argparse, no third-party dependencies.
"""

from __future__ import annotations
from pathlib import Path
import sys


def process_file(path) -> None:
    content = path.read_bytes()
    target_dir = Path("/sdcard/doc")
    if not target_dir.exists():
        target_dir.mkdir(exist_ok=True)
    target_path = target_dir / path.name
    if not target_path.exists():
        target_path.write_bytes(content)
        path.unlink()
        print("done.")
    else:
        print(f"target file : {target_path.name} exists. remove it and try again")


if __name__ == "__main__":
    fn = Path(sys.argv[1])
    process_file(fn)
