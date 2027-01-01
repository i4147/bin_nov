#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Python 3.14 duplicate-code detector that scans a directory of .py files with a pool of subinterpreters, canonicalizes top-level functions, classes and constants (optionally alpha-renaming variables), reports duplicate patterns with JSON and HTML reports, and acts as a CI gate via a duplicate threshold.

## Goal

Find structurally identical code objects across a codebase. Each top-level function, class, or ALL-CAPS constant is normalized to a canonical text form (docstrings, annotations and — in fuzzy mode — variable names removed), grouped by that form, and any group with more than one instance is a duplicate. Outputs: console summary plus per-type JSON files and one HTML report under ./output.

## Interface

Constant `MIN_AST_NODES = 5`. Class `TypeAnnotationChecker(ast.NodeVisitor)` with attribute `has_annotations: bool`; it flags a return annotation, any annotation on positional-or-keyword or keyword-only args, vararg or kwarg annotations, and any annotated assignment (AnnAssign), then generic-visits; AsyncFunctionDef delegates to the FunctionDef handler. Class `CodeNormalizer(ast.NodeTransformer)` with `__init__(self, fuzzy: bool = True)`, a per-instance `var_map` and counter, and `_get_norm_var(name) -> str` (keep names starting with double underscore or fully uppercase even in fuzzy mode; otherwise assign stable var_0, var_1, ... per map). Methods: `_strip_docstring(node)` removes a leading string-constant statement from function/class/module bodies; `visit_FunctionDef` also clears node.returns and every argument annotation and (fuzzy) renames argument names; `visit_AsyncFunctionDef` delegates; `visit_ClassDef` strips docstrings and recurses; `visit_AnnAssign` converts annotated assignments with a value into plain Assign (visited recursively) and deletes bare annotations (returns None); `visit_Name` renames Load/Store names in fuzzy mode.

Functions:
- `get_canonical_structure(node: ast.AST, fuzzy: bool = True) -> str`: re-parse a copy via ast.parse(ast.unparse(node)), apply CodeNormalizer, return ast.unparse of the result.
- `has_type_annotations(node: ast.AST) -> bool`, `count_ast_nodes(node: ast.AST) -> int` (ast.walk count).
- `process_file_task(task_args: tuple[str, bool, int]) -> list[dict[str, Any]]`: module-level worker taking (file path string, enable fuzzy, min nodes); silently returns [] on SyntaxError, UnicodeDecodeError or PermissionError; inspects only direct children of the module AST; children under min_nodes are skipped; classification: FunctionDef/AsyncFunctionDef as "function", ClassDef as "class", Assign/AnnAssign as "constant" when any Name target is uppercase; each hit is a dict with keys type, name (node.name for functions/classes, unparsed source otherwise), file, line (lineno or 0), raw_code (unparsed), canonical_code, has_annotations.
- `generate_html_report(categorized_duplicates: dict[str, list[dict[str, Any]]], output_path: Path) -> None`: writes a styled HTML document (cards per pattern with occurrence count, an annotation badge — warning when instances differ in having annotations, success when identical — the canonical code in a pre block, and an instances table of file, line, has-annotations) via `dh.atomic_write(output_path, html, encoding="utf-8")`.
- `main() -> None`.

## Behavior and Invariants

CLI: description "Python 3.14 Duplicate Detector via Subinterpreters"; `-d/--dir` str default "." (resolved as root); `-D/--disable-fuzzy` (turns off alpha-renaming); `-m/--min-nodes` int default MIN_AST_NODES; `-M/--max-duplicates` int default -1 (CI gate). Requires Python 3.14 or newer: exiting with an error message when sys.version_info is older (InterpreterPoolExecutor needs it).

Collection: output directory is `<cwd>/output`, created if absent; candidate files are `*.py` from the scandir-based `rglob` (never follows symlinks, prunes `_RGLIB_SKIP_DIRS`, swallows OSErrors), excluding any file whose path parts contain a name from `dh.SKIP_DIRS` and anything under the output directory. Work is dispatched as (path, not disable_fuzzy, min_nodes) tuples through `InterpreterPoolExecutor().map` and flattened.

Grouping: key is (type, canonical_code); groups with more than one instance are duplicates. Each instance set records whether members disagree on has_annotations; mismatching groups emit GitHub Actions style warning lines of the form `::warning file=<path>,line=<line>::Duplicate <type> detected with mismatched type annotations.` for every instance. Entries are collected per type ("function", "class", "constant"), sorted by occurrence count descending, and written as `duplicate_functions.json`, `duplicate_classes.json`, `duplicate_constants.json` (JSON, indent 2, UTF-8 atomic writes) plus `report.html`.

Summary output: a ruled banner "PYTHON 3.14 SUBINTERPRETER SCAN SUMMARY", totals of unique duplicated patterns and annotation mismatches, per-type lines "Functions: N duplicates (M differ in type annotations)", and the JSON/HTML output paths. CI gate: when --max-duplicates is 0 or positive and the total unique duplicate patterns exceed it, print an "[ERROR]" line naming both numbers and exit with status 1; otherwise exit 0.

## Constraints

Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`. Stdlib: argparse, ast, fnmatch, json, os, pathlib, sys, typing, concurrent.futures (InterpreterPoolExecutor). Device helpers: `dh.SKIP_DIRS` (a collection of directory names) and `dh.atomic_write(path, text, encoding="utf-8")`. No third-party packages. Keep the normalize-via-unparse-reparse round trip (it erases formatting), the top-level-children-only scan, picklable/plain worker functions, and the fuzzy-renaming skip rules for dunder-prefixed and uppercase names.
"""

from __future__ import annotations
import argparse
import ast
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Any

from dh import SKIP_DIRS, atomic_write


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


MIN_AST_NODES: int = 5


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


class CodeNormalizer(ast.NodeTransformer):
    def __init__(self, fuzzy: bool = True) -> None:
        super().__init__()
        self.fuzzy = fuzzy
        self.var_map: dict[str, str] = {}
        self.var_counter = 0

    def _get_norm_var(self, name: str) -> str:
        if not self.fuzzy or name.startswith("__") or name.isupper():
            return name
        if name not in self.var_map:
            self.var_map[name] = f"var_{self.var_counter}"
            self.var_counter += 1
        return self.var_map[name]

    def _strip_docstring(self, node: Any) -> None:
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module))
            and node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
            and isinstance(node.body[0].value.value, str)
        ):
            node.body.pop(0)

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> ast.FunctionDef | ast.AsyncFunctionDef:
        self._strip_docstring(node)
        node.returns = None
        for arg in node.args.args + node.args.kwonlyargs:
            arg.annotation = None
            if self.fuzzy:
                arg.arg = self._get_norm_var(arg.arg)
        if node.args.vararg:
            node.args.vararg.annotation = None
            if self.fuzzy:
                node.args.vararg.arg = self._get_norm_var(node.args.vararg.arg)
        if node.args.kwarg:
            node.args.kwarg.annotation = None
            if self.fuzzy:
                node.args.kwarg.arg = self._get_norm_var(node.args.kwarg.arg)
        self.generic_visit(node)
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        return self.visit_FunctionDef(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.ClassDef:
        self._strip_docstring(node)
        self.generic_visit(node)
        return node

    def visit_AnnAssign(self, node: ast.AnnAssign):
        if node.value is not None:
            new_node = ast.Assign(targets=[node.target], value=node.value)
            return self.visit(new_node)
        return None

    def visit_Name(self, node: ast.Name) -> ast.Name:
        if self.fuzzy and isinstance(node.ctx, (ast.Store, ast.Load)):
            node.id = self._get_norm_var(node.id)
        return node


def get_canonical_structure(node: ast.AST, fuzzy: bool = True) -> str:
    node_copy = ast.parse(ast.unparse(node))
    normalized_node = CodeNormalizer(fuzzy=fuzzy).visit(node_copy)
    return ast.unparse(normalized_node)


def has_type_annotations(node: ast.AST) -> bool:
    checker = TypeAnnotationChecker()
    checker.visit(node)
    return checker.has_annotations


def count_ast_nodes(node: ast.AST) -> int:
    return sum(1 for _ in ast.walk(node))


def process_file_task(task_args: tuple[str, bool, int]) -> list[dict[str, Any]]:

    file_str, enable_fuzzy, min_nodes = task_args
    file_path = Path(file_str)
    extracted_objects = []
    try:
        source_code = file_path.read_text(encoding="utf-8")
        tree = ast.parse(source_code, filename=file_str)
    except (SyntaxError, UnicodeDecodeError, PermissionError):
        return extracted_objects
    for node in ast.iter_child_nodes(tree):
        if count_ast_nodes(node) < min_nodes:
            continue
        obj_type = None
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            obj_type = "function"
        elif isinstance(node, ast.ClassDef):
            obj_type = "class"
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id.isupper() for t in targets):
                obj_type = "constant"
        if obj_type:
            canonical_code = get_canonical_structure(node, fuzzy=enable_fuzzy)
            extracted_objects.append({
                "type": obj_type,
                "name": getattr(node, "name", ast.unparse(node)),
                "file": file_str,
                "line": getattr(node, "lineno", 0),
                "raw_code": ast.unparse(node),
                "canonical_code": canonical_code,
                "has_annotations": has_type_annotations(node),
            })
    return extracted_objects


def generate_html_report(categorized_duplicates: dict[str, list[dict[str, Any]]], output_path: Path) -> None:

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Python 3.14 Duplicate Code Report</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 20px; background: #f8f9fa; color: #333; }}
        h1, h2 {{ color: #1e293b; }}
        .card {{ background: white; padding: 20px; border-radius: 8px; margin-bottom: 20px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
        .tag {{ display: inline-block; padding: 3px 8px; border-radius: 4px; font-size: 12px; font-weight: bold; font-family: monospace; }}
        .tag-warning {{ background: #fef3c7; color: #92400e; }}
        .tag-success {{ background: #d1fae5; color: #065f46; }}
        pre {{ background: #0f172a; color: #f8fafc; padding: 15px; border-radius: 6px; overflow-x: auto; font-size: 13px; }}
        table {{ width: 100%; border-collapse: collapse; margin-top: 10px; }}
        th, td {{ text-align: left; padding: 8px 12px; border-bottom: 1px solid #e2e8f0; font-size: 14px; }}
        th {{ background: #f1f5f9; }}
    </style>
</head>
<body>
    <h1>Python 3.14 Duplicate Code Inspection Report</h1>
    <p>Powered by Python 3.14 <code>InterpreterPoolExecutor</code> parallel AST parsing.</p>
"""
    for obj_type, entries in categorized_duplicates.items():
        if not entries:
            continue
        html_content += f"<h2>{obj_type.capitalize()} Duplicates ({len(entries)})</h2>"
        for idx, entry in enumerate(entries, 1):
            annotation_badge = (
                '<span class="tag tag-warning">Differs in Type Annotations</span>'
                if entry["differ_in_type_annotations"]
                else '<span class="tag tag-success">Identical Annotations</span>'
            )
            html_content += f"""
            <div class="card">
                <h3>#{idx} Canonical Pattern ({entry["count"]} occurrences) {annotation_badge}</h3>
                <pre><code>{entry["canonical_code"]}</code></pre>
                <table>
                    <thead>
                        <tr><th>File Path</th><th>Line Number</th><th>Has Type Annotations</th></tr>
                    </thead>
                    <tbody>
            """
            for inst in entry["instances"]:
                html_content += f"""
                    <tr>
                        <td><code>{inst["file"]}</code></td>
                        <td>{inst["line"]}</td>
                        <td>{"Yes" if inst["has_annotations"] else "No"}</td>
                    </tr>
                """
            html_content += "</tbody></table></div>"
    html_content += "</body></html>"
    atomic_write(output_path, html_content, encoding="utf-8")


def main() -> None:

    from concurrent.futures import InterpreterPoolExecutor

    if sys.version_info < (3, 14):
        sys.exit("Error: This script requires Python 3.14 or newer to use InterpreterPoolExecutor.")

    parser = argparse.ArgumentParser(description="Python 3.14 Duplicate Detector via Subinterpreters")
    parser.add_argument("-d", "--dir", type=str, default=".", help="Root directory to scan recursively")
    parser.add_argument("-D", "--disable-fuzzy", action="store_true", help="Disable variable alpha-renaming matching")
    parser.add_argument("-m", "--min-nodes", type=int, default=MIN_AST_NODES, help="Minimum AST node count threshold")
    parser.add_argument(
        "-M", "--max-duplicates", type=int, default=-1, help="Max duplicates allowed before exit failure"
    )
    args = parser.parse_args()
    root_dir = Path(args.dir).resolve()
    output_dir = Path.cwd() / "output"
    output_dir.mkdir(exist_ok=True)
    python_files = [
        str(p)
        for p in rglob(root_dir, "*.py")
        if not any(part in SKIP_DIRS for part in p.parts) and output_dir not in p.parents
    ]
    print(f"Scanning {len(python_files)} Python file(s) using Python 3.14 InterpreterPoolExecutor...")
    tasks = [(p, not args.disable_fuzzy, args.min_nodes) for p in python_files]
    with InterpreterPoolExecutor() as executor:
        raw_results = list(executor.map(process_file_task, tasks))
    all_objects = [item for sublist in raw_results for item in sublist]
    grouped_objects: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for obj in all_objects:
        key = (obj["type"], obj["canonical_code"])
        grouped_objects.setdefault(key, []).append(obj)
    categorized_duplicates: dict[str, list[dict[str, Any]]] = {"function": [], "class": [], "constant": []}
    total_duplicates = 0
    annotation_diff_total = 0
    for (obj_type, canonical_code), instances in grouped_objects.items():
        if len(instances) > 1:
            total_duplicates += 1
            has_ann_set = {inst["has_annotations"] for inst in instances}
            differ_in_annotations = len(has_ann_set) > 1
            if differ_in_annotations:
                annotation_diff_total += 1
            entry = {
                "canonical_code": canonical_code,
                "count": len(instances),
                "differ_in_type_annotations": differ_in_annotations,
                "instances": [
                    {"file": inst["file"], "line": inst["line"], "has_annotations": inst["has_annotations"]}
                    for inst in instances
                ],
            }
            categorized_duplicates[obj_type].append(entry)
            if differ_in_annotations:
                for inst in instances:
                    print(
                        f"::warning file={inst['file']},line={inst['line']}::"
                        f"Duplicate {obj_type} detected with mismatched type annotations."
                    )
    for obj_type, entries in categorized_duplicates.items():
        entries.sort(key=lambda x: x["count"], reverse=True)
        json_file = output_dir / f"duplicate_{obj_type}s.json"
        atomic_write(json_file, json.dumps(entries, indent=2), encoding="utf-8")
    html_report_path = output_dir / "report.html"
    generate_html_report(categorized_duplicates, html_report_path)
    print("\n" + "=" * 50)
    print("PYTHON 3.14 SUBINTERPRETER SCAN SUMMARY")
    print("=" * 50)
    print(f"Total Unique Duplicated Patterns : {total_duplicates}")
    print(f"Annotation Mismatch Count        : {annotation_diff_total}")
    print("-" * 50)
    for obj_type, entries in categorized_duplicates.items():
        diff_count = sum(1 for e in entries if e["differ_in_type_annotations"])
        print(f"  - {obj_type.capitalize()}s: {len(entries)} duplicates ({diff_count} differ in type annotations)")
    print("-" * 50)
    print(f"JSON outputs saved to : {output_dir}/duplicate_*.json")
    print(f"HTML report saved to  : {html_report_path}")
    if args.max_duplicates >= 0 and total_duplicates > args.max_duplicates:
        print(f"\n[ERROR] Total duplicates ({total_duplicates}) exceeds allowed threshold ({args.max_duplicates}).")
        sys.exit(1)


if __name__ == "__main__":
    raise SystemExit(main())
