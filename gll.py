#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement gll.py, a stdlib-only CLI that saves a line range of a text file to a new file named after the range.

## Interface
- def main() -> int: returns the exit code; wrapped in raise SystemExit(main()).

## Behavior and invariants
Usage: ARGV0 FILENAME START [END]. Fewer than 3 arguments: print a short description plus the line "Usage: ARGV0 <filename> <start_line> [end_line]" to stderr, return 1. START and optional END parse as ints; ValueError prints "Error: start_line and end_line must be integers." to stderr, return 1. END defaults to -1, meaning through end of file. Validation: START >= 1 and, unless END is -1, END >= START; violations print "Invalid range: start must be >=1 and end >= start." to stderr, return 1. The input must exist as a file, else "Error: Cannot open input file." to stderr, return 1. Output name: START followed by the input suffix when END is -1, otherwise START underscore END followed by the suffix. Open the input as UTF-8 with errors replaced and the output as UTF-8; copy lines numbered START through END inclusive (1-based), stopping the scan once past END. OSError while writing prints "Error: Cannot create output file." to stderr, return 1. Success prints "Saved to OUTNAME" and returns 0.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib pathlib, sys only.
"""

from __future__ import annotations
from pathlib import Path
import sys


def main() -> int:
    if len(sys.argv) < 3:
        print(
            f"""get from line X to Y of a file:
Usage: {sys.argv[0]} <filename> <start_line> [end_line]""",
            file=sys.stderr,
        )
        return 1
    filename = sys.argv[1]
    try:
        start = int(sys.argv[2])
        end = int(sys.argv[3]) if len(sys.argv) >= 4 else -1
    except ValueError:
        print("Error: start_line and end_line must be integers.", file=sys.stderr)
        return 1
    if start < 1 or (end != -1 and end < start):
        print("Invalid range: start must be >=1 and end >= start.", file=sys.stderr)
        return 1
    path = Path(filename)
    if not path.is_file():
        print("Error: Cannot open input file.", file=sys.stderr)
        return 1
    ext = path.suffix
    outname = f"{start}{ext}" if end == -1 else f"{start}_{end}{ext}"
    try:
        with (
            path.open("r", encoding="utf-8", errors="replace") as infile,
            Path(outname).open("w", encoding="utf-8") as outfile,
        ):
            for lineno, line in enumerate(infile, start=1):
                if lineno < start:
                    continue
                if end != -1 and lineno > end:
                    break
                outfile.write(line)
    except OSError:
        print("Error: Cannot create output file.", file=sys.stderr)
        return 1
    print(f"Saved to {outname}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
