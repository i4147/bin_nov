#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Python-script to Jupyter-notebook converter CLI for Termux, producing nbformat v4 notebooks serialized as JSON.

## Interface
- py_to_ipynb(input_file, output_file=None) -> bool: returns False with "Error: File '<input>' not found." when the input is missing; otherwise builds the notebook and returns True. Default output is the input stem plus .ipynb. nbformat is imported locally as nbf.
- Cell splitting rules, evaluated per line and never on the first line: start a new cell when the line starts with "def " or "class "; or starts with "import " or "from " while the previously kept line is not an import; or the line is blank and the next line is non-blank top-level code (not starting with a space or tab). Cell text is the accumulated lines rstripped, then stripped; empty cells are dropped. nb["cells"] holds nbf.v4.new_code_cell objects built on nbf.v4.new_notebook().
- Serialization: json.dump of the notebook dict with indent=1 and ensure_ascii=False, written utf-8 (not nbformat.write). Prints "Successfully converted '<in>' to '<out>'" and "Created N cell(s)".
- main() -> None: argparse description "Convert a Python script to a Jupyter notebook"; positionals input ("Input Python file (.py)") and output (nargs="?", "Output notebook file (.ipynb) (optional)"); flag --no-split store_true ("Don't split code into multiple cells (one cell only)").

## Behavior & Invariants
--no-split writes the entire file as one code cell with the same default output name and serialization, printing "(single cell)" in the success message; otherwise delegate to py_to_ipynb. Source read as utf-8.

## Constraints
; from __future__ import annotations; stdlib argparse/json/pathlib; third-party nbformat (nbf.v4.new_notebook, nbf.v4.new_code_cell), imported inside functions.
"""

from __future__ import annotations
import argparse
import json
from pathlib import Path


def py_to_ipynb(input_file, output_file=None) -> bool:
    import nbformat as nbf

    if not Path(input_file).exists():
        print(f"Error: File '{input_file}' not found.")
        return False
    code = Path(input_file).read_text(encoding="utf-8")
    nb = nbf.v4.new_notebook()
    cells = []
    current_cell = []
    lines = code.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        if (
            i > 0
            and (
                line.startswith(("def ", "class "))
                or (line.startswith(("import ", "from ")) and not current_cell[-1].startswith(("import ", "from ")))
                or (
                    line.strip() == ""
                    and current_cell
                    and i + 1 < len(lines)
                    and lines[i + 1].strip()
                    and not lines[i + 1].startswith((" ", "\t"))
                )
            )
            and current_cell
        ):
            cell_code = "\n".join(current_cell).strip()
            if cell_code:
                cells.append(nbf.v4.new_code_cell(cell_code))
            current_cell = []
        current_cell.append(line.rstrip())
        i += 1
    if current_cell:
        cell_code = "\n".join(current_cell).strip()
        if cell_code:
            cells.append(nbf.v4.new_code_cell(cell_code))
    nb["cells"] = cells
    if output_file is None:
        output_file = Path(input_file).stem + ".ipynb"
    with Path(output_file).open("w", encoding="utf-8") as f:
        json.dump(nb, f, indent=1, ensure_ascii=False)
    print(f"Successfully converted '{input_file}' to '{output_file}'")
    print(f"Created {len(cells)} cell(s)")
    return True


def main() -> None:
    import nbformat as nbf

    parser = argparse.ArgumentParser(description="Convert a Python script to a Jupyter notebook")
    parser.add_argument("input", help="Input Python file (.py)")
    parser.add_argument("output", nargs="?", help="Output notebook file (.ipynb) (optional)")
    parser.add_argument("--no-split", action="store_true", help="Don't split code into multiple cells (one cell only)")
    args = parser.parse_args()
    if args.no_split:
        code = Path(args.input).read_text(encoding="utf-8")
        nb = nbf.v4.new_notebook()
        nb["cells"] = [nbf.v4.new_code_cell(code)]
        output_file = args.output or Path(args.input).stem + ".ipynb"
        with Path(output_file).open("w", encoding="utf-8") as f:
            json.dump(nb, f, indent=1, ensure_ascii=False)
        print(f"Successfully converted '{args.input}' to '{output_file}' (single cell)")
    else:
        py_to_ipynb(args.input, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
