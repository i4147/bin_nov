#!/data/data/com.termux/files/usr/bin/env python

from __future__ import annotations
from pathlib import Path
import sys

from dh import fsz, should_skip
from fastwalk import walk_files


PATTERNS = (
    ".DS_Store",
    ".AppleDouble",
    ".LSOverride",
    ".TemporaryItems",
    ".Spotlight-V100",
    ".Trashes",
    "._*",
    ".com.apple.*",
    "*.exe",
    "*.dll",
    "*.sys",
    "*.bat",
    "*.cmd",
    "*.com",
    "*.msi",
    "*.scr",
    "*.lnk",
    "*.pyd",
    "*.dylib",
)


def main() -> None:
    cwd = Path.cwd()
    total = 0
    found = 0
    tagged = []
    for item in walk_files(cwd):
        if should_skip(item):
            continue
        if item.is_file() and item.name.endswith(PATTERNS):
            print(f"{item.name} will be removed.")
            total += item.stat().st_size
            tagged.append(item)
            found += 1

    if not found:
        print("nothing found")
        sys.exit(0)
    print("continue with deletion?")
    ans = input("y/n ?")
    if ans.lower() != "y":
        sys.exit(1)

    for k in tagged:
        k.unlink()

    print(f"space freed: {fsz(total)}")


if __name__ == "__main__":
    raise SystemExit(main())
