#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Convert a Jupyter notebook to a Markdown file beside it.

## Goal
CLI: python ipynb2md.py NOTEBOOK.ipynb. Parses the notebook with nbformat and writes NOTEBOOK.md (suffix replaced) in the same directory: markdown cells inlined as-is, code cells wrapped in python fenced blocks. No functions; script only.

## Interface
argv[1] is required (missing argument raises IndexError). No flags. Output file: fn.with_suffix(".md"). On success print "Exported → {fo}" (the arrow is U+2192).

## Behavior
- Open the notebook file UTF-8 and parse with nbformat.read(f, as_version=4).
- For each cell of nb.cells, in order: first write a bare newline, then:
  - markdown cell: cell.source followed by a newline and one more newline (a blank line);
  - code cell: the fence line "```python", then cell.source and a newline, then the closing fence "```" followed by a blank line;
  - any other cell type: only the leading newline.
- Consequently the output always begins with an empty line and ends with a blank line after the last cell.
- Write UTF-8; an existing .md target is overwritten silently.
- A missing notebook or invalid notebook content raises an unhandled traceback.

## Constraints
- stdlib: pathlib, sys. Third-party: nbformat, used as nbformat.read(file object, as_version=4) returning a notebook with .cells, each cell having .cell_type and .source.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import sys

import nbformat


if __name__ == "__main__":
    fn = Path(sys.argv[1])
    with Path(fn).open(encoding="utf-8") as f:
        nb = nbformat.read(f, as_version=4)
    fo = fn.with_suffix(".md")
    with Path(fo).open("w", encoding="utf-8") as out:
        for _i, cell in enumerate(nb.cells, 1):
            out.write("\n")
            if cell.cell_type == "markdown":
                out.write(cell.source + "\n\n")
            elif cell.cell_type == "code":
                out.write("```python\n")
                out.write(cell.source + "\n")
                out.write("```\n\n")
    print(f"Exported → {fo}")
