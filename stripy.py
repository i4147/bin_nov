#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux tool that recursively strips comments and docstrings from Python files in place with LibCST (formatting-preserving), keeping the code valid by inserting pass statements where bodies would become empty.

## Goal
Given Python files and/or directories on the command line, remove module/function/class docstrings and every comment while preserving all other formatting and code exactly (LibCST round-trip). If stripping a docstring would leave a function, class, or one-line suite body empty, a pass statement is inserted so the result stays valid Python. Transformed output is re-validated with both ast and libcst before writing; on any doubt the file is left untouched. Directories are scanned recursively; work is distributed over a multiprocessing pool; all reporting goes through loguru.

## Interface
Constant: WORKERS: int = 8 (pool size).

- class FileReport: dataclass with slots, fields path: Path, docstrings_removed: int = 0, comments_removed: int = 0, pass_inserted: int = 0, written: bool = False, skipped: bool = False. It is the worker return value and must be picklable.
- class StripTransformer(cst.CSTTransformer): carries a counters dict with keys "docstrings", "comments", "passes". Docstring detection: a simple-statement line consisting of exactly one Expr whose value is a SimpleString or ConcatenatedString (also matches single-element suites). Module level: drop a leading module docstring (no pass inserted at module level). FunctionDef, AsyncFunctionDef and ClassDef bodies: drop the leading docstring; for an IndentedBlock, if the body then becomes empty insert a pass statement line (counted as a pass); for a SimpleStatementSuite (one-line body) drop a leading string-expression statement and insert a Pass if the suite becomes empty. TrailingWhitespace and EmptyLine nodes: any comment is removed (counted) while whitespace is preserved. Counters accumulate docstrings removed, comments removed, passes inserted.
- process_file(path: Path) -> FileReport: read the file as UTF-8; UnicodeDecodeError logs "skip (not utf-8) {path}" and marks skipped; OSError logs "skip (read error) {path}". Parse with cst.parse_module; ParserSyntaxError logs "skip (parse error) {path}". Run the transformer; any exception is logged with logger.exception ("transformer crashed on {path}") and marks skipped so one bad file never kills the pool. If the transformed code equals the source, log debug "unchanged {path}" and return without writing. Otherwise validate the new code with ast.parse (SyntaxError: "skip (invalid output, not writing) {path}") and with cst.parse_module (ParserSyntaxError: "skip (libcst rejects output, not writing) {path}"). Write with Path.write_text UTF-8; OSError: "skip (write error) {path}". On success set written and print a one-line summary "{path} | {docstrings_removed}| {comments_removed} | {pass_inserted}" followed by one blank line (note: exactly this spacing, no space after the first pipe).
- _collect_python_files(inputs: Sequence[Path]) -> list[Path]: expanduser each input; a regular file counts only when its suffix is .py (otherwise warning "ignoring non-Python file: {path}"); a directory contributes every rglob "*.py" hit (scandir-based walker skipping symlinks and heavy dirs: .git, caches, venvs, node_modules, site-packages, dist, build, target, IDE dirs, .gradle); anything else warns "path does not exist: {path}". All collected paths are resolved absolute and deduplicated by a seen set; the final list is sorted.
- _configure_logger() -> None: loguru logger.remove() then add stderr sink, level INFO, format with green HH:mm:ss time, 8-wide level, cyan process name, then message, and enqueue=True (multiprocessing-safe logging).
- main(argv: Sequence[str] | None = None) -> int.
CLI: no argparse. Arguments are raw path strings (sys.argv[1:] unless argv is given); with no arguments the current directory is used. There are no flags.

## Behavior and Invariants
- Idempotence and safety: a file whose stripped form is unchanged is never rewritten; the output must parse under both ast and libcst or it is not written; every skip path logs the reason and keeps the original file byte-identical.
- Only comments and docstrings are removed; string literals elsewhere (e.g. default arguments, assignments) are untouched because docstring detection only matches the first statement of a module, function, class, or one-line suite.
- Parallelism: multiprocessing Pool of WORKERS processes with pool.starmap over single-element tuples and chunksize max(1, number of files divided by WORKERS times 4). Worker function is process_file (top-level, picklable).
- Exit codes: 0 when nothing was skipped (including no files at all, after warning "no Python files found in: {comma-separated inputs}"), 2 when at least one file was skipped for any reason, 130 on KeyboardInterrupt with a "interrupted by user" warning. Per-file outcomes are visible through loguru messages and the printed summary line.
- Loguru output is INFO level and above, so debug "unchanged" lines are normally hidden.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python. Include from __future__ import annotations.
- Stdlib: ast, dataclasses, fnmatch, os, pathlib, sys, typing, multiprocessing (lazy import inside main). Third-party: libcst imported at module top as cst; loguru imported lazily in process_file, _collect_python_files, _configure_logger and main.
- Keep: LibCST transform (never regex stripping), the validate-before-write double parse, the pass-insertion rules, the scandir rglob with skip table, and the pool-based parallel processing with enqueue=True logging.

## Known Issues
- The original computes aggregate totals (written, skipped, docstrings, comments, passes) after the pool but never prints or logs them; that aggregation is dead code. Intended behavior: keep the per-file report line and the exit-code contract; a summary line through the logger is optional. Do not change the exit codes.
"""

from __future__ import annotations
import ast
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
from typing import Sequence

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


WORKERS: int = 8


@dataclass(slots=True)
class FileReport:
    path: Path
    docstrings_removed: int = 0
    comments_removed: int = 0
    pass_inserted: int = 0
    written: bool = False
    skipped: bool = False


def _pass_stmt() -> cst.SimpleStatementLine:
    return cst.SimpleStatementLine(body=[cst.Pass()])


def _is_docstring_small(stmt: cst.BaseSmallStatement) -> bool:
    return isinstance(stmt, cst.Expr) and isinstance(stmt.value, (cst.SimpleString, cst.ConcatenatedString))


def _is_docstring_stmt(stmt: cst.BaseStatement) -> bool:
    return isinstance(stmt, cst.SimpleStatementLine) and len(stmt.body) == 1 and _is_docstring_small(stmt.body[0])


def _strip_first_docstring(
    stmts: Sequence[cst.BaseStatement], counters: dict[str, int], *, ensure_body: bool = False
) -> Sequence[cst.BaseStatement]:
    new = list(stmts)
    if new and _is_docstring_stmt(new[0]):
        new = new[1:]
        counters["docstrings"] += 1
    if ensure_body and not new:
        new = [_pass_stmt()]
        counters["passes"] += 1
    return new


def _strip_suite(body: cst.BaseSuite, counters: dict[str, int]) -> cst.BaseSuite:
    if isinstance(body, cst.IndentedBlock):
        new_inner = _strip_first_docstring(body.body, counters, ensure_body=True)
        return body.with_changes(body=new_inner)

    if isinstance(body, cst.SimpleStatementSuite):
        inner = list(body.body)
        if inner and _is_docstring_small(inner[0]):
            inner = inner[1:]
            counters["docstrings"] += 1
        if not inner:
            inner = [cst.Pass()]
            counters["passes"] += 1
        return body.with_changes(body=inner)

    return body


class StripTransformer(cst.CSTTransformer):
    def __init__(self) -> None:
        super().__init__()
        self.counters: dict[str, int] = {"docstrings": 0, "comments": 0, "passes": 0}

    def leave_Module(self, original_node: cst.Module, updated_node: cst.Module) -> cst.Module:
        return updated_node.with_changes(body=_strip_first_docstring(updated_node.body, self.counters))

    def _strip_callable(
        self, updated_node: cst.FunctionDef | cst.AsyncFunctionDef | cst.ClassDef
    ) -> cst.FunctionDef | cst.AsyncFunctionDef | cst.ClassDef:
        new_body = _strip_suite(updated_node.body, self.counters)
        if new_body is updated_node.body:
            return updated_node
        return updated_node.with_changes(body=new_body)

    def leave_FunctionDef(self, original_node: cst.FunctionDef, updated_node: cst.FunctionDef) -> cst.FunctionDef:
        result = self._strip_callable(updated_node)
        assert isinstance(result, cst.FunctionDef)
        return result

    def leave_AsyncFunctionDef(
        self, original_node: cst.AsyncFunctionDef, updated_node: cst.AsyncFunctionDef
    ) -> cst.AsyncFunctionDef:
        result = self._strip_callable(updated_node)
        assert isinstance(result, cst.AsyncFunctionDef)
        return result

    def leave_ClassDef(self, original_node: cst.ClassDef, updated_node: cst.ClassDef) -> cst.ClassDef:
        result = self._strip_callable(updated_node)
        assert isinstance(result, cst.ClassDef)
        return result

    def leave_TrailingWhitespace(
        self, original_node: cst.TrailingWhitespace, updated_node: cst.TrailingWhitespace
    ) -> cst.TrailingWhitespace:
        if updated_node.comment is not None:
            self.counters["comments"] += 1
            return updated_node.with_changes(comment=None)
        return updated_node

    def leave_EmptyLine(self, original_node: cst.EmptyLine, updated_node: cst.EmptyLine) -> cst.EmptyLine:
        if updated_node.comment is not None:
            self.counters["comments"] += 1
            return updated_node.with_changes(comment=None)
        return updated_node


def process_file(path: Path) -> FileReport:
    from loguru import logger

    report = FileReport(path=path)

    try:
        source = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        logger.error("skip (not utf-8) {}: {}", path, exc)
        report.skipped = True
        return report
    except OSError as exc:
        logger.error("skip (read error) {}: {}", path, exc)
        report.skipped = True
        return report

    try:
        module = cst.parse_module(source)
    except cst.ParserSyntaxError as exc:
        logger.error("skip (parse error) {}: {}", path, exc)
        report.skipped = True
        return report

    transformer = StripTransformer()
    try:
        new_module = module.visit(transformer)
    except Exception as exc:  # noqa: BLE001 - transformer must never abort the pool
        logger.exception("transformer crashed on {}: {}", path, exc)
        report.skipped = True
        return report

    report.docstrings_removed = transformer.counters["docstrings"]
    report.comments_removed = transformer.counters["comments"]
    report.pass_inserted = transformer.counters["passes"]

    new_code = new_module.code
    if new_code == source:
        logger.debug("unchanged {}", path)
        return report

    try:
        ast.parse(new_code)
    except SyntaxError as exc:
        logger.error("skip (invalid output, not writing) {}: {}", path, exc)
        report.skipped = True
        return report
    try:
        cst.parse_module(new_code)
    except cst.ParserSyntaxError as exc:
        logger.error("skip (libcst rejects output, not writing) {}: {}", path, exc)
        report.skipped = True
        return report

    try:
        path.write_text(new_code, encoding="utf-8")
    except OSError as exc:
        logger.error("skip (write error) {}: {}", path, exc)
        report.skipped = True
        return report

    report.written = True
    print(f"{path} | {report.docstrings_removed}| {report.comments_removed} | {report.pass_inserted}\n")
    return report


def _collect_python_files(inputs: Sequence[Path]) -> list[Path]:
    from loguru import logger

    seen: set[Path] = set()
    collected: list[Path] = []

    for raw in inputs:
        path = raw.expanduser()
        if path.is_file():
            if path.suffix == ".py":
                resolved = path.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    collected.append(resolved)
            else:
                logger.warning("ignoring non-Python file: {}", path)
        elif path.is_dir():
            for candidate in rglob(path, "*.py"):
                resolved = candidate.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    collected.append(resolved)
        else:
            logger.warning("path does not exist: {}", path)

    collected.sort()
    return collected


def _configure_logger() -> None:
    from loguru import logger

    logger.remove()
    logger.add(
        sys.stderr,
        level="INFO",
        format=(
            "<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{process.name}</cyan> | {message}"
        ),
        enqueue=True,
    )


def main(argv: Sequence[str] | None = None) -> int:
    import multiprocessing as mp
    from loguru import logger

    _configure_logger()

    raw_args = list(sys.argv[1:] if argv is None else argv)
    inputs = [Path(a) for a in raw_args] if raw_args else [Path(".")]

    files = _collect_python_files(inputs)
    if not files:
        logger.warning("no Python files found in: {}", ", ".join(str(p) for p in inputs))
        return 0

    chunksize = max(1, len(files) // (WORKERS * 4))

    try:
        with mp.Pool(processes=WORKERS) as pool:
            results: list[FileReport] = pool.starmap(process_file, ((f,) for f in files), chunksize=chunksize)
    except KeyboardInterrupt:
        logger.warning("interrupted by user")
        return 130

    written = sum(1 for r in results if r.written)
    skipped = sum(1 for r in results if r.skipped)
    docstrings = sum(r.docstrings_removed for r in results)
    comments = sum(r.comments_removed for r in results)
    passes = sum(r.pass_inserted for r in results)

    return 0 if skipped == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
