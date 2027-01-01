#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that classifies images in the working directory with a nude-detection model.

## Goal
Detect and report the class and score for each image file in the current directory, skipping anything already filed under NSFW output folders, and pre-create the sorting folders.

## Interface
- Module-level constants safe_path = Path("safe"), sexy_path = Path("sexy"), porn_path = Path("porn"), each created with mkdir(exist_ok=True) at import.
- def check_porn(path: str): lazily import NudeDetector from nudenet, instantiate it, and return its detect(path) result.
- def process_file(path) -> None: skip or classify and print.
- Entry: files = dh.get_files(cwd, ext=[".jpg", ".jpeg", ".png", ".webp"]); dh.mpf(process_file, files).

## Behavior & Invariants
- process_file skips any path whose parts contain "porn", "nude", "safr", or "sexy".
- Otherwise it prints via dh.cprint the line "<name> is <class> <score>" in cyan, where class and score come from the detection result for that image.
- Detection runs inside the worker processes; the model is instantiated per call.

## Spec Gaps
nudenet's detect returns a list of per-box detection mappings, while the print treats the result as a single mapping with class and score keys. The rule for selecting which detection to print is unspecified; pick one detection entry and document the choice.

## Constraints
Stdlib: pathlib. Third-party: dh (cprint, get_files, mpf) and nudenet (NudeDetector().detect(image_path) returning detection dicts with class, score, box keys).  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path

from dh import cprint, get_files, mpf


safe_path = Path("safe")
sexy_path = Path("sexy")
porn_path = Path("porn")
safe_path.mkdir(exist_ok=True)
sexy_path.mkdir(exist_ok=True)
porn_path.mkdir(exist_ok=True)


def check_porn(path: str):
    from nudenet import NudeDetector

    det = NudeDetector()
    return det.detect(path)


def process_file(path) -> None:
    path = Path(path)
    if "porn" in path.parts:
        return
    if "nude" in path.parts:
        return
    if "safr" in path.parts:
        return
    if "sexy" in path.parts:
        return
    result = check_porn(str(path))
    cprint(f"{path.name} is {result['class']} {result['score']}", color="cyan")


if __name__ == "__main__":
    cwd = Path.cwd()
    files = get_files(cwd, ext=[".jpg", ".jpeg", ".png", ".webp"])
    mpf(process_file, files)
