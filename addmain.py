#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a checker and autofixer that verifies Python files have a main guard and, with -a, wraps top-level code into a generated main() plus guard while preserving the rest of the source text.

## Goal
Scan .py files (CLI paths, or the current tree recursively). Without -a, report files lacking a main guard. With -a, rewrite them: keep definitions, imports, the module docstring and existing main-guard if-statements in place, move all remaining top-level statements into a newly generated def main(): and append a guard block that calls raise SystemExit(main()) when __name__ equals "__main__".

## Interface
CLI: positional paths (nargs "*"; default is the current directory scanned recursively); -a/--autofix (store_true). main(argv: list[str]) -> int is invoked with sys.argv[1:].
rglob plus _RGLIB_SKIP_DIRS: standard scandir-based recursive fnmatch walk (symlinks skipped, standard prune set, OSError silent, patterns containing a slash delegate to Path.rglob).
Functions:
- has_main_guard(tree: ast.AST) -> bool — True when a top-level If compares the name __name__ to the single constant "__main__" with a single Eq operation.
- is_docstring_expr(node: ast.AST) -> bool — an Expr wrapping a string Constant.
- should_wrap_node(node: ast.stmt) -> bool — False for FunctionDef, AsyncFunctionDef, ClassDef, imports, docstrings and main-guard Ifs; True otherwise.
- indent_block(block: str, spaces: int = 4) -> str — prefixes non-blank lines with the given spaces.
- rewrite_file(path: Path) -> tuple[bool, str]
- iter_py_files(inputs: list[str]) -> list[Path] — directories contribute their sorted rglob *.py hits (files only); file arguments count only with a .py suffix; the overall result is a sorted set.

## Behavior & Invariants
- rewrite_file: read UTF-8; parse failure gives (False, "SKIP parse error: {e}"); a guard already present gives (False, "SKIP already has main guard"); nothing to wrap gives (False, "SKIP nothing to wrap"); any node lacking lineno or end_lineno gives (False, "SKIP missing lineno/end_lineno (AST limitation)"). Otherwise rebuild the source from the original lines: emit every kept node's exact line span, preserving the text between kept spans, dropping wrapped spans; then append two blank lines, "def main():", the wrapped body re-indented four spaces (a lone pass line when the body is blank), two blank lines, and the guard block whose body is the single statement raise SystemExit(main()). Write UTF-8 and return (True, "OK autofixed").
- main: per file — unreadable or unparseable files print "{f}: SKIP parse error" to stderr and are skipped; files already having a guard are silently skipped; the rest mark any_missing. Without -a print "{f}: MISSING main guard". With -a print "{f}: {msg}" from rewrite_file and track whether anything changed.
- Exit codes: without -a, 1 when any file lacked a guard, else 0. With -a, 0 when at least one file was rewritten or nothing was missing; 2 when files needed fixing but none were changed.

## Constraints
Shebang; from __future__ import annotations; stdlib only: argparse, ast, fnmatch, os, pathlib, sys. No third-party imports.
"""

from __future__ import annotations
import argparse
import ast
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


def has_main_guard(tree: ast.AST) -> bool:
    for node in tree.body if isinstance(tree, ast.Module) else []:
        if isinstance(node, ast.If):
            test = node.test
            if not isinstance(test, ast.Compare):
                continue
            if not (len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)):
                continue
            left = test.left
            if not (isinstance(left, ast.Name) and left.id == "__name__"):
                continue
            if len(test.comparators) != 1:
                continue
            comp = test.comparators[0]
            if isinstance(comp, ast.Constant) and comp.value == "__main__":
                return True
    return False


def is_docstring_expr(node: ast.AST) -> bool:
    if not isinstance(node, ast.Expr):
        return False
    return bool(isinstance(node.value, ast.Constant) and isinstance(node.value.value, str))


def should_wrap_node(node: ast.stmt) -> bool:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return False
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return False
    if is_docstring_expr(node):
        return False
    if isinstance(node, ast.If):
        test = node.test
        if isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq):
            left = test.left
            if isinstance(left, ast.Name) and left.id == "__name__" and len(test.comparators) == 1:
                comp = test.comparators[0]
                if isinstance(comp, ast.Constant) and comp.value == "__main__":
                    return False
    return True


def indent_block(block: str, spaces: int = 4) -> str:
    prefix = " " * spaces
    lines = block.splitlines(True)
    out = []
    for ln in lines:
        if ln.strip() == "":
            out.append(ln)
        else:
            out.append(prefix + ln)
    return "".join(out)


def rewrite_file(path: Path) -> tuple[bool, str]:
    src = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(src, filename=str(path))
    except SyntaxError as e:
        return False, f"SKIP parse error: {e}"
    if has_main_guard(tree):
        return False, "SKIP already has main guard"
    nodes = list(tree.body)
    wrap_nodes = [n for n in nodes if should_wrap_node(n)]
    if not wrap_nodes:
        return False, "SKIP nothing to wrap"
    lines = src.splitlines(True)

    def segment(start: int, end: int) -> str:
        return "".join(lines[start - 1 : end])

    main_parts: list[str] = []
    keep_segments: list[tuple[int, int]] = []
    for n in nodes:
        start = getattr(n, "lineno", None)
        end = getattr(n, "end_lineno", None)
        if not isinstance(start, int) or not isinstance(end, int):
            return False, "SKIP missing lineno/end_lineno (AST limitation)"
        if should_wrap_node(n):
            main_parts.append(segment(start, end).rstrip() + "\n")
        else:
            keep_segments.append((start, end))
    keep_segments.sort()
    new_parts: list[str] = []
    cursor = 1
    for start, end in keep_segments:
        if start > cursor:
            new_parts.append("".join(lines[cursor - 1 : start - 1]))
        new_parts.append("".join(lines[start - 1 : end]))
        cursor = end + 1
    if cursor <= len(lines):
        new_parts.append("".join(lines[cursor - 1 :]))
    main_body = "".join(main_parts).rstrip("\n")
    main_fn = ""
    main_fn += "\n\n"
    main_fn += "def main():\n"
    if main_body.strip() == "":
        main_fn += "    pass\n"
    else:
        main_fn += indent_block(main_body + "\n", 4).rstrip("\n") + "\n"
    main_fn += "\n\n"
    main_fn += 'if __name__ == "__main__":\n'
    main_fn += "    raise SystemExit(main())\n"
    new_src = "".join(new_parts).rstrip() + main_fn
    path.write_text(new_src, encoding="utf-8")
    return True, "OK autofixed"


def iter_py_files(inputs: list[str]) -> list[Path]:
    if not inputs:
        roots = [Path(".")]
    else:
        roots = [Path(p) for p in inputs]
    out: list[Path] = []
    for r in roots:
        if r.is_dir():
            out.extend(sorted(x for x in rglob(r, "*.py") if x.is_file()))
        else:
            if r.suffix == ".py" and r.is_file():
                out.append(r)
    return sorted(set(out))


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("paths", nargs="*", help="Files or directories to scan (default: current dir recursively)")
    p.add_argument("-a", "--autofix", action="store_true", help="Wrap top-level code in main() and add main guard")
    args = p.parse_args(argv)
    files = iter_py_files(args.paths)
    any_changed = False
    any_missing = False
    for f in files:
        src = f.read_text(encoding="utf-8")
        try:
            tree = ast.parse(src, filename=str(f))
        except SyntaxError:
            print(f"{f}: SKIP parse error", file=sys.stderr)
            continue
        if has_main_guard(tree):
            continue
        any_missing = True
        if args.autofix:
            changed, msg = rewrite_file(f)
            if changed:
                any_changed = True
            print(f"{f}: {msg}")
        else:
            print(f"{f}: MISSING main guard")
    if args.autofix:
        return 0 if any_changed else (0 if not any_missing else 2)
    return 0 if not any_missing else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
