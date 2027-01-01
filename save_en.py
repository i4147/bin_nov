#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Dump the English text of a JSON record list into a .txt file.

## Goal
Given a JSON file containing a list of objects, write every record's English text field to a sibling .txt file, one entry per line.

## Interface
- main() -> None — takes sys.argv[1] as the input path (as a Path); the output path is the same path with its suffix replaced by .txt (Path.with_suffix).
Entry: raise SystemExit(main()) under a main guard; main returns None so the exit code is 0.

## Behavior & Invariants
- Load the input as JSON (UTF-8); it must decode to a list of objects, each carrying an "en" key holding a string.
- Write each record's en value followed by a newline to the output, in list order; the file therefore ends with a newline.
- Print "Saved English text to <output_path>".
- A record missing the en key raises KeyError; JSON that is not a list of objects fails on iteration; both unhandled.
- Input and output are both UTF-8; no other transformation of the text.

## Constraints
- .
- Do NOT include from __future__ import annotations (not used).
- Stdlib only: json, pathlib, sys. No argparse, no third-party dependencies.
"""

import json
from pathlib import Path
import sys


def main() -> None:
    input_path = Path(sys.argv[1])
    output_path = input_path.with_suffix(".txt")

    with input_path.open("r", encoding="utf-8") as file:
        records = json.load(file)

    with output_path.open("w", encoding="utf-8") as file:
        for record in records:
            file.write(record["en"] + "\n")

    print(f"Saved English text to {output_path}")


if __name__ == "__main__":
    raise SystemExit(main())
