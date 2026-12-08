#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations

from pathlib import Path
import sys

import libcst as cst


def _is_main_guard(node: cst.BaseStatement) -> bool:
    if not isinstance(node, cst.If):
        return False
    test = node.test
    if not isinstance(test, cst.Comparison) or len(test.comparisons) != 1:
        return False
    if not (isinstance(test.left, cst.Name) and test.left.value == "__name__"):
        return False
    comp = test.comparisons[0]
    if not isinstance(comp.operator, cst.Equal):
        return False
    comparator = comp.comparator
    return isinstance(comparator, cst.SimpleString) and comparator.evaluated_value == "__main__"


def _is_docstring(node: cst.BaseStatement) -> bool:
    if not isinstance(node, cst.SimpleStatementLine):
        return False
    if len(node.body) != 1:
        return False
    small = node.body[0]
    return isinstance(small, cst.Expr) and isinstance(small.value, cst.SimpleString)


def _const_name(node: cst.BaseStatement) -> str:
    if not isinstance(node, cst.SimpleStatementLine) or not node.body:
        return ""
    first = node.body[0]
    if not isinstance(first, cst.Assign) or not first.targets:
        return ""
    target = first.targets[0].target
    return target.value if isinstance(target, cst.Name) else ""


def _section_for(node: cst.BaseStatement) -> str:
    if isinstance(node, cst.ClassDef):
        return "class"
    if isinstance(node, cst.FunctionDef):
        return "function"
    if isinstance(node, cst.SimpleStatementLine) and node.body:
        first = node.body[0]
        if isinstance(first, (cst.Import, cst.ImportFrom)):
            return "import"
        if isinstance(first, cst.Assign):
            targets = first.targets
            if targets and all(isinstance(t.target, cst.Name) and t.target.value.isupper() for t in targets):
                return "constant"
    return "misc"


def sort_python_script(path: Path) -> None:
    try:
        source_code = path.read_text(encoding="utf-8")
    except Exception as e:
        print(f"Error reading {path}: {e}")
        return

    try:
        module = cst.parse_module(source_code)
    except cst.ParserSyntaxError as e:
        print(f"Error parsing Python code in {path}: {e}")
        return

    body = list(module.body)

    # The shebang lives in `module.header`; libcst preserves it automatically
    # when we rebuild the module.  The docstring is the first body statement.
    docstring = None
    if body and _is_docstring(body[0]):
        docstring = body.pop(0)

    main_block = None
    other_nodes: list[cst.BaseStatement] = []
    for node in body:
        if _is_main_guard(node):
            main_block = node
        else:
            other_nodes.append(node)

    sections: dict[str, list[cst.BaseStatement]] = {
        "import": [],
        "misc": [],
        "constant": [],
        "class": [],
        "function": [],
    }
    for node in other_nodes:
        sections[_section_for(node)].append(node)

    sections["constant"].sort(key=_const_name)
    sections["class"].sort(key=lambda n: n.name.value)
    sections["function"].sort(key=lambda n: n.name.value)

    new_body: list[cst.BaseStatement] = []
    if docstring is not None:
        new_body.append(docstring)
    for key in ("import", "misc", "constant", "class", "function"):
        new_body.extend(sections[key])
    if main_block is not None:
        new_body.append(main_block)

    new_module = module.with_changes(body=new_body)

    try:
        path.write_text(new_module.code, encoding="utf-8")
        print(f"Successfully sorted and saved: {path}")
    except Exception as e:
        print(f"Error writing to {path}: {e}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python sort_script.py <path_to_python_script>")
        sys.exit(1)
    sort_python_script(Path(sys.argv[1]))
