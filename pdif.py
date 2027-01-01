#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement pdif.py, a stdlib-only CLI that compares two text files line-wise and prints summary statistics.

## Interface
- def compare_files(file1: str, file2: str) -> None.
- Entry under the main guard with no main function: exactly two arguments required, else print "Usage: python script.py <file1> <file2>" and exit 1; then call compare_files(sys.argv[1], sys.argv[2]).

## Behavior and invariants
Both files open as UTF-8 and are read into line lists; a FileNotFoundError prints "Error: MESSAGE" and returns quietly (exit 0). Every line has its newline ending stripped. The comparison is by set membership, not sequence: lines of file1 not present anywhere in file2 count as different in file 1 (and symmetrically for file 2 against file 1); common lines are counted once per occurrence in file1, so duplicates inflate the count. Output, in order: "FILE1 : N1" (total line count), "FILE2 : N2", "common: C", "Number of different lines in File 1: D1" followed by "Line numbers: [LIST]" (1-based, printed only when nonempty), then the same pair of lines for file 2. The line-number lists are printed as Python list repr.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib pathlib, sys only; no third-party modules.
"""

from __future__ import annotations
from pathlib import Path
import sys


def compare_files(file1: str, file2: str) -> None:
    try:
        with Path(file1).open("r", encoding="utf-8") as f1, Path(file2).open("r", encoding="utf-8") as f2:
            lines1 = f1.readlines()
            lines2 = f2.readlines()
    except FileNotFoundError as e:
        print(f"Error: {e}")
        return
    lines1 = [line.rstrip("\n") for line in lines1]
    lines2 = [line.rstrip("\n") for line in lines2]
    diff_lines_1 = []
    diff_lines_2 = []
    common_count = 0
    for i, line in enumerate(lines1):
        if line not in lines2:
            diff_lines_1.append(i + 1)
    for i, line in enumerate(lines2):
        if line not in lines1:
            diff_lines_2.append(i + 1)
    for line in lines1:
        if line in lines2:
            common_count += 1
    print(f"{file1} : {len(lines1)}")
    print(f"{file2} : {len(lines2)}")
    print(f"common: {common_count}")
    print(f"Number of different lines in File 1: {len(diff_lines_1)}")
    if diff_lines_1:
        print(f"Line numbers: {diff_lines_1}")
    print(f"Number of different lines in File 2: {len(diff_lines_2)}")
    if diff_lines_2:
        print(f"Line numbers: {diff_lines_2}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python script.py <file1> <file2>")
        sys.exit(1)
    compare_files(sys.argv[1], sys.argv[2])
