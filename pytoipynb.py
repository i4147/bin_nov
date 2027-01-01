#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that converts a Python source file into a Jupyter notebook containing one code cell.

## Goal
Wrap the entire text of a .py file into a single v4 code cell and write a .ipynb notebook, either with a given output name or one derived from the input stem.

## Interface
- def simple_convert(py_file: str, ipynb_file: str | None = None) -> None: performs the conversion and prints a confirmation.
- nbformat is imported inside the function (import nbformat as nbf).
- CLI: argv[1] is the input file; argv[2] optionally the output path; with fewer than 2 arguments print "Usage: python simple_convert.py input.py [output.ipynb]" and exit 1.

## Behavior & Invariants
- Default output name: Path(py_file).stem plus ".ipynb".
- Read the source as UTF-8; build the notebook with nbf.v4.new_notebook() and a single nbf.v4.new_code_cell(code).
- Serialize with json.dump(nb, f, indent=1) as UTF-8 text, overwriting an existing output file.
- On success print "Converted <py_file> to <ipynb_file>".
- A missing input file propagates its OSError uncaught.

## Constraints
Stdlib: json, pathlib, sys. Third-party nbformat: v4.new_notebook and v4.new_code_cell.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
import json
from pathlib import Path
import sys


def simple_convert(py_file: str, ipynb_file: str | None = None) -> None:
    import nbformat as nbf

    if not ipynb_file:
        ipynb_file = Path(py_file).stem + ".ipynb"
    code = Path(py_file).read_text(encoding="utf-8")
    nb = nbf.v4.new_notebook()
    nb["cells"] = [nbf.v4.new_code_cell(code)]
    with Path(ipynb_file).open("w", encoding="utf-8") as f:
        json.dump(nb, f, indent=1)
    print(f"Converted {py_file} to {ipynb_file}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python simple_convert.py input.py [output.ipynb]")
        sys.exit(1)
    py_file = sys.argv[1]
    ipynb_file = sys.argv[2] if len(sys.argv) > 2 else None
    simple_convert(py_file, ipynb_file)
