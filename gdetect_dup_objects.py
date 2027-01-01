#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a duplicate-object detector that hashes annotation-stripped canonical forms of top-level functions, classes and constants across the .py files of the current directory and writes per-type duplicate reports as JSON.

## Goal
A refactoring aid: find code objects that exist identically (modulo annotations and formatting) in more than one file under the current directory, ignoring anything under ./output.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: the shared scandir walk (symlinks skipped, heavy directories pruned, unreadable dirs ignored).
- class TypeAnnotationChecker(ast.NodeVisitor): attribute has_annotations starts False; visit_FunctionDef (also serving AsyncFunctionDef) sets the flag when the function has a return annotation or any annotated argument among args, kwonlyargs, vararg or kwarg, then generic_visit; visit_AnnAssign sets the flag and generic_visits.
- class AnnotationStripper(ast.NodeTransformer): visit_FunctionDef (also serving AsyncFunctionDef) nulls node.returns and every argument annotation, generic_visits, and returns the node; visit_AnnAssign turns an annotated assignment that has a value into a plain ast.Assign over the same target and value, and removes annotation-only statements (returns None).
- get_canonical_structure(node: ast.AST) -> str: reparse ast.unparse(node), run the stripper, unparse again.
- check_annotations(node: ast.AST) -> bool: run TypeAnnotationChecker, return has_annotations.
- extract_objects_from_file(file_path: Path) -> list[dict[str, Any]]: utf-8 read plus ast.parse; SyntaxError, UnicodeDecodeError or PermissionError silently yield []. Only direct children of the module count: FunctionDef and AsyncFunctionDef give type "function"; ClassDef gives "class"; Assign or AnnAssign whose targets (node.target for AnnAssign) include a Name with an all-uppercase identifier give "constant". Each record carries: type, name (node.name, or the ast.unparse of the whole statement for assignments), file (string path), line (node.lineno), canonical_code, has_annotations.
- main() -> None. Guard: raise SystemExit(main()).

## Behavior & Invariants
Scans Path.cwd() via rglob for *.py files, excluding files anywhere under the ./output directory; ./output is created if missing (exist_ok). A multiprocessing Pool sized to cpu_count maps extract_objects_from_file; results are flattened. Objects group by (type, canonical_code); groups with more than one instance are duplicates. Each duplicate entry carries canonical_code, count, differ_in_type_annotations (instances disagree on has_annotations), and instances as {file, line, has_annotations}. Writes output/duplicate_functions.json, output/duplicate_classes.json, output/duplicate_constants.json (indent 2), each list sorted by count descending. The console summary prints "Scan completed!", the total number of unique duplicated structures, then per type the duplicate count, how many differ in type annotations, and the JSON file path. Canonicalization intentionally keeps docstrings and bodies; only annotations and formatting (via the ast.unparse round-trip) are normalized. Exit 0 implicitly.

## Constraints
; from __future__ import annotations. Stdlib only: ast, fnmatch, json, os, pathlib, typing, multiprocessing.
"""

from __future__ import annotations
import ast
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any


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


class TypeAnnotationChecker(ast.NodeVisitor):
    def __init__(self) -> None:
        self.has_annotations = False

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        if node.returns:
            self.has_annotations = True
        for arg in node.args.args + node.args.kwonlyargs:
            if arg.annotation:
                self.has_annotations = True
        if node.args.vararg and node.args.vararg.annotation:
            self.has_annotations = True
        if node.args.kwarg and node.args.kwarg.annotation:
            self.has_annotations = True
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.visit_FunctionDef(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self.has_annotations = True
        self.generic_visit(node)


class AnnotationStripper(ast.NodeTransformer):
    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> ast.AST:
        node.returns = None
        for arg in node.args.args + node.args.kwonlyargs:
            arg.annotation = None
        if node.args.vararg:
            node.args.vararg.annotation = None
        if node.args.kwarg:
            node.args.kwarg.annotation = None
        self.generic_visit(node)
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        return self.visit_FunctionDef(node)

    def visit_AnnAssign(self, node: ast.AnnAssign):
        if node.value is not None:
            return ast.Assign(targets=[node.target], value=node.value)
        return None


def get_canonical_structure(node: ast.AST) -> str:
    stripped_node = AnnotationStripper().visit(ast.parse(ast.unparse(node)))
    return ast.unparse(stripped_node)


def check_annotations(node: ast.AST) -> bool:
    checker = TypeAnnotationChecker()
    checker.visit(node)
    return checker.has_annotations


def extract_objects_from_file(file_path: Path) -> list[dict[str, Any]]:
    results = []
    try:
        source = file_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(file_path))
    except (SyntaxError, UnicodeDecodeError, PermissionError):
        return results
    for node in ast.iter_child_nodes(tree):
        obj_type = None
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            obj_type = "function"
        elif isinstance(node, ast.ClassDef):
            obj_type = "class"
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            is_constant = any(isinstance(t, ast.Name) and t.id.isupper() for t in targets)
            if is_constant:
                obj_type = "constant"
        if obj_type:
            canonical_code = get_canonical_structure(node)
            has_type_hints = check_annotations(node)
            # ty: ignore[missing-attribute]
            results.append({
                "type": obj_type,
                "name": getattr(node, "name", ast.unparse(node)),
                "file": str(file_path),
                "line": node.lineno,
                "canonical_code": canonical_code,
                "has_annotations": has_type_hints,
            })
    return results


def main() -> None:

    import multiprocessing as mp

    current_dir = Path.cwd()
    output_dir = current_dir / "output"
    output_dir.mkdir(exist_ok=True)
    python_files = [p for p in rglob(current_dir, "*.py") if output_dir not in p.parents]
    print(f"Scanning {len(python_files)} Python file(s) across CPU cores...")
    with mp.Pool(mp.cpu_count()) as pool:
        file_results = pool.map(extract_objects_from_file, python_files)
    all_objects = [obj for sublist in file_results for obj in sublist]
    grouped_objects: dict[tuple[Any, Any], list[dict[str, Any]]] = {}
    for obj in all_objects:
        key = (obj["type"], obj["canonical_code"])
        grouped_objects.setdefault(key, []).append(obj)
    categorized_duplicates: dict[str, list[dict[str, Any]]] = {"function": [], "class": [], "constant": []}
    total_duplicates = 0
    for (obj_type, canonical_code), instances in grouped_objects.items():
        if len(instances) > 1:
            total_duplicates += 1
            has_ann_set = {inst["has_annotations"] for inst in instances}
            differ_in_annotations = len(has_ann_set) > 1
            duplicate_entry = {
                "canonical_code": canonical_code,
                "count": len(instances),
                "differ_in_type_annotations": differ_in_annotations,
                "instances": [
                    {"file": inst["file"], "line": inst["line"], "has_annotations": inst["has_annotations"]}
                    for inst in instances
                ],
            }
            categorized_duplicates[obj_type].append(duplicate_entry)
    for obj_type, duplicates in categorized_duplicates.items():
        duplicates.sort(key=lambda x: x["count"], reverse=True)
        output_file = output_dir / f"duplicate_{obj_type}s.json"
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(duplicates, f, indent=2)
    print("\nScan completed!")
    print(f"- Total unique duplicated structures found: {total_duplicates}")
    for obj_type, items in categorized_duplicates.items():
        annotation_diff_count = sum(1 for item in items if item["differ_in_type_annotations"])
        print(
            f"- {obj_type.capitalize()}s: {len(items)} duplicates "
            f"({annotation_diff_count} differ in type annotations) -> saved to output/duplicate_{obj_type}s.json"
        )


if __name__ == "__main__":
    raise SystemExit(main())
