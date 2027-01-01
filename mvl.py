#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Move a line range from one text file to another, appending to the destination and removing from the source.

## Interface
def move_lines(src_file: str, start_line: int, end_line: int, dest_file: str) -> None. No argparse; sys.argv gives src_file, start_line (int), end_line (int), dest_file — all four required; with the wrong count print "Usage: python move_lines.py <src_file> <start_line> <end_line> <dest_file>" and perform no move. Line numbers are 1-based and inclusive.

## Behavior
- Read the source as UTF-8 into a line list; clamp the range: the start index is max(0, start - 1) and the end index is min(len(lines), end); only the clamped slice moves.
- Append the slice to dest_file opened in append mode (created when absent), then rewrite the source without the slice.
- Print "Successfully moved lines {start}-{end} from {src} to {dest}." using the requested, unclamped numbers.
- FileNotFoundError: "Error: The file {src} was not found."; any other error: "An error occurred: {e}". Errors are reported but the exit status stays 0 in every path (success, usage error, failure).
- An out-of-range range moves nothing, still rewrites the source (no-op rewrite) and reports success.

## Constraints
; from __future__ import annotations; stdlib sys only.
"""

from __future__ import annotations
import sys


def move_lines(src_file: str, start_line: int, end_line: int, dest_file: str) -> None:
    try:
        with open(src_file, encoding="utf-8") as f:
            lines = f.readlines()
        start_idx = max(0, start_line - 1)
        end_idx = min(len(lines), end_line)
        lines_to_move = lines[start_idx:end_idx]
        with open(dest_file, "a", encoding="utf-8") as f:
            f.writelines(lines_to_move)
        del lines[start_idx:end_idx]
        with open(src_file, "w", encoding="utf-8") as f:
            f.writelines(lines)
        print(f"Successfully moved lines {start_line}-{end_line} from {src_file} to {dest_file}.")
    except FileNotFoundError:
        print(f"Error: The file {src_file} was not found.")
    except Exception as e:
        print(f"An error occurred: {e}")


if __name__ == "__main__":
    if len(sys.argv) != 5:
        print("Usage: python move_lines.py <src_file> <start_line> <end_line> <dest_file>")
    else:
        src = sys.argv[1]
        start = int(sys.argv[2])
        end = int(sys.argv[3])
        dest = sys.argv[4]
        move_lines(src, start, end, dest)
