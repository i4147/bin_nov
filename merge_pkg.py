#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a package-merging build tool that collapses a Python package directory into one runnable .py file using the ast module, embedding assets as base64.

## Goal
Given a project directory (whose name becomes the root package name) and an output path, parse every .py file below it, rewrite relative imports to absolute ones, concatenate all code into a single module (assignments, then classes, then functions, then main-guard bodies), prepend a base64 asset loader when an assets/ directory exists, and write the merged source.

## Interface
CLI (no argparse): exactly two positional arguments via sys.argv — project_dir, output_file; fewer than 2 prints "Usage: python merge_package.py <project_dir> <output_file>" and exits 1.
Helper rglob plus module constant _RGLIB_SKIP_DIRS: standard scandir-based recursive fnmatch walk (symlinks skipped, skip-dir names pruned, OSError silent, patterns containing a slash delegate to Path.rglob).
Class Module: __init__(self, name: str, path: Path) with attributes imports, functions, classes, assignments, main_body (lists) and dunder_all (None until found).
Functions:
- parse_module(module: Module) — classify top-level AST nodes.
- resolve_imports(modules: dict, root_pkg_name: str) -> list
- package_assets(asset_dir: Path, root_pkg_name: str) -> tuple
- merge_package(project_dir: str, output_file: str)

## Behavior & Invariants
- parse_module: read UTF-8, ast.parse; an Assign targeting __all__ is stored in dunder_all and also kept in assignments; Import/ImportFrom nodes go to imports; an If whose test unparses containing both "__name__" and "__main__" contributes its body to main_body and is consumed; FunctionDef/AsyncFunctionDef go to functions; ClassDef to classes; everything else to assignments.
- resolve_imports: rewrite each ImportFrom with level greater than 0 into an absolute import computed from the module name (level 1 resolves against the parent package; deeper levels drop one fewer part). When the resolved module equals the root package name and the first alias is not "*", replace the statement with one "import {root}.{alias} as {asname or name}" statement per alias appended to the final list; otherwise keep the rewritten import. All imports are collected and each module's import list is emptied afterwards.
- package_assets: walk asset_dir with os.walk; key each file by its path relative to asset_dir.parent (keys start with the assets directory name), value is the base64 text of the bytes. Generate loader AST statements that, at import time, decode every asset into a fresh tempfile.mkdtemp directory (creating subdirectories as needed) and patch builtins.open so open() calls given strings starting with "{root_pkg_name}/" (or the same prefix using the platform separator) are redirected into that temp directory.
- merge_package: module name is the dotted path relative to the project's parent with the suffix removed and a trailing ".__init__" stripped; __pycache__ entries skipped. Output is a module docstring line reading "Single-file build of {root_pkg_name}", then asset loader nodes, then resolved imports, then every module's assignments, classes and functions (module discovery order), then for each module with a main body an "if __name__ == '__main__':" block carrying that body. ast.unparse the assembled module, write UTF-8, print "Successfully merged {pkg} into {output}".

## Constraints
Shebang; from __future__ import annotations; stdlib only: ast, base64, fnmatch, json, os, pathlib, sys. No third-party imports.

## Spec Gaps
Asset keys are prefixed with the assets directory name while the generated open() redirect matches strings starting with the package name; reproduce this exact asymmetric behavior unless a clearer intent is available.
"""

from __future__ import annotations
import ast
import base64
from fnmatch import fnmatchcase
import json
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


class Module:
    def __init__(self, name: str, path: Path):
        self.name = name
        self.path = path
        self.imports = []
        self.functions = []
        self.classes = []
        self.assignments = []
        self.main_body = []
        self.dunder_all = None


def parse_module(module: Module):
    source = module.path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(module.path))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets):
            module.dunder_all = node
            module.assignments.append(node)
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            module.imports.append(node)
            continue
        if isinstance(node, ast.If):
            test = ast.unparse(node.test)
            if "__name__" in test and "__main__" in test:
                module.main_body.extend(node.body)
                continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            module.functions.append(node)
        elif isinstance(node, ast.ClassDef):
            module.classes.append(node)
        else:
            module.assignments.append(node)


def resolve_imports(modules: dict, root_pkg_name: str) -> list:
    final_imports = []
    for mod in modules.values():
        for imp in mod.imports:
            if isinstance(imp, ast.ImportFrom) and imp.level > 0:
                parts = mod.name.split(".")
                if imp.level > 1:
                    base_parts = parts[: -(imp.level - 1)]
                else:
                    base_parts = parts[:-1]
                base_pkg = ".".join(base_parts)
                if imp.module:
                    abs_module = f"{base_pkg}.{imp.module}" if base_pkg else imp.module
                else:
                    abs_module = base_pkg
                imp.module = abs_module
                imp.level = 0
                if abs_module == root_pkg_name and not imp.names[0].name == "*":
                    new_imports = []
                    for alias in imp.names:
                        new_imports.append(
                            ast.parse(f"import {root_pkg_name}.{alias.name} as {alias.asname or alias.name}").body[0]
                        )
                    final_imports.extend(new_imports)
                    continue
            final_imports.append(imp)
        mod.imports = []
    return final_imports


def package_assets(asset_dir: Path, root_pkg_name: str) -> tuple:
    assets = {}
    for root, _, files in os.walk(asset_dir):
        for f in files:
            fp = Path(root) / f
            rel_path = fp.relative_to(asset_dir.parent)
            assets[str(rel_path)] = base64.b64encode(fp.read_bytes()).decode("utf-8")
    assets_json = json.dumps(assets, indent=4)
    loader_code = f"""
import os, base64, tempfile
_ASSETS = {assets_json}
_TEMP_DIR = tempfile.mkdtemp()
for _rel_path, _b64 in _ASSETS.items():
    _abs_path = os.path.join(_TEMP_DIR, _rel_path)
    os.makedirs(os.path.dirname(_abs_path), exist_ok=True)
    with open(_abs_path, 'wb') as _f:
        _f.write(base64.b64decode(_b64))
_orig_open = open
def _patched_open(file, mode='r', buffering=-1, encoding=None, errors=None, newline=None, closefd=True, opener=None):
    _str_file = str(file)
    if isinstance(file, str) and (_str_file.startswith("{root_pkg_name}/") or _str_file.startswith("{root_pkg_name}\\\\")):
        _new_path = os.path.join(_TEMP_DIR, _str_file)
        return _orig_open(_new_path, mode, buffering, encoding, errors, newline, closefd, opener)
    return _orig_open(file, mode, buffering, encoding, errors, newline, closefd, opener)
import builtins
builtins.open = _patched_open
"""
    return ast.parse(loader_code).body


def merge_package(project_dir: str, output_file: str):
    project_path = Path(project_dir).resolve()
    root_pkg_name = project_path.name
    py_files = list(rglob(project_path, "*.py"))
    asset_dir = project_path / "assets"
    modules = {}
    for py_file in py_files:
        if py_file.name == "__pycache__":
            continue
        rel_path = py_file.relative_to(project_path.parent)
        mod_name = ".".join(rel_path.with_suffix("").parts)
        mod_name = mod_name.removesuffix(".__init__")
        mod = Module(mod_name, py_file)
        parse_module(mod)
        modules[mod_name] = mod
    all_imports = resolve_imports(modules, root_pkg_name)
    asset_nodes = []
    if asset_dir.exists():
        asset_nodes = package_assets(asset_dir, root_pkg_name)
    final_body = []
    final_body.extend(asset_nodes)
    final_body.extend(all_imports)
    for mod in modules.values():
        final_body.extend(mod.assignments)
    for mod in modules.values():
        final_body.extend(mod.classes)
    for mod in modules.values():
        final_body.extend(mod.functions)
    for mod in modules.values():
        if mod.main_body:
            final_body.append(ast.parse("if __name__ == '__main__':").body[0])
            final_body[-1].body = mod.main_body
    header = f'"""Single-file build of {root_pkg_name}"""\n'
    final_code = header + ast.unparse(ast.Module(body=final_body, type_ignores=[]))
    Path(output_file).write_text(final_code, encoding="utf-8")
    print(f"Successfully merged {root_pkg_name} into {output_file}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python merge_package.py <project_dir> <output_file>")
        sys.exit(1)
    merge_package(sys.argv[1], sys.argv[2])
