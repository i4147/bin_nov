#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux script that copies the largest cached Telegram media file into Downloads under a random name.

## Goal
Grab the biggest file from the Telegram app cache directory and save it as /sdcard/Download/<random>.mkv.

## Interface
- def copy_largest_file(source_dir, dest) -> None (untyped parameters preserved).
- def get_random_filename(length: int = 6) -> str: returns exactly length lowercase ASCII letters.
- Entry: source = Path("/sdcard/Android/data/org.telegram.messenger/cache"); dest = Path("/sdcard/Download/<random>.mkv") using the default random name; then copy_largest_file(source, dest).

## Behavior & Invariants
- Only direct children of source_dir are considered (iterdir); only regular files; the largest by st_size wins, with strictly-greater comparison so the first-seen file wins ties.
- The copy is byte-for-byte via dest.write_bytes(largest.read_bytes()), overwriting any existing destination.
- On success print "<dest.name> (<size in MB>)" where MB is bytes divided by 1048576.
- A directory with no files copies nothing and prints nothing.
- A missing source directory propagates FileNotFoundError uncaught.

## Constraints
Stdlib only: pathlib, random.choice, string.ascii_lowercase.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path
from random import choice
from string import ascii_lowercase


def copy_largest_file(source_dir, dest):
    largest = None
    max = -1
    for path in source_dir.iterdir():
        if path.is_file():
            size = path.stat().st_size
            if size > max:
                max = size
                largest = path
    if largest:
        dest.write_bytes(largest.read_bytes())
        print(f"{dest.name} ({max / (1024 * 1024)} MB)")


def get_random_filename(length: int = 6) -> str:

    letters: str = ascii_lowercase
    return "".join(choice(letters) for _ in range(length))


if __name__ == "__main__":
    source = Path("/sdcard/Android/data/org.telegram.messenger/cache")
    dest = Path(f"/sdcard/Download/{get_random_filename()}.mkv")
    copy_largest_file(source, dest)
