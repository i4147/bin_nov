#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement sort_pyfile.py, a Termux CLI that reorders the top-level statements of a Python script into canonical sections.

## Goal
Parse a Python file with ast and rewrite it (to a sibling "_sorted" file) with the shebang and module docstring first, then imports, miscellaneous statements, constants, classes, functions, and finally the if __name__ == "__main__" block. Source formatting of each statement is preserved verbatim.

## Interface
- sort_python_script(path: Path) -> None
No other public functions. The main guard requires exactly one argument, else prints "Usage: python sort_script.py <path_to_python_script>" and exits 1.

## Behavior & Invariants
- Read as UTF-8; read failures print "Error reading <path>: <reason>" and return.
- A first line starting with the shebang marker "#!" is split off and re-emitted first.
- The remainder is parsed with ast; SyntaxError prints "Error parsing Python code in <path>: <reason>" and returns.
- When the first statement is a bare string constant it is the module docstring: capture its source segment and remove it from the tree.
- The if __name__ == "__main__" block (a Compare of the name __name__ against the constant "__main__") is separated from the other statements.
- The rest are partitioned: imports (Import and ImportFrom), constants (Assign whose targets are all plain uppercase Names), classes, functions, and everything else in original order (misc).
- Constants sort by target name; classes and functions sort by definition name; other groups keep source order.
- Output order: shebang, docstring, imports, misc, constants, classes, functions, main block; segments joined with single newlines. Statements whose source segment cannot be recovered print a warning and are skipped.
- The result is written to "<stem>_sorted<suffix>" beside the input, printing "Successfully sorted and saved: <path>"; write failures print "Error writing to <path>: <reason>".

## Constraints
Termux shebang; from __future__ import annotations; stdlib only (ast, pathlib, sys).
"""

from __future__ import annotations
import ast
from pathlib import Path
import sys


def sort_python_script(path: Path) -> None:
    try:
        source_code = path.read_text(encoding="utf-8")
    except Exception as e:
        print(f"Error reading {path}: {e}")
        return
    lines = source_code.split("\n")
    shebang = ""
    module_docstring = ""
    code_start = 0
    if lines and lines[0].startswith("#!"):
        shebang = lines[0]
        code_start = 1
    remaining_code = "\n".join(lines[code_start:])
    try:
        tree = ast.parse(remaining_code)
    except SyntaxError as e:
        print(f"Error parsing Python code in {path}: {e}")
        return
    if (
        tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(tree.body[0].value, ast.Constant)
    ) and isinstance(tree.body[0].value.value, str):
        docstring_node = tree.body[0]
        module_docstring = ast.get_source_segment(remaining_code, docstring_node) or ""
        tree.body.pop(0)
    main_block = None
    other_nodes = []
    for node in tree.body:
        if (
            isinstance(node, ast.If)
            and isinstance(node.test, ast.Compare)
            and (
                isinstance(node.test.left, ast.Name)
                and node.test.left.id == "__name__"
                and len(node.test.ops) == 1
                and isinstance(node.test.ops[0], ast.Eq)
                and len(node.test.comparators) == 1
                and isinstance(node.test.comparators[0], ast.Constant)
                and node.test.comparators[0].value == "__main__"
            )
        ):
            main_block = node
            continue
        other_nodes.append(node)
    imports = []
    constants = []
    classes = []
    functions = []
    misc = []
    for node in other_nodes:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            imports.append(node)
        elif isinstance(node, ast.Assign):
            is_constant = all(isinstance(target, ast.Name) and target.id.isupper() for target in node.targets)
            if is_constant:
                constants.append(node)
            else:
                misc.append(node)
        elif isinstance(node, ast.ClassDef):
            classes.append(node)
        elif isinstance(node, ast.FunctionDef):
            functions.append(node)
        else:
            misc.append(node)
    constants.sort(key=lambda n: n.targets[0].id if n.targets else "")
    classes.sort(key=lambda n: n.name)
    functions.sort(key=lambda n: n.name)
    sorted_lines = []
    if shebang:
        sorted_lines.append(shebang)
    if module_docstring:
        sorted_lines.append(module_docstring)
    for section in [imports, misc, constants, classes, functions]:
        for node in section:
            segment = ast.get_source_segment(remaining_code, node)
            if segment:
                sorted_lines.append(segment)
            else:
                print(f"Warning: Could not preserve source for {node}")
    if main_block:
        segment = ast.get_source_segment(remaining_code, main_block)
        if segment:
            sorted_lines.append(segment)
    sorted_code = "\n".join(sorted_lines)
    try:
        tmp_path = path.with_name(path.stem + "_sorted" + path.suffix)
        with tmp_path.open("w", encoding="utf-8") as f:
            f.write(sorted_code)
        print(f"Successfully sorted and saved: {tmp_path}")
    except Exception as e:
        print(f"Error writing to {path}: {e}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python sort_script.py <path_to_python_script>")
        sys.exit(1)
    script_path = Path(sys.argv[1])
    sort_python_script(script_path)
