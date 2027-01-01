#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement nato.py, a CLI that converts text into NATO phonetic alphabet words.

## Interface
- NATO: dict mapping each uppercase letter A through Z to its NATO word: Alpha, Bravo, Charlie, Delta, Echo, Foxtrot, Golf, Hotel, India, Juliett, Kilo, Lima, Mike, November, Oscar, Papa, Quebec, Romeo, Sierra, Tango, Uniform, Victor, Whiskey, X-ray, Yankee, Zulu.
- def to_nato(text: str) -> str: for every alphabetic character whose uppercase form is in NATO, take its word; join with single spaces. Non-letters are dropped, not transliterated.
- def main() -> int; wrapped in raise SystemExit(main()).

## CLI contract
argparse with description "Replace letters with NATO phonetic alphabet words." and a mutually exclusive required group: positional text (nargs "?", help "text to convert") and -f/--file (type Path, help "file to read text from"). Exactly one of the two must be given, so bare invocation fails with argparse's standard error. With --file: read the file as UTF-8; an OSError prints "Error reading PATH: MESSAGE" to stderr and returns 1. Print to_nato(content) and return 0. Empty or letter-free input prints an empty line.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; NO from __future__ import annotations; stdlib argparse, pathlib, sys only; no third-party modules. The word list above (including Juliett with two t and X-ray with a hyphen) is part of the contract.
"""

import argparse
from pathlib import Path
import sys


NATO = {
    "A": "Alpha",
    "B": "Bravo",
    "C": "Charlie",
    "D": "Delta",
    "E": "Echo",
    "F": "Foxtrot",
    "G": "Golf",
    "H": "Hotel",
    "I": "India",
    "J": "Juliett",
    "K": "Kilo",
    "L": "Lima",
    "M": "Mike",
    "N": "November",
    "O": "Oscar",
    "P": "Papa",
    "Q": "Quebec",
    "R": "Romeo",
    "S": "Sierra",
    "T": "Tango",
    "U": "Uniform",
    "V": "Victor",
    "W": "Whiskey",
    "X": "X-ray",
    "Y": "Yankee",
    "Z": "Zulu",
}


def to_nato(text: str) -> str:
    words = [NATO[ch.upper()] for ch in text if ch.isalpha() and ch.upper() in NATO]
    return " ".join(words)


def main() -> int:
    parser = argparse.ArgumentParser(description="Replace letters with NATO phonetic alphabet words.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("text", nargs="?", help="text to convert")
    group.add_argument("-f", "--file", type=Path, help="file to read text from")
    args = parser.parse_args()

    if args.file is not None:
        try:
            content = args.file.read_text(encoding="utf-8")
        except OSError as e:
            print(f"Error reading {args.file}: {e}", file=sys.stderr)
            return 1
    else:
        content = args.text

    print(to_nato(content))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
