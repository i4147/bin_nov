#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a libcst-based CLI that strips comments and module, function and class docstrings from Python files, preserving shebangs and type or format pragmas, validating output with ast.parse before writing.

## Goal
For each discovered .py file: remove all comments except shebang ("#!"), "# type:" prefixed, "# fmt:" prefixed and the exact forms "# fmt: skip", "# fmt: on", "# fmt: off"; drop the first statement of the module, each function and each class when it is a bare string literal (docstring), replacing emptied bodies with pass; validate the transformed code parses; write in place; print one status line per file.

## Interface
Constants: MAX_WORKERS = 8; PRESERVE_PREFIXES = ("#!", "# type:", "# fmt:"); PRESERVE_EXACT = frozenset({"# fmt: skip", "# fmt: on", "# fmt: off"}).
rglob plus _RGLIB_SKIP_DIRS: standard scandir-based recursive fnmatch walk (symlinks skipped, prune set applied, OSError silent, patterns containing a slash delegate to Path.rglob).
Functions:
- should_preserve_comment(comment_text: str) -> bool
- process_file(file_path: Path) -> str
- gather_files(inputs: list[str]) -> list[Path]
- main() -> None
Class StripTransformer(cst.CSTTransformer) with: leave_Comment(original_node, updated_node) -> BaseLeaf | RemovalSentinel; static _strip_leading_string(body: Sequence[BaseStatement]) -> tuple[BaseStatement, ...]; _strip_suite(suite) -> BaseSuite; leave_Module; leave_FunctionDef; leave_ClassDef.
CLI: positional paths (nargs "*", default "." when empty).
Note: this module does NOT use from __future__ import annotations.

## Behavior & Invariants
- should_preserve_comment strips the text, then preserves it when it starts with any PRESERVE_PREFIXES or equals any PRESERVE_EXACT; otherwise leave_Comment returns RemovalSentinel.REMOVE.
- Docstring stripping: _strip_leading_string removes the first statement only when the body is non-empty and that statement is a SimpleStatementLine holding exactly one Expr whose value is a SimpleString. _strip_suite applies it to IndentedBlock (empty result becomes a SimpleStatementLine containing Pass) and SimpleStatementSuite (empty result becomes a bare Pass). leave_Module strips the module body's leading string; leave_FunctionDef and leave_ClassDef strip their suites.
- process_file returns exactly one of: "[ERROR] Failed to read {path}: {exc}"; "[ERROR] Failed to parse {path}: {exc}" (cst.ParserSyntaxError); "[ERROR] Transformation failed for {path}: {exc}"; "[SKIPPED] No structural modifications needed for {path}" (output identical to input); "[WARNING] Validation failed for {path} (Changes rejected): {exc}" (ast.parse of the output fails; nothing written); "[SUCCESS] Processed and stripped: {path}" (written UTF-8).
- gather_files: no inputs means all *.py under "."; otherwise file arguments count only when the suffix is .py, and directory arguments contribute their rglob *.py matches; the result is a sorted, de-duplicated list.
- main: nothing found prints "No target Python source files detected." and exits 0; otherwise prints "Queue loaded. Processing {n} target files via Parallel Pipeline..." and runs Pool(8) with one apply_async per file, printing each status string in submission order.

## Constraints
; NO from __future__ import annotations (the source omits it; keep annotations directly evaluable); stdlib argparse, ast, collections.abc, fnmatch, os, pathlib, sys, typing; third-party libcst; multiprocessing and multiprocessing.pool imported inside main.
"""

import argparse
import ast
from collections.abc import Sequence
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
from typing import Final

import libcst as cst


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


MAX_WORKERS: Final[int] = 8
PRESERVE_PREFIXES: Final[tuple[str, ...]] = ("#!", "# type:", "# fmt:")
PRESERVE_EXACT: Final[frozenset[str]] = frozenset({"# fmt: skip", "# fmt: on", "# fmt: off"})


def should_preserve_comment(comment_text: str) -> bool:
    stripped: str = comment_text.strip()
    return stripped.startswith(PRESERVE_PREFIXES) or stripped in PRESERVE_EXACT


class StripTransformer(cst.CSTTransformer):
    def leave_Comment(
        self, original_node: cst.Comment, updated_node: cst.Comment
    ) -> cst.BaseLeaf | cst.RemovalSentinel:
        if should_preserve_comment(updated_node.value):
            return updated_node
        return cst.RemovalSentinel.REMOVE

    @staticmethod
    def _strip_leading_string(body: Sequence[cst.BaseStatement]) -> tuple[cst.BaseStatement, ...]:
        if not body:
            return tuple(body)

        first: cst.BaseStatement = body[0]
        if (
            isinstance(first, cst.SimpleStatementLine)
            and len(first.body) == 1
            and isinstance(first.body[0], cst.Expr)
            and isinstance(first.body[0].value, cst.SimpleString)
        ):
            return tuple(body[1:])

        return tuple(body)

    def _strip_suite(self, suite: cst.BaseSuite) -> cst.BaseSuite:
        if isinstance(suite, cst.IndentedBlock):
            new_body: tuple[cst.BaseStatement, ...] = self._strip_leading_string(suite.body)
            if not new_body:
                new_body = (cst.SimpleStatementLine(body=[cst.Pass()]),)
            return suite.with_changes(body=new_body)

        if isinstance(suite, cst.SimpleStatementSuite):
            new_body: tuple[cst.BaseStatement, ...] = self._strip_leading_string(suite.body)
            if not new_body:
                new_body = (cst.Pass(),)
            return suite.with_changes(body=new_body)

        return suite

    def leave_Module(self, original_node: cst.Module, updated_node: cst.Module) -> cst.Module:
        new_body: tuple[cst.BaseStatement, ...] = self._strip_leading_string(updated_node.body)
        return updated_node.with_changes(body=new_body)

    def leave_FunctionDef(self, original_node: cst.FunctionDef, updated_node: cst.FunctionDef) -> cst.FunctionDef:
        return updated_node.with_changes(body=self._strip_suite(updated_node.body))

    def leave_ClassDef(self, original_node: cst.ClassDef, updated_node: cst.ClassDef) -> cst.ClassDef:
        return updated_node.with_changes(body=self._strip_suite(updated_node.body))


def process_file(file_path: Path) -> str:
    try:
        source: str = file_path.read_text(encoding="utf-8")
    except Exception as exc:
        return f"[ERROR] Failed to read {file_path}: {exc}"

    try:
        module: cst.Module = cst.parse_module(source)
    except cst.ParserSyntaxError as exc:
        return f"[ERROR] Failed to parse {file_path}: {exc}"

    try:
        transformer: StripTransformer = StripTransformer()
        new_module: cst.Module = module.visit(transformer)
    except Exception as exc:
        return f"[ERROR] Transformation failed for {file_path}: {exc}"

    final_code: str = new_module.code
    if final_code == source:
        return f"[SKIPPED] No structural modifications needed for {file_path}"

    try:
        ast.parse(final_code, filename=str(file_path))
    except SyntaxError as exc:
        return f"[WARNING] Validation failed for {file_path} (Changes rejected): {exc}"

    try:
        file_path.write_text(final_code, encoding="utf-8")
        return f"[SUCCESS] Processed and stripped: {file_path}"
    except Exception as exc:
        return f"[ERROR] Failed to save updates to {file_path}: {exc}"


def gather_files(inputs: list[str]) -> list[Path]:
    files: set[Path] = set()

    if not inputs:
        files.update(rglob(Path("."), "*.py"))
        return sorted(files)

    for item in inputs:
        p: Path = Path(item)
        if p.is_file() and p.suffix == ".py":
            files.add(p)
        elif p.is_dir():
            files.update(rglob(p, "*.py"))

    return sorted(files)


def main() -> None:
    from multiprocessing import Pool
    from multiprocessing.pool import AsyncResult

    parser = argparse.ArgumentParser(description="Strip comments and docstrings using libcst safely.")
    parser.add_argument("paths", nargs="*", help="Target files or directories to process. Defaults to '.' if empty.")
    args: argparse.Namespace = parser.parse_args()

    targets: list[Path] = gather_files(args.paths)
    if not targets:
        print("No target Python source files detected.")
        sys.exit(0)

    print(f"Queue loaded. Processing {len(targets)} target files via Parallel Pipeline...")

    with Pool(processes=MAX_WORKERS) as pool:
        async_results: list[AsyncResult[str]] = [pool.apply_async(process_file, (target,)) for target in targets]
        for async_res in async_results:
            result_string: str = async_res.get()
            print(result_string)


if __name__ == "__main__":
    raise SystemExit(main())
