#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement pysplit.py, a tool that splits a text file into n parts of roughly equal line counts, written next to the original.

## Interface
- def split_file_into_parts(path: Path, n: int) -> None.
- def main() -> None; wrapped in raise SystemExit(main()).

## Behavior and invariants
split_file_into_parts: n <= 0 raises ValueError("n must be a positive integer"). Binary files (dh.is_binary) abort the program: print "Error: binary file 'PATH' detected. Aborting." to stderr and exit 1. Read the file as UTF-8 and split into lines keeping their line endings. base equals the line count integer-divided by n; part i (1-based) covers the next base lines, and the last part always runs to the end of the file, so uneven remainders land in it. Each part is written as STEM, underscore, zero-padded index (padding width equals the digit count of n), then the original suffix, into the same directory, as UTF-8 text, printing "Created: PARTPATH" per part.
CLI: exactly two arguments, the path then n. Wrong count: print "Usage: python script.py <n> <path>" (to stdout) and exit 1. Non-integer n: "Error: n must be an integer." to stderr, exit 1. Missing file: "Error: file not found: PATH" to stderr, exit 1. Note the usage text lists the arguments in reverse order; the actual argv order is path first, then n.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib pathlib, sys; dh.is_binary is the only dh helper.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import is_binary


def split_file_into_parts(path: Path, n: int) -> None:
    if n <= 0:
        raise ValueError("n must be a positive integer")
    if is_binary(path):
        print(f"Error: binary file '{path}' detected. Aborting.", file=sys.stderr)
        sys.exit(1)
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    num_lines = len(lines)
    padding_width = len(str(n))
    base = num_lines // n
    stem = path.stem
    suffix = path.suffix
    parent = path.parent
    start = 0
    for i in range(1, n + 1):
        if i == n:
            end = num_lines
        else:
            end = start + base
        index_str = str(i).zfill(padding_width)
        part_name = f"{stem}_{index_str}{suffix}"
        part_path = parent / part_name
        part_path.write_text("".join(lines[start:end]), encoding="utf-8")
        print(f"Created: {part_path}")
        start = end


def main() -> None:
    if len(sys.argv) != 3:
        print("Usage: python script.py <n> <path>")
        sys.exit(1)
    try:
        path = Path(sys.argv[1])
        n = int(sys.argv[2])
    except ValueError:
        print("Error: n must be an integer.", file=sys.stderr)
        sys.exit(1)
    if not path.is_file():
        print(f"Error: file not found: {path}", file=sys.stderr)
        sys.exit(1)
    split_file_into_parts(path, n)


if __name__ == "__main__":
    raise SystemExit(main())
