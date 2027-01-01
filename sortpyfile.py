#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Rewrite a Python source file with its code sorted by CodeSorter.

## Goal
Read the Python file named on the command line, sort its contents with the codeutils CodeSorter helper, and rewrite the file only when the sorted form differs; always finish by printing "done".

## Interface
No functions; all logic runs under a main guard. Input: sys.argv[1] names the Python source file; the file is both input and output.

## Behavior & Invariants
- Read the file as UTF-8; compute sorted_code = CodeSorter().sort_code(<the read source text>). CodeSorter takes no constructor arguments; sort_code takes the source string and returns the reordered source as a string.
- Write the result back over the same file (UTF-8) only when it differs from the original; an unchanged file is left untouched on disk.
- Print "done" whether or not the file changed.
- A missing argument raises IndexError; a missing file raises FileNotFoundError.

## Known Issues
The source as written is defective: it uses sys.argv without importing sys, passes an undefined variable instead of the read source to sort_code, and calls a misspelled write method. The corrected module must import sys, pass the read source text to sort_code, and write with Path.write_text as specified above.

## Constraints
- .
- Do NOT include from __future__ import annotations (not used).
- Stdlib: pathlib, sys. External: codeutils — provides the CodeSorter class used exactly as above.

## Spec Gaps
- The precise reordering CodeSorter.sort_code performs (which constructs are sorted and how) is not observable from this call site.
"""

import sys
from pathlib import Path

from codeutils import CodeSorter


if __name__ == "__main__":
    inpath = Path(sys.argv[1])
    code = inpath.read_text(encoding="utf-8")
    sorted_code = CodeSorter().sort_code(code)
    if code != sorted_code:
        inpath.write_text(sorted_code, encoding="utf-8")
    print("done")
