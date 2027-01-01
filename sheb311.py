#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement sheb311.py, a script that rewrites the shebang of stdlib-only Python scripts in the current directory to python3.11.

## Goal
For every top-level .py file in the cwd, if the file imports nothing beyond the standard library and its shebang is an env-python style line that is not already python3.11, replace the shebang with "#!/usr/bin/env python3.11".

## Interface
- STDLIB = sys.stdlib_module_names plus the names __future__ and __main__ (module constant set).
- is_stdlib_import(name): true when the top-level segment of a dotted module name is in STDLIB.
- get_imports(path) -> set[str]: imported module names from ast (ast.Import alias names, and ast.ImportFrom module names only when level is 0 and a module exists).
- has_third_party(path) -> bool: true when any import is not stdlib; parse failures count as third-party.
- rewrite_shebang(path) -> bool: performs the rewrite, true when changed.
- main(): driver.
Script entry: run main() and exit with its return.

## Behavior and Invariants
- Process sorted os.listdir(".") entries ending in .py that are regular files; non-recursive.
- Parse errors (SyntaxError, ValueError): print SKIP (parse error): <path>: <reason> to stderr and treat as third-party (skip).
- Third-party files print SKIP (3rd-party): <name>. Files whose shebang is unchanged print SKIP (no change): <name>. Rewritten files print UPDATED: <name> and are collected.
- rewrite_shebang rules: reads UTF-8 lines; false when the file is empty, the first line is not a shebang, the shebang lacks python, or it already contains python3.11; otherwise set line one to the python3.11 env form and rewrite the file.
- End with a blank line and Done. <N> file(s) updated.

## Constraints
Shebang: Termux env python. No __future__ import. Stdlib only: ast, os, sys, sysconfig. Keep the five-function split and constant name; no argparse, cwd only.
"""

import ast
import os
import sys
import sysconfig


# Imports that are only "stdlib-only" if they don't resolve to site-packages
STDLIB = sys.stdlib_module_names | {"__future__", "__main__"}


def is_stdlib_import(name):
    top = name.split(".")[0]
    return top in STDLIB


def get_imports(path):
    with open(path, "rb") as f:
        tree = ast.parse(f.read(), filename=path)
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for n in node.names:
                imports.add(n.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                imports.add(node.module)
    return imports


def has_third_party(path):
    try:
        imports = get_imports(path)
    except (SyntaxError, ValueError) as e:
        print(f"SKIP (parse error): {path}: {e}", file=sys.stderr)
        return True
    for imp in imports:
        if not is_stdlib_import(imp):
            return True
    return False


def rewrite_shebang(path):
    with open(path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    if not lines or not lines[0].startswith("#!"):
        return False
    first = lines[0]
    # Only touch env python style shebangs
    if "python" not in first:
        return False
    if "python3.11" in first:
        return False
    lines[0] = "#!/usr/bin/env python3.11\n"
    with open(path, "w", encoding="utf-8") as f:
        f.writelines(lines)
    return True


def main():
    cwd = "."
    changed = []
    for name in sorted(os.listdir(cwd)):
        if not name.endswith(".py"):
            continue
        path = os.path.join(cwd, name)
        if not os.path.isfile(path):
            continue
        if has_third_party(path):
            print(f"SKIP (3rd-party): {name}")
            continue
        if rewrite_shebang(path):
            changed.append(name)
            print(f"UPDATED: {name}")
        else:
            print(f"SKIP (no change): {name}")
    print(f"\nDone. {len(changed)} file(s) updated.")


if __name__ == "__main__":
    raise SystemExit(main())
