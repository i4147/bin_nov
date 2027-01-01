#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement ftak.py, a Termux CLI that lists functions and classes whose body is nothing but a docstring.

## Goal
Parse every .py file under the current directory with ast and print one line per definition whose body is a single string literal, i.e. an unimplemented placeholder, in "file:line: kind name" form.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks; skips the fixed set of VCS/cache/venv/node_modules/build dirs; slashed patterns delegate to Path.rglob.
- walk_py_files(root: Path) -> Iterator[Path]: walked "*.py" entries filtered to real files.
- is_docstring_only(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> bool: True exactly when the body holds one statement that is an expression wrapping a string constant.
- scan_file(path: Path) -> list[tuple[str, str, int]]: (kind, name, lineno) findings; kinds are "class", "async function", and "function".
- main() -> None; entry under the main guard via raise SystemExit(main()).

## Behavior & Invariants
- scan_file reads the file as UTF-8; UnicodeDecodeError and OSError yield no findings; SyntaxError likewise yields none, so unparseable files are silently skipped.
- Findings come from a full ast.walk, so nested definitions are included; each docstring-only definition contributes one tuple with its definition line number.
- main() walks from Path.cwd(); for each file with findings it prints every tuple as "<relative posix path>:<lineno>: <kind> <name>", using the path relative to the scan root; files without findings print nothing.
- The tool never raises on bad input files: unreadable, non-UTF-8, and syntactically invalid files are all skipped without messages.

## Constraints
Termux shebang; from __future__ import annotations; stdlib only (ast, fnmatch, os, pathlib, typing).
"""

from __future__ import annotations
import ast
from fnmatch import fnmatchcase
import os
from pathlib import Path
from typing import TYPE_CHECKING, Iterator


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


def walk_py_files(root: Path) -> Iterator[Path]:
    for path in rglob(root, "*.py"):
        if path.is_file():
            yield path


def is_docstring_only(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> bool:

    body = node.body
    if len(body) != 1:
        return False
    stmt = body[0]
    if not isinstance(stmt, ast.Expr):
        return False
    value = stmt.value
    return isinstance(value, ast.Constant) and isinstance(value.value, str)


def scan_file(path: Path) -> list[tuple[str, str, int]]:

    try:
        source = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError:
        return []
    findings: list[tuple[str, str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            kind = "class"
        elif isinstance(node, ast.AsyncFunctionDef):
            kind = "async function"
        elif isinstance(node, ast.FunctionDef):
            kind = "function"
        else:
            continue
        if is_docstring_only(node):
            findings.append((kind, node.name, node.lineno))
    return findings


def main() -> None:

    root = Path.cwd()
    for path in walk_py_files(root):
        findings = scan_file(path)
        if not findings:
            continue
        rel = path.relative_to(root)
        for kind, name, lineno in findings:
            print(f"{rel}:{lineno}: {kind} {name}")


if __name__ == "__main__":
    raise SystemExit(main())
