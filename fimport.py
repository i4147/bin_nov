#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a static-analysis CLI that lists every import statement not at module top level across the Python files under the current directory.

## Interface
- class ImportVisitor(ast.NodeVisitor): __init__ sets a nesting counter to 0 and an empty non_top_level_imports list of AST import nodes; _is_top_level() returns True when nesting is 0; _visit_nested(node) increments the counter, calls generic_visit, then decrements. visit_FunctionDef, visit_AsyncFunctionDef, visit_ClassDef, visit_For, visit_AsyncFor, visit_While, visit_If, visit_With, visit_AsyncWith, and visit_Try all route through _visit_nested, so imports nested inside any of those constructs are captured at any depth. visit_Import and visit_ImportFrom append the node to non_top_level_imports when not at top level and always call generic_visit.
- find_python_files(root: Path) -> Iterable[Path]: rglob(root, "*.py").
- format_import(node: ast.stmt) -> str: for ast.Import, "import <name>[ as <alias>], ..." comma-space joined; for ast.ImportFrom, "from <module> import <names>" where relative imports render one dot per level before the module (the module may be empty, giving "from . import x"); any other node yields "<unknown import>".
- inspect_file(path) -> list of (lineno, statement text) pairs.
- main() -> None.

## Behavior & Invariants
- inspect_file reads UTF-8; a UnicodeDecodeError triggers a re-read with errors ignored. A SyntaxError prints "[WARN] Skipping <path> (syntax error: <e>)" and returns an empty list. Line numbers come from the node with a "?" fallback when missing.
- rglob contract (corpus-standard): a scandir-based recursive fnmatch glob that never follows symlinks, skips heavy directories (.git, __pycache__, tool caches, virtualenvs, node_modules, site-packages, dist, build, target, IDE dirs, __pypackages__, .gradle), silently drops subtrees on OSError, and delegates patterns containing a slash to pathlib rglob.
- main scans Path.cwd(); a file with findings prints a blank line, the file path, then one "  line <n>: <stmt>" per import in file order; when nothing was found anywhere it prints "No non-top-level imports found."

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: ast, fnmatch, os, pathlib, typing; Iterable from collections.abc imported only under TYPE_CHECKING. Stdlib-only module: no argparse, no third-party dependencies.
"""

from __future__ import annotations
import ast
from fnmatch import fnmatchcase
import os
from pathlib import Path
from typing import TYPE_CHECKING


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


if TYPE_CHECKING:
    from collections.abc import Iterable


class ImportVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self._nesting_level = 0
        self.non_top_level_imports: list[ast.stmt] = []

    def _is_top_level(self) -> bool:
        return self._nesting_level == 0

    def _visit_nested(self, node: ast.AST) -> None:
        self._nesting_level += 1
        self.generic_visit(node)
        self._nesting_level -= 1

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_nested(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_nested(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._visit_nested(node)

    def visit_For(self, node: ast.For) -> None:
        self._visit_nested(node)

    def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
        self._visit_nested(node)

    def visit_While(self, node: ast.While) -> None:
        self._visit_nested(node)

    def visit_If(self, node: ast.If) -> None:
        self._visit_nested(node)

    def visit_With(self, node: ast.With) -> None:
        self._visit_nested(node)

    def visit_AsyncWith(self, node: ast.AsyncWith) -> None:
        self._visit_nested(node)

    def visit_Try(self, node: ast.Try) -> None:
        self._visit_nested(node)

    def visit_Import(self, node: ast.Import) -> None:
        if not self._is_top_level():
            self.non_top_level_imports.append(node)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if not self._is_top_level():
            self.non_top_level_imports.append(node)
        self.generic_visit(node)


def find_python_files(root: Path) -> Iterable[Path]:
    return rglob(root, "*.py")


def format_import(node: ast.stmt) -> str:
    if isinstance(node, ast.Import):
        parts = []
        for alias in node.names:
            if alias.asname:
                parts.append(f"{alias.name} as {alias.asname}")
            else:
                parts.append(alias.name)
        return "import " + ", ".join(parts)
    if isinstance(node, ast.ImportFrom):
        module = node.module or ""
        parts = []
        for alias in node.names:
            if alias.asname:
                parts.append(f"{alias.name} as {alias.asname}")
            else:
                parts.append(alias.name)
        level_dots = "." * (node.level or 0)
        module_str = level_dots + module if module else level_dots
        return f"from {module_str} import " + ", ".join(parts)
    return "<unknown import>"


def inspect_file(path: Path):
    try:
        source = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        source = path.read_text(encoding="utf-8", errors="ignore")
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError as e:
        print(f"[WARN] Skipping {path} (syntax error: {e})")
        return []
    visitor = ImportVisitor()
    visitor.visit(tree)
    results = []
    for node in visitor.non_top_level_imports:
        lineno = getattr(node, "lineno", "?")
        results.append((lineno, format_import(node)))
    return results


def main() -> None:
    root = Path.cwd()
    any_found = False
    for py_file in find_python_files(root):
        imports = inspect_file(py_file)
        if not imports:
            continue
        any_found = True
        print(f"\n{py_file}:")
        for lineno, stmt in imports:
            print(f"  line {lineno}: {stmt}")
    if not any_found:
        print("No non-top-level imports found.")


if __name__ == "__main__":
    raise SystemExit(main())
