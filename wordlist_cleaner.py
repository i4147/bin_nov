#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a two-mode wordlist cleaner CLI that removes similar words or repeated-character words in place.

## Goal
Clean wordlist text files. "similar" mode isolates words that differ from another word in exactly one character position, moving them to a side file. "repeats" mode streams the file and removes words that are a single character repeated, or that match a caller-supplied pattern.

## Interface
- read_lines_dynamically(file_path: Path, mmap_threshold_mb: float) -> list[str]: when the file size exceeds the threshold in bytes (MB times 1024 times 1024) print "[Info] Large file detected ({mb} MB). Using mmap..." (two decimals) and read via mmap ACCESS_READ decoded as utf-8 with errors="ignore"; otherwise print "[Info] Small file detected. Using standard read..." and read as utf-8 text. Both return stripped non-empty lines in order.
- process_similar(file_path: Path, mmap_threshold_mb: float, similar_out_file: Path) -> None: a missing file prints "Error: File '{path}' does not exist." to stderr and exits 1. Build wildcard groups: for every word and every index, key = the word with the character at that index replaced by "*"; any group with more than one member marks all its words as similar (single-character words all share the "*" key). None found prints "No similar items found." and leaves the input untouched. Otherwise append the sorted similar words to the out file (utf-8, one per line), then rewrite the input with the remaining words one per line; print "[Success] Moved {n} lines to {out}" and "[Success] Updated {file} in-place ({m} lines remaining)."
- process_repeats(file_path: Path, pattern: str) -> None: a missing file prints the same error and exits 1. Compile the pattern with re.IGNORECASE; the default pattern means one captured character followed by one or more repeats of that same character, anchored at both ends (full match). Write to a tempfile.mkstemp file (prefix "wordlist_", suffix ".tmp"): copy every line whose content (right-stripped of line terminators only) does not fully match the pattern; count removed and total. Atomically replace the input with the temp file; print "[Success] Filtered {removed} out of {total} lines." and "[Success] Updated {file} in-place." On any exception delete the temp file (suppressing OSError) and re-raise.
- main() -> int: argparse with ArgumentDefaultsHelpFormatter, description "Clean and filter wordlist files."; subparsers required with dest "command": "similar" (help "Remove and isolate words that differ by a single character.") taking input (type=Path, help "Input wordlist file"), --mmap-threshold (float, default 5.0, help "File size threshold (in MB) to trigger memory-mapped reading."), --out-similar (type=Path, default Path("similar.txt"), help "File to append removed similar words to."); "repeats" (help "Rapidly stream and remove words containing repeated single characters.") taking input (type=Path, help "Input wordlist file") and --pattern (str, default as above, help "Regex pattern to identify words to remove."). Returns 0 after dispatch.

## Behavior & Invariants
- similar writes the side file before rewriting the input; the side file accumulates across runs (append mode).
- repeats preserves each kept line byte-for-byte, including its original line ending.

## Constraints
 (no future import). Stdlib only: argparse, collections, contextlib, mmap, os, pathlib, re, sys, tempfile, typing.
"""

import argparse
from collections import defaultdict
import contextlib
import mmap
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import List, Set


def read_lines_dynamically(file_path: Path, mmap_threshold_mb: float) -> list[str]:
    size_bytes = file_path.stat().st_size
    threshold_bytes = mmap_threshold_mb * 1024 * 1024

    if size_bytes > threshold_bytes:
        print(f"[Info] Large file detected ({size_bytes / (1024 * 1024):.2f} MB). Using mmap...")
        with file_path.open("r+b") as f:
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                content = mm.read().decode("utf-8", errors="ignore")
                return [line.strip() for line in content.splitlines() if line.strip()]
    else:
        print("[Info] Small file detected. Using standard read...")
        with file_path.open("r", encoding="utf-8") as f:
            return [line.strip() for line in f if line.strip()]


def process_similar(file_path: Path, mmap_threshold_mb: float, similar_out_file: Path) -> None:
    if not file_path.exists():
        print(f"Error: File '{file_path}' does not exist.", file=sys.stderr)
        sys.exit(1)

    words = read_lines_dynamically(file_path, mmap_threshold_mb)
    pattern_groups = defaultdict(list)

    for word in words:
        for idx in range(len(word)):
            pattern = word[:idx] + "*" + word[idx + 1 :]
            pattern_groups[pattern].append(word)

    similar_words: set[str] = set()
    for group in pattern_groups.values():
        if len(group) > 1:
            for word in group:
                similar_words.add(word)

    if not similar_words:
        print("No similar items found.")
        return

    clean_words = [word for word in words if word not in similar_words]

    with similar_out_file.open("a", encoding="utf-8") as sf:
        for word in sorted(similar_words):
            sf.write(word + "\n")

    with file_path.open("w", encoding="utf-8") as f:
        for word in clean_words:
            f.write(word + "\n")

    print(f"[Success] Moved {len(similar_words)} lines to {similar_out_file}")
    print(f"[Success] Updated {file_path} in-place ({len(clean_words)} lines remaining).")


def process_repeats(file_path: Path, pattern: str) -> None:
    if not file_path.exists():
        print(f"Error: File '{file_path}' does not exist.", file=sys.stderr)
        sys.exit(1)

    regex = re.compile(pattern, re.IGNORECASE)

    fd, temp_path = tempfile.mkstemp(prefix="wordlist_", suffix=".tmp")
    temp_file = Path(temp_path)

    removed_count = 0
    total_count = 0

    try:
        with (
            os.fdopen(fd, "w", encoding="utf-8", errors="ignore") as out_f,
            file_path.open("r", encoding="utf-8", errors="ignore") as in_f,
        ):
            for line in in_f:
                total_count += 1
                clean_line = line.rstrip("\n")

                if not regex.fullmatch(clean_line):
                    out_f.write(line)
                else:
                    removed_count += 1

        temp_file.replace(file_path)
        print(f"[Success] Filtered {removed_count} out of {total_count} lines.")
        print(f"[Success] Updated {file_path} in-place.")

    except Exception:
        if temp_file.exists():
            with contextlib.suppress(OSError):
                temp_file.unlink()
        raise


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Clean and filter wordlist files.", formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    parser_similar = subparsers.add_parser(
        "similar",
        help="Remove and isolate words that differ by a single character.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser_similar.add_argument("input", type=Path, help="Input wordlist file")
    parser_similar.add_argument(
        "--mmap-threshold",
        type=float,
        default=5.0,
        help="File size threshold (in MB) to trigger memory-mapped reading.",
    )
    parser_similar.add_argument(
        "--out-similar", type=Path, default=Path("similar.txt"), help="File to append removed similar words to."
    )

    parser_repeats = subparsers.add_parser(
        "repeats",
        help="Rapidly stream and remove words containing repeated single characters.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser_repeats.add_argument("input", type=Path, help="Input wordlist file")
    parser_repeats.add_argument(
        "--pattern", type=str, default=r"^(.)\1+$", help="Regex pattern to identify words to remove."
    )

    args = parser.parse_args()

    if args.command == "similar":
        process_similar(args.input, args.mmap_threshold, args.out_similar)
    elif args.command == "repeats":
        process_repeats(args.input, args.pattern)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
