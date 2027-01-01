#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement isnude.py, a Termux script that detects nude images with the nude detector and moves hits into a nude/ folder.

## Goal
Scan the current directory for .jpg, .jpeg, .png and .webp images, run the nude detector on each in parallel, and move flagged images into a nude subdirectory of the current directory.

## Interface
- Module-level side effects: nude_path = Path("nude") with nude_path.mkdir(exist_ok=True) executed at import; RESIZE = True exactly when "-r" appears in sys.argv.
- check_nude(path: str) -> bool: imports cv2 and nude inside. Read image dimensions from cv2.imread(path) (first two shape entries). Build nude.Nude(path); when the image exceeds 800 pixels in either dimension and RESIZE is set, call n.resize(maxheight=800, maxwidth=800) before parsing; then n.parse(); print(n); return bool(n.result).
- process_file(path) -> None: skip any path with a "nude" component; print the bare file name; on a positive check print via dh.cprint("{file name} is nude", color="cyan") and rename the file into nude_path under the same name.
- "__main__": files = dh.get_files(cwd, ext=[".jpg", ".jpeg", ".png", ".webp"]); dh.mpf(process_file, files).
- ; from __future__ import annotations; stdlib pathlib and sys plus dh; third-party cv2 and nude.

## Behavior
dh helpers: get_files(root, ext=[...]) and mpf parallel map plus cprint. Unreadable images crash their worker (imread returns None); renaming onto an existing nude/ name overwrites it.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import cprint, get_files, mpf


nude_path = Path("nude")
nude_path.mkdir(exist_ok=True)
RESIZE = "-r" in sys.argv


def check_nude(path: str) -> bool:
    import cv2
    import nude

    img = cv2.imread(path)
    h, w = img.shape[:2]
    n = nude.Nude(path)
    if (h > 800 or w > 800) and RESIZE:
        n.resize(maxheight=800, maxwidth=800)
    n.parse()
    del img, h, w
    print(n)
    return bool(n.result)


def process_file(path) -> None:
    path = Path(path)
    if "nude" in path.parts:
        return
    print(f"{path.name}")
    if check_nude(str(path)):
        cprint(f"{path.name} is nude", color="cyan")
        new_path = nude_path / path.name
        path.rename(new_path)


if __name__ == "__main__":
    cwd = Path.cwd()
    files = get_files(cwd, ext=[".jpg", ".jpeg", ".png", ".webp"])
    mpf(process_file, files)
