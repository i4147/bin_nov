#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement check_main_guard.py, a CLI audit that walks the current directory tree and prints the names of .py files lacking an if __name__ == "__main__" entry guard.

## Interface
- def has_main_guard(filepath: Path) -> bool.
- def main(): prints the offenders; wrapped in raise SystemExit(main()).

## Behavior and invariants
has_main_guard returns True (counts as guarded, never reported) when the file cannot be read as UTF-8 (UnicodeDecodeError or OSError: print "  ! Could not read NAME: REASON" to stderr) or fails ast.parse (SyntaxError: print "  ! Syntax error in NAME: REASON" to stderr). A guard is any ast.If whose test is a single == comparison between a Name node with id __name__ and a Constant with value "__main__", in either operand order, found anywhere in the tree via ast.walk. Return False otherwise. main iterates fastwalk.walk_files over the current directory and prints, one per line, only the .name of each regular .py file without a guard, excluding the checker script itself (comparison against Path(__file__).name). No summary line; the output is just the offending names, so the tool can be piped or counted.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; NO from __future__ import annotations (the module must not have it); stdlib ast, pathlib, sys; fastwalk.walk_files(root) is the recursive file-path generator and the only helper import. Report names only, never full paths.
"""

import ast
from pathlib import Path
import sys

from fastwalk import walk_files


def has_main_guard(filepath: Path) -> bool:
    try:
        source = filepath.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError) as e:
        print(f"  ! Could not read {filepath.name}: {e}", file=sys.stderr)
        return True

    try:
        tree = ast.parse(source, filename=str(filepath))
    except SyntaxError as e:
        print(f"  ! Syntax error in {filepath.name}: {e}", file=sys.stderr)
        return True

    for node in ast.walk(tree):
        if not isinstance(node, ast.If):
            continue
        test = node.test

        if not isinstance(test, ast.Compare):
            continue
        if len(test.ops) != 1 or not isinstance(test.ops[0], ast.Eq):
            continue
        left, right = test.left, test.comparators[0]

        def is_dunder_name(n):
            return isinstance(n, ast.Name) and n.id == "__name__"

        def is_main_string(n):
            return isinstance(n, ast.Constant) and n.value == "__main__"

        if (is_dunder_name(left) and is_main_string(right)) or (is_dunder_name(right) and is_main_string(left)):
            return True

    return False


def main():

    cwd = Path.cwd()
    for p in walk_files(cwd):
        if p.is_file() and p.suffix == ".py" and p.name != Path(__file__).name:
            if not has_main_guard(p):
                print(p.name)


if __name__ == "__main__":
    raise SystemExit(main())
