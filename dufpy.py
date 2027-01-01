#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a parallel duplicate-Python-file finder that compares normalized AST digests, reports duplicate groups, and can delete extras keeping the first path of each group.

## Goal

A Termux CLI that scans directories for .py files whose normalized ASTs are identical once docstrings, annotations, type comments, and type parameters are stripped, prints the groups, and optionally removes the surplus files. Process-spawn overhead is avoided on-device for small scans.

## Interface

Type aliases: ProcessResult = tuple[str, str | None, str | None] (path, digest, error); ProcessingFailure = tuple[str, str] (path, error).
Dataclass (slots=True) DuplicateGroup: digest: str; paths: list[Path].
Class SourceNormalizer(ast.NodeTransformer) exposing visit_Module, visit_FunctionDef, visit_AsyncFunctionDef, visit_ClassDef, visit_arg, visit_Assign, visit_AnnAssign, visit_For, visit_AsyncFor, visit_With, visit_AsyncWith, visit_TypeAlias and staticmethod _without_docstring(body: list[ast.stmt]) -> list[ast.stmt].
Functions:
- normalize_file(path: Path) -> str
- process_file(path_text: str) -> ProcessResult
- _iter_results(paths: list[Path], workers: int) -> Iterable[ProcessResult]
- process_files(paths: list[Path], workers: int | None, show_progress: bool) -> list[ProcessResult]
- identify_duplicates(results: list[ProcessResult]) -> tuple[list[DuplicateGroup], list[ProcessingFailure]]
- _parse_args(argv: list[str] | None = None) -> argparse.Namespace
- _print_failures(failures: list[ProcessingFailure]) -> None
- _report_duplicates(groups: list[DuplicateGroup], remove: bool) -> None
- main(argv: list[str] | None = None) -> int

Constants: _HAS_TYPE_PARAMS = sys.version_info >= (3, 12); _PARALLEL_THRESHOLD = 32.
CLI: roots, nargs="*", type=Path, default [Path()] (directories to scan); -r/--remove store_true (remove duplicate files, keeping the first path in each group); -n/--no-progress (dest progress, store_false, default True). Exit 0 normally; 2 when a root is not a directory.

dh usage: MAX_WORKERS (int, default worker count, passed as the workers argument from main); cprint(text, color=...) colored console print (colors used: green, cyan, yellow); get_pyfiles(root) yields the .py file paths under root recursively.

## Behavior & Invariants

Normalization removes: module, function, async-function, and class docstrings; function return annotations; argument annotations; every type_comment attribute; type_params on Python 3.12+; module type_ignores; AnnAssign nodes without a value are deleted, AnnAssign with a value becomes a plain Assign; TypeAlias nodes are deleted. normalize_file reads bytes (ast.parse handles BOM and PEP 263 cookies in C), parses with type_comments=False, normalizes, and returns ast.dump(annotate_fields=False, include_attributes=False); a non-Module result raises TypeError with a per-file message. process_file hashes the dump with xxhash xxh64 over its UTF-8 bytes; any exception is returned in the error slot as "ExcType: message", never raised.

Execution model: worker count is max(1, min(total, workers if given else cpu_count())); run sequentially when workers is 1 or total is below the 32-file threshold, otherwise ProcessPoolExecutor.map with chunksize = max(1, min(64, total // (workers * 4))). With the progress bar (rich Progress: spinner, description, bar, M-of-N, ETA; refresh_per_second=4, transient=True) completion advances in batches of max(1, min(16, total // 100)); without rich, fall back to a periodic "Scanning: {i}/{total}" line on stderr (carriage-return updated, final newline).

identify_duplicates: bucket results by digest; buckets with two or more paths are re-verified by exact normalized dump (files re-parsed), so digest collisions never create false groups; re-parse failures become failures. Groups are sorted by str of their first path; paths inside a group are sorted by str; failures are sorted by path string.

Reporting: failures print "Skipped {path}: {error}" on stderr. No groups -> green "No duplicate files found."; each group prints cyan "Duplicate group {index}" and yellow "  - {path}" lines; without -r a cyan hint to re-run with -r. With -r the first path of each group is kept, the rest are unlinked (OSError -> stderr "Failed to remove {duplicate}: {error}"), then cyan "{deleted} duplicate files removed." or green "No duplicate files were removed."

main: roots are expanduser().resolve(); a non-directory root prints "Not a directory: {root}" to stderr and returns 2. Files from get_pyfiles across all roots form a sorted set of resolved paths; none -> green "No Python files found.", return 0.

## Constraints

; from __future__ import annotations. Stdlib: argparse, ast, collections.defaultdict, collections.abc, dataclasses, os, pathlib, sys, typing (TypeAlias, TYPE_CHECKING); concurrent.futures imported lazily. Pinned third parties: xxhash (xxh64_hexdigest), rich (progress columns only), plus dh as above. Keep the 32-file sequential threshold and worker count never exceeding file count (Termux process-spawn cost).

## Known Issues

The original wrapped a bare pass in try/except ImportError and imported rich outside any handler, so the no-rich fallback was unreachable. Implement the import so a missing rich degrades to the stderr counter instead of crashing.
"""

from __future__ import annotations
import argparse
import ast
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
import os
from pathlib import Path
import sys
from typing import TYPE_CHECKING, TypeAlias

from dh import MAX_WORKERS, cprint, get_pyfiles


ProcessResult: TypeAlias = tuple[str, str | None, str | None]
ProcessingFailure: TypeAlias = tuple[str, str]

_HAS_TYPE_PARAMS: bool = sys.version_info >= (3, 12)
# Avoid process-spawn overhead on Termux for small file counts.
_PARALLEL_THRESHOLD: int = 32


@dataclass(slots=True)
class DuplicateGroup:
    digest: str
    paths: list[Path]


class SourceNormalizer(ast.NodeTransformer):
    @staticmethod
    def _without_docstring(body: list[ast.stmt]) -> list[ast.stmt]:
        if (
            body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            return body[1:]
        return body

    def visit_Module(self, node: ast.Module) -> ast.Module:
        self.generic_visit(node)
        node.body = self._without_docstring(node.body)
        node.type_ignores.clear()
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.FunctionDef:
        node.returns = None
        node.type_comment = None
        if _HAS_TYPE_PARAMS:
            node.type_params = []
        self.generic_visit(node)
        node.body = self._without_docstring(node.body)
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AsyncFunctionDef:
        node.returns = None
        node.type_comment = None
        if _HAS_TYPE_PARAMS:
            node.type_params = []
        self.generic_visit(node)
        node.body = self._without_docstring(node.body)
        return node

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.ClassDef:
        if _HAS_TYPE_PARAMS:
            node.type_params = []
        self.generic_visit(node)
        node.body = self._without_docstring(node.body)
        return node

    def visit_arg(self, node: ast.arg) -> ast.arg:
        node.annotation = None
        node.type_comment = None
        return node

    def visit_Assign(self, node: ast.Assign) -> ast.Assign:
        node.type_comment = None
        self.generic_visit(node)
        return node

    def visit_AnnAssign(self, node: ast.AnnAssign) -> ast.AST | None:
        if node.value is None:
            return None
        target = self.visit(node.target)
        value = self.visit(node.value)
        if target is None or value is None:
            return None
        return ast.Assign(targets=[target], value=value, type_comment=None)

    def visit_For(self, node: ast.For) -> ast.For:
        node.type_comment = None
        self.generic_visit(node)
        return node

    def visit_AsyncFor(self, node: ast.AsyncFor) -> ast.AsyncFor:
        node.type_comment = None
        self.generic_visit(node)
        return node

    def visit_With(self, node: ast.With) -> ast.With:
        node.type_comment = None
        self.generic_visit(node)
        return node

    def visit_AsyncWith(self, node: ast.AsyncWith) -> ast.AsyncWith:
        node.type_comment = None
        self.generic_visit(node)
        return node

    def visit_TypeAlias(self, node: ast.AST) -> None:
        return None


def normalize_file(path: Path) -> str:
    # ast.parse handles PEP 263 encoding cookies & BOM in C when given bytes,
    # avoiding the slower Python-level tokenize.open().
    source = path.read_bytes()
    tree = ast.parse(source, filename=str(path), mode="exec", type_comments=False)
    normalized_tree = SourceNormalizer().visit(tree)
    if not isinstance(normalized_tree, ast.Module):
        msg = f"Expected a module AST for {path}"
        raise TypeError(msg)
    return ast.dump(normalized_tree, annotate_fields=False, include_attributes=False)


def process_file(path_text: str) -> ProcessResult:
    from xxhash import xxh64_hexdigest

    try:
        normalized = normalize_file(Path(path_text))
        digest = xxh64_hexdigest(normalized.encode("utf-8"))
        return path_text, digest, None
    except Exception as error:
        return path_text, None, f"{type(error).__name__}: {error}"


def _iter_results(paths: list[Path], workers: int) -> Iterable[ProcessResult]:
    from concurrent.futures import ProcessPoolExecutor

    total = len(paths)
    path_strs = [str(p) for p in paths]

    if workers == 1 or total < _PARALLEL_THRESHOLD:
        for path_str in path_strs:
            yield process_file(path_str)
        return

    chunksize = max(1, min(64, total // (workers * 4)))
    with ProcessPoolExecutor(max_workers=workers) as executor:
        yield from executor.map(process_file, path_strs, chunksize=chunksize)


def process_files(paths: list[Path], workers: int | None, show_progress: bool) -> list[ProcessResult]:
    from rich.progress import BarColumn, MofNCompleteColumn, Progress, SpinnerColumn, TextColumn, TimeRemainingColumn

    total = len(paths)
    if total == 0:
        return []

    available_workers = os.cpu_count() or 1
    worker_count = max(1, min(total, workers if workers is not None else available_workers))

    if not show_progress:
        return list(_iter_results(paths, worker_count))

    try:
        pass
    except ImportError:
        results: list[ProcessResult] = []
        step = max(1, total // 100)
        for i, res in enumerate(_iter_results(paths, worker_count), start=1):
            results.append(res)
            if i % step == 0 or i == total:
                print(f"\rScanning: {i}/{total}", end="", file=sys.stderr, flush=True)
        print(file=sys.stderr)
        return results

    results = []
    # Lower refresh rate + transient bar keeps Termux rendering fast and clean.
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(bar_width=None),
        MofNCompleteColumn(),
        TimeRemainingColumn(),
        refresh_per_second=4,
        transient=True,
    ) as progress:
        task_id = progress.add_task("Scanning", total=total)
        batch = 0
        batch_size = max(1, min(16, total // 100))
        for res in _iter_results(paths, worker_count):
            results.append(res)
            batch += 1
            if batch >= batch_size:
                progress.advance(task_id, batch)
                batch = 0
        if batch:
            progress.advance(task_id, batch)

    return results


def identify_duplicates(results: list[ProcessResult]) -> tuple[list[DuplicateGroup], list[ProcessingFailure]]:
    candidates: dict[str, list[Path]] = defaultdict(list)
    failures: list[ProcessingFailure] = []
    for path_text, digest, error in results:
        if error is not None:
            failures.append((path_text, error))
        elif digest is not None:
            candidates[digest].append(Path(path_text))

    duplicate_groups: list[DuplicateGroup] = []
    for digest, paths in sorted(candidates.items()):
        if len(paths) < 2:
            continue
        exact_matches: dict[str, list[Path]] = defaultdict(list)
        for path in sorted(paths, key=str):
            try:
                exact_matches[normalize_file(path)].append(path)
            except Exception as error:
                failures.append((str(path), f"{type(error).__name__}: {error}"))
        for matched_paths in exact_matches.values():
            if len(matched_paths) > 1:
                duplicate_groups.append(DuplicateGroup(digest, sorted(matched_paths, key=str)))

    duplicate_groups.sort(key=lambda group: str(group.paths[0]))
    failures.sort(key=lambda failure: failure[0])
    return duplicate_groups, failures


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Find Python files with identical normalized ASTs.")
    parser.add_argument(
        "roots", nargs="*", type=Path, default=[Path()], help="directories to scan (default: current directory)"
    )
    parser.add_argument(
        "-r", "--remove", action="store_true", help="remove duplicate files, keeping the first path in each group"
    )
    parser.add_argument(
        "-n", "--no-progress", dest="progress", action="store_false", default=True, help="disable the progress bar"
    )
    return parser.parse_args(argv)


def _print_failures(failures: list[ProcessingFailure]) -> None:
    for path, error in failures:
        print(f"Skipped {path}: {error}", file=sys.stderr)


def _report_duplicates(groups: list[DuplicateGroup], remove: bool) -> None:

    if not groups:
        cprint("No duplicate files found.", color="green")
        return
    for index, group in enumerate(groups, start=1):
        cprint(f"Duplicate group {index}", color="cyan")
        for path in group.paths:
            cprint(f"  - {path}", color="yellow")
    if not remove:
        cprint("Re-run with -r to remove duplicates.", color="cyan")
        return
    deleted = 0
    for group in groups:
        keeper = group.paths[0]
        for duplicate in group.paths[1:]:
            try:
                duplicate.unlink()
                print(f"{duplicate} removed; kept {keeper}")
                deleted += 1
            except OSError as error:
                print(f"Failed to remove {duplicate}: {error}", file=sys.stderr)
    if deleted:
        cprint(f"{deleted} duplicate files removed.", color="cyan")
    else:
        cprint("No duplicate files were removed.", color="green")


def main(argv: list[str] | None = None) -> int:

    args = _parse_args(argv)
    roots: list[Path] = []
    for raw_root in args.roots:
        root = raw_root.expanduser().resolve()
        if not root.is_dir():
            print(f"Not a directory: {root}", file=sys.stderr)
            return 2
        roots.append(root)

    file_set: set[Path] = set()
    for root in roots:
        for path in get_pyfiles(root):
            file_set.add(Path(path).resolve())
    files = sorted(file_set, key=str)
    if not files:
        cprint("No Python files found.", color="green")
        return 0

    results = process_files(files, MAX_WORKERS, args.progress)
    duplicate_groups, failures = identify_duplicates(results)
    if failures:
        _print_failures(failures)

    _report_duplicates(duplicate_groups, args.remove)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
