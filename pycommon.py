#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement pycommon.py, a Termux script that prints and returns the lines two text files have in common.

## Goal
Read two files and report every line of the second file that also appears in the first, in the order those lines appear in the second file, each printed once.

## Interface
- get_common_lines(file1_path: str, file2_path: str) -> list: if either path does not exist, print "Error: One or both files do not exist." and sys.exit(1). Load file1's lines into a set, each stripped of its trailing newline only (other whitespace is significant). Iterate file2's lines: strip the trailing newline; when the line is in file1's set and has not been emitted yet, append it to the result, mark it seen, and print it immediately. Return the collected list.
- "__main__": with fewer than three argv items print "Usage: python script.py <file1> <file2>" and exit 1; otherwise run on the two arguments.
- ; from __future__ import annotations; stdlib pathlib and sys only.

## Behavior
Duplicates within file1 collapse through the set; duplicates within file2 print once, at their first occurrence. Matching is exact after newline stripping: case and internal spacing matter. Both files are read UTF-8.
"""

from __future__ import annotations
from pathlib import Path
import sys


def get_common_lines(file1_path: str, file2_path: str):
    path1 = Path(file1_path)
    path2 = Path(file2_path)
    if not path1.exists() or not path2.exists():
        print("Error: One or both files do not exist.")
        sys.exit(1)
    with path1.open("r", encoding="utf-8") as f1:
        lines1 = {line.strip("\n") for line in f1}
    common = []
    seen = set()
    with path2.open("r", encoding="utf-8") as f2:
        for line in f2:
            clean_line = line.strip("\n")
            if clean_line in lines1 and clean_line not in seen:
                common.append(clean_line)
                seen.add(clean_line)
                print(clean_line)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python script.py <file1> <file2>")
        sys.exit(1)
    get_common_lines(sys.argv[1], sys.argv[2])
