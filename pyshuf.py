#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a line shuffler offering several shuffle strategies, repeat passes, a randomness self-test, and memory-mapped handling of large files.

## Goal
pyshuf INPUT [-o OUTPUT] [-r N] [-t] [-m LIST] reads a text file, shuffles its lines with the requested methods (default crypto, shuffle3, weighted) and repeats, and writes the result to OUTPUT or in place. Files above the threshold are shuffled at the byte-offset level through mmap.

## Interface
- MMAP_THRESHOLD_BYTES = 5242880 (5 MiB).
- get_line_offsets(path: Path) -> list[int]: read-only mmap; the offset of every line start (0 and the position after each newline byte 0x0A).
- crypto_shuffle(lst): descending Fisher-Yates using secrets.randbelow.
- shuffle3(lst): descending Fisher-Yates using random.SystemRandom().randint.
- weighted_shuffle(lst): a descending Fisher-Yates pass with random.randint followed by an ascending pass swapping each position i with a random position in i+1..n-1.
- shuffle_lines(lines: list[str], method: str) -> None: dispatch basic to random.shuffle, otherwise to the three functions above; unknown methods are a no-op.
- process_small_file(input_path, output_path, methods, repeats) -> bool; process_large_file(input_path, output_path) -> bool; test_randomness(input_file: Path) -> None; main() -> int.
- CLI: argparse without a custom prog: positional input_file; -o/--output; -r/--repeats int default 3; -t/--test store_true; -m/--methods nargs + default [crypto, shuffle3, weighted]. Entry raises SystemExit(main()).

## Behavior & Invariants
- A missing input prints an error to stderr and returns 1; -t runs the randomness test (five crypto shuffles of the first 100 stripped lines, reporting how many positions changed each time) and returns 0 without writing anything.
- The default output is the input file (in place). Small files: lines are read UTF-8 keeping their endings; an empty input just creates an empty output; each method shuffles a fresh copy repeats times and writes its result; when writing in place with more than one method each method gets its own file with _method inserted before the suffix, otherwise (including an explicit -o) every method writes the same target, so the last method's result stands. Read/write failures print to stderr and return False (main returns 1).
- Large files: the line offsets are collected from an mmap, shuffled by crypto_shuffle, shuffle3, weighted_shuffle and random.shuffle in that order, then each line's exact bytes including its newline are copied to the output via a read mmap; on write failure the partial output is removed unless it is the input itself, and False is returned. This path ignores -m and -r by design.
- Exit status 0 on success, 1 on failure.

## Known Issues
process_small_file currently prints the entire shuffled line list after every pass; that is debug noise. The fixed implementation must keep stdout clean during shuffling.

## Constraints
Shebang line: #!/data/data/com.termux/files/usr/bin/env python. Must include from __future__ import annotations. Stdlib only: argparse, mmap, pathlib, random, secrets, sys, typing.
"""

from __future__ import annotations
import argparse
import mmap
from pathlib import Path
import random
import secrets
import sys
from typing import TYPE_CHECKING, Any


MMAP_THRESHOLD_BYTES: int = 5 * 1024 * 1024


def get_line_offsets(path: Path) -> list[int]:

    offsets: list[int] = []
    with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
        offset = 0
        while True:
            offsets.append(offset)
            newline_pos = mm.find(b"\n", offset)
            if newline_pos == -1:
                break
            offset = newline_pos + 1
    return offsets


def crypto_shuffle(lst: list[Any]) -> None:

    n = len(lst)
    for i in range(n - 1, 0, -1):
        j = secrets.randbelow(i + 1)
        lst[i], lst[j] = lst[j], lst[i]


def shuffle3(lst: list[Any]) -> None:

    sys_random = random.SystemRandom()
    n = len(lst)
    for i in range(n - 1, 0, -1):
        j = sys_random.randint(0, i)
        lst[i], lst[j] = lst[j], lst[i]


def weighted_shuffle(lst: list[Any]) -> None:

    n = len(lst)
    for i in range(n - 1, 0, -1):
        j = random.randint(0, i)
        lst[i], lst[j] = lst[j], lst[i]
    if n > 1:
        for i in range(n - 1):
            swap_pos = random.randint(i + 1, n - 1)
            lst[i], lst[swap_pos] = lst[swap_pos], lst[i]


def shuffle_lines(lines: list[str], method: str) -> None:

    if method == "basic":
        random.shuffle(lines)
    elif method == "crypto":
        crypto_shuffle(lines)
    elif method == "shuffle3":
        shuffle3(lines)
    elif method == "weighted":
        weighted_shuffle(lines)


def process_small_file(input_path: Path, output_path: Path, methods: list[str], repeats: int) -> bool:

    try:
        with input_path.open(encoding="utf-8") as f:
            lines = f.readlines()
    except Exception as e:
        print(f"Error reading input file: {e}", file=sys.stderr)
        return False
    if not lines:
        output_path.touch()
        return True
    for method in methods:
        shuffled_lines = lines.copy()
        for _ in range(repeats):
            shuffle_lines(shuffled_lines, method)
            print(shuffled_lines)
        target_path = output_path
        if output_path == input_path and len(methods) > 1:
            base, ext = (str(Path(input_path).with_suffix("")), Path(input_path).suffix)
            target_path = Path(f"{base}_{method}{ext}")
        try:
            with target_path.open("w", encoding="utf-8") as f:
                f.writelines(shuffled_lines)
        except Exception as e:
            print(f"Error writing output file: {e}", file=sys.stderr)
            return False
    return True


def process_large_file(input_path: Path, output_path: Path) -> bool:

    file_size = input_path.stat().st_size
    line_offsets = get_line_offsets(input_path)
    original_line_count = len(line_offsets)
    if original_line_count == 0:
        output_path.touch()
        return True
    crypto_shuffle(line_offsets)
    shuffle3(line_offsets)
    weighted_shuffle(line_offsets)
    random.shuffle(line_offsets)
    try:
        with (
            input_path.open("rb") as infile,
            mmap.mmap(infile.fileno(), 0, access=mmap.ACCESS_READ) as mm,
            output_path.open("wb") as outfile,
        ):
            for offset in line_offsets:
                actual_end_of_line = mm.find(b"\n", offset)
                line_data = mm[offset:file_size] if actual_end_of_line == -1 else mm[offset : actual_end_of_line + 1]
                outfile.write(line_data)
        return True
    except Exception as e:
        print(f"Error writing output file: {e}", file=sys.stderr)
        if output_path.exists() and output_path != input_path:
            output_path.unlink()
        return False


def test_randomness(input_file: Path) -> None:
    try:
        with input_file.open(encoding="utf-8") as f:
            lines_to_test = [line.strip() for line in f.readlines()[:100]]
    except Exception as e:
        print(f"Error reading file for testing: {e}")
        return
    if not lines_to_test:
        return
    original_order = lines_to_test.copy()
    for i in range(5):
        current_lines = original_order.copy()
        crypto_shuffle(current_lines)
        changes = sum(1 for a, b in zip(original_order, current_lines, strict=False) if a != b)
        print(f"Shuffle {i + 1}: {changes} out of {len(current_lines)} positions changed")


def main() -> int:

    parser = argparse.ArgumentParser()
    parser.add_argument("input_file")
    parser.add_argument("-o", "--output")
    parser.add_argument("-r", "--repeats", type=int, default=3)
    parser.add_argument("-t", "--test", action="store_true")
    parser.add_argument("-m", "--methods", nargs="+", default=["crypto", "shuffle3", "weighted"])
    args = parser.parse_args()
    input_path = Path(args.input_file)
    if not input_path.exists():
        print(f"Error: Input file '{input_path}' not found.", file=sys.stderr)
        return 1
    if args.test:
        test_randomness(input_path)
        return 0
    output_path = Path(args.output) if args.output else input_path
    file_size = input_path.stat().st_size
    if file_size > MMAP_THRESHOLD_BYTES:
        success = process_large_file(input_path, output_path)
    else:
        success = process_small_file(input_path, output_path, args.methods, args.repeats)
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
