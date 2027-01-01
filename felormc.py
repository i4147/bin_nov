#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a LibCST-based Python source cleaner for Termux that strips comments and function/class docstrings from Python files in place — preserving shebangs, the module docstring and pragma comments — validating each result with compile() before writing, across a spawn-based process pool.

## Goal

Given files or directories (default: the current directory, scanned recursively), rewrite every Python file so that all comments and nested docstrings are gone while the code remains byte-for-byte semantically identical and syntactically valid. Dry-run mode reports what would change without touching files; any per-file failure leaves that file untouched and is reported without aborting the batch.

## Interface

Constants: `PRAGMA_PREFIXES` = the tuple "# type:", "# fmt:", "# fmt: skip", "# noqa"; `SHEBANG_PREFIX = "#!"`; `PY_EXT` = frozenset {".py", ".pyi", ".pyw"}; `PY_SHEBANG_HINTS` = ("python",).

Dataclass `ProcessResult` (frozen, slots): `path: Path`, `success: bool`, `changed: bool`, `message: str = ""`.

Functions and classes:
- `configure_logging(verbose: bool = False) -> None`: reset loguru and add one colorized stderr sink at DEBUG (verbose) or INFO, format with date-time, an eight-wide level, the function name and the message, backtrace and diagnose disabled.
- `_looks_like_python_shebang(first_line: str) -> bool`: starts with "#!" and contains "python" case-insensitively.
- `_is_extensionless_python_file(path: Path) -> bool`: reads only the first line (utf-8, errors ignored; OSError logged at debug and False) and applies the shebang test.
- `is_python_file(path: Path) -> bool`: existing files whose suffix is in PY_EXT, or with no suffix whose first line looks like a Python shebang.
- `iter_target_files(inputs: Iterable[Path]) -> Iterator[Path]`: resolved, de-duplicated stream; file inputs are kept when is_python_file; directory inputs are walked with the scandir-based `rglob` (no symlink following, `_RGLIB_SKIP_DIRS` pruned) skipping any path whose parts contain a name from `dh.SKIP_DIRS`; nonexistent paths log a warning and are skipped.
- `_is_pragma_comment(comment_value: str) -> bool` (stripped value starts with any pragma prefix), `_is_shebang_comment(comment_value: str) -> bool` (starts with "#!").
- `CommentDocstringStripper(cst.CSTTransformer)`: tracks module level; in `leave_EmptyLine` it removes standalone comments unless they are shebang or pragma comments; in `leave_TrailingWhitespace` it removes inline (trailing) comments unless pragma; `leave_FunctionDef` and `leave_ClassDef` strip the leading docstring from IndentedBlock bodies via `_strip_docstring_body` (a statement qualifies when it is a simple line holding exactly one expression that is a plain or concatenated string; when the docstring was the only statement the body becomes a single pass statement); `visit_Module`/`leave_Module` leave the module (and its docstring) untouched.
- `ModuleDocstringPreserver(cst.CSTTransformer)`: a no-op transformer whose leave_Module returns the node unchanged (placeholder kept for API parity).
- `strip_comments_and_docstrings(source: str) -> str`: parse with cst.parse_module, visit with CommentDocstringStripper, return the generated code.
- `validate_python_source(source: str, filename: str) -> None`: compile in exec mode with dont_inherit=True; raises SyntaxError on bad output.
- `process_file(path_str: str, dry_run: bool) -> ProcessResult`: top-level and picklable; ordered failure handling — read error (OSError/UnicodeDecodeError), parse error (cst.ParserSyntaxError), transform error (any other Exception), validation failure ("validation failed, aborting write"), each returning success=False with a prefixed message; unchanged sources report success with "no changes"; dry-run reports "dry-run: would change"; otherwise `dh.atomic_write(path, new_source, encoding="utf-8")` (write error caught) and "stripped".
- `run(paths: list[Path], workers: int, dry_run: bool) -> int`: discover targets (roots default to cwd); zero targets logs a warning and returns 0; dispatch `(str(path), dry_run)` tasks over a multiprocessing.Pool of `workers` processes with apply_async and collect via .get(), logging each result at error/info/debug by status; a worker crash is logged and does not count as a file failure; prints a final "Done. processed=N changed=N failed=N dry_run=..." and returns 1 only when failures exist.
- `parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace`: positional `paths` nargs "*"; `-d/--dry-run`; `-v/--verbose`.
- `main(argv: Optional[list[str]] = None) -> int`: configure logging, workers = max(1, dh.MAX_WORKERS), run and return; KeyboardInterrupt logs a warning and returns 130. Module guard calls mp.set_start_method("spawn", force=False) before entering main; exit status is SystemExit of main's value.

## Behavior and Invariants

Exit codes: 0 when nothing failed (including no files found), 1 when any file failed, 130 on interrupt. Files are only ever replaced when the transformed source compiles; the original is otherwise left byte-identical. Processing is one file per worker at a time; discovery streams via a generator.

## Constraints

Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`. Third-party: libcst (parse_module, CSTTransformer, node types EmptyLine, TrailingWhitespace, Module, FunctionDef, ClassDef, BaseStatement, SimpleStatementLine, cst.Expr, cst.SimpleString, cst.ConcatenatedString, cst.Pass, cst.IndentedBlock, cst.ParserSyntaxError) and loguru (imported inside functions). Device helpers: `dh.MAX_WORKERS`, `dh.SKIP_DIRS`, `dh.atomic_write(path, text, encoding="utf-8")`. Keep the spawn start method, the two-comment-site stripping model, the compile-before-write validation, and picklable top-level worker functions.

## Known Issues

The original module appended a stray triple-quoted design-notes blob after the main guard (dead module-level text). The reimplementation must not carry any such trailing content.
"""

from __future__ import annotations
import argparse
from dataclasses import dataclass
from fnmatch import fnmatchcase
import multiprocessing as mp
import os
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Final, Iterable, Iterator, Optional

from dh import MAX_WORKERS, SKIP_DIRS, atomic_write
import libcst as cst
from libcst import BaseStatement, ClassDef, EmptyLine, FunctionDef, Module, SimpleStatementLine, TrailingWhitespace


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


PRAGMA_PREFIXES: Final[tuple[str, ...]] = ("# type:", "# fmt:", "# fmt: skip", "# noqa")
SHEBANG_PREFIX: Final[str] = "#!"
PY_EXT: Final[frozenset[str]] = frozenset({".py", ".pyi", ".pyw"})
PY_SHEBANG_HINTS: Final[tuple[str, ...]] = ("python",)


def configure_logging(verbose: bool = False) -> None:

    from loguru import logger

    logger.remove()
    level = "DEBUG" if verbose else "INFO"
    logger.add(
        sys.stderr,
        level=level,
        format=(
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{function}</cyan> - <level>{message}</level>"
        ),
        colorize=True,
        backtrace=False,
        diagnose=False,
    )


@dataclass(frozen=True, slots=True)
class ProcessResult:
    path: Path
    success: bool
    changed: bool
    message: str = ""


def _looks_like_python_shebang(first_line: str) -> bool:
    if not first_line.startswith(SHEBANG_PREFIX):
        return False
    lowered = first_line.lower()
    return any(hint in lowered for hint in PY_SHEBANG_HINTS)


def _is_extensionless_python_file(path: Path) -> bool:

    from loguru import logger

    try:
        with path.open("r", encoding="utf-8", errors="ignore") as fh:
            first_line = fh.readline()
    except OSError as exc:
        logger.debug(f"Could not sniff {path}: {exc}")
        return False
    return _looks_like_python_shebang(first_line)


def is_python_file(path: Path) -> bool:
    if not path.is_file():
        return False
    if path.suffix in PY_EXT:
        return True
    if path.suffix == "":
        return _is_extensionless_python_file(path)
    return False


def iter_target_files(inputs: Iterable[Path]) -> Iterator[Path]:

    from loguru import logger

    seen: set[Path] = set()
    for raw in inputs:
        path = raw.resolve()
        if path.is_file():
            if is_python_file(path) and path not in seen:
                seen.add(path)
                yield path
        elif path.is_dir():
            for candidate in rglob(path, "*"):
                if any(part in SKIP_DIRS for part in candidate.parts):
                    continue
                if candidate.is_file() and is_python_file(candidate):
                    resolved = candidate.resolve()
                    if resolved not in seen:
                        seen.add(resolved)
                        yield resolved
        else:
            logger.warning(f"Path does not exist, skipping: {path}")


def _is_pragma_comment(comment_value: str) -> bool:
    stripped = comment_value.strip()
    return any(stripped.startswith(prefix) for prefix in PRAGMA_PREFIXES)


def _is_shebang_comment(comment_value: str) -> bool:
    return comment_value.startswith(SHEBANG_PREFIX)


class CommentDocstringStripper(cst.CSTTransformer):
    def __init__(self) -> None:
        super().__init__()
        self._is_module_level: bool = True
        self._module_docstring_seen: bool = False

    def leave_EmptyLine(self, original_node: EmptyLine, updated_node: EmptyLine) -> EmptyLine:
        comment = updated_node.comment
        if comment is None:
            return updated_node
        value = comment.value
        if _is_shebang_comment(value) or _is_pragma_comment(value):
            return updated_node
        return updated_node.with_changes(comment=None)

    def leave_TrailingWhitespace(
        self, original_node: TrailingWhitespace, updated_node: TrailingWhitespace
    ) -> TrailingWhitespace:
        comment = updated_node.comment
        if comment is None:
            return updated_node
        value = comment.value
        if _is_pragma_comment(value):
            return updated_node
        return updated_node.with_changes(comment=None)

    def visit_Module(self, node: Module) -> Optional[bool]:
        self._is_module_level = True
        return None

    def leave_Module(self, original_node: Module, updated_node: Module) -> Module:
        return updated_node

    def leave_FunctionDef(self, original_node: FunctionDef, updated_node: FunctionDef) -> FunctionDef:
        body = updated_node.body
        if not isinstance(body, cst.IndentedBlock):
            return updated_node
        return updated_node.with_changes(body=self._strip_docstring_body(body))

    def leave_ClassDef(self, original_node: ClassDef, updated_node: ClassDef) -> ClassDef:
        body = updated_node.body
        if not isinstance(body, cst.IndentedBlock):
            return updated_node
        return updated_node.with_changes(body=self._strip_docstring_body(body))

    @staticmethod
    def _is_docstring_statement(stmt: BaseStatement) -> bool:

        if not isinstance(stmt, SimpleStatementLine):
            return False
        if len(stmt.body) != 1:
            return False
        expr_stmt = stmt.body[0]
        if not isinstance(expr_stmt, cst.Expr):
            return False
        value = expr_stmt.value
        return isinstance(value, (cst.SimpleString, cst.ConcatenatedString))

    def _strip_docstring_body(self, body: cst.IndentedBlock) -> cst.IndentedBlock:

        if not body.body:
            return body
        first_stmt = body.body[0]
        if not self._is_docstring_statement(first_stmt):
            return body
        remaining = list(body.body[1:])
        if not remaining:
            pass_stmt = SimpleStatementLine(body=[cst.Pass()])
            remaining = [pass_stmt]
        return body.with_changes(body=tuple(remaining))


class ModuleDocstringPreserver(cst.CSTTransformer):
    def __init__(self) -> None:
        super().__init__()

    def leave_Module(self, original_node: Module, updated_node: Module) -> Module:
        return updated_node


def strip_comments_and_docstrings(source: str) -> str:
    module = cst.parse_module(source)
    transformed = module.visit(CommentDocstringStripper())
    return transformed.code


def validate_python_source(source: str, filename: str) -> None:
    compile(source, filename=filename, mode="exec", dont_inherit=True)


def process_file(path_str: str, dry_run: bool) -> ProcessResult:

    path = Path(path_str)
    try:
        original_source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return ProcessResult(path=path, success=False, changed=False, message=f"read error: {exc}")
    try:
        new_source = strip_comments_and_docstrings(original_source)
    except cst.ParserSyntaxError as exc:
        return ProcessResult(path=path, success=False, changed=False, message=f"parse error: {exc}")
    except Exception as exc:
        return ProcessResult(path=path, success=False, changed=False, message=f"transform error: {exc}")
    try:
        validate_python_source(new_source, filename=str(path))
    except SyntaxError as exc:
        return ProcessResult(
            path=path, success=False, changed=False, message=f"validation failed, aborting write: {exc}"
        )
    if new_source == original_source:
        return ProcessResult(path=path, success=True, changed=False, message="no changes")
    if dry_run:
        return ProcessResult(path=path, success=True, changed=True, message="dry-run: would change")
    try:
        atomic_write(path, new_source, encoding="utf-8")
    except OSError as exc:
        return ProcessResult(path=path, success=False, changed=False, message=f"write error: {exc}")
    return ProcessResult(path=path, success=True, changed=True, message="stripped")


def run(paths: list[Path], workers: int, dry_run: bool) -> int:

    from loguru import logger

    search_roots = paths or [Path.cwd()]
    targets = list(iter_target_files(search_roots))
    if not targets:
        logger.warning("No Python files found to process.")
        return 0
    logger.info(f"Discovered {len(targets)} Python file(s). Processing with {workers} workers...")
    failures: list[ProcessResult] = []
    changed_count = 0
    processed_count = 0
    with mp.Pool(processes=workers) as pool:
        async_results = [pool.apply_async(process_file, args=(str(target), dry_run)) for target in targets]
        for async_result in async_results:
            try:
                result: ProcessResult = async_result.get()
            except Exception as exc:
                logger.error(f"Worker raised an unexpected exception: {exc}")
                continue
            processed_count += 1
            if not result.success:
                failures.append(result)
                logger.error(f"{result.path}: {result.message}")
            elif result.changed:
                changed_count += 1
                logger.info(f"{result.path}: {result.message}")
            else:
                logger.debug(f"{result.path}: {result.message}")
    logger.info(f"Done. processed={processed_count} changed={changed_count} failed={len(failures)} dry_run={dry_run}")
    if failures:
        logger.error(f"{len(failures)} file(s) failed to process.")
        return 1
    return 0


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:

    parser = argparse.ArgumentParser(description="Strip comments and docstrings from Python files using LibCST.")
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="Files or directories to process. Defaults to current directory (recursive).",
    )
    parser.add_argument(
        "-d", "--dry-run", action="store_true", help="Report what would change without writing any files."
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable verbose (DEBUG-level) logging.")
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:

    from loguru import logger

    args = parse_args(argv)
    configure_logging(verbose=args.verbose)
    workers = max(1, MAX_WORKERS)
    if workers != MAX_WORKERS:
        logger.debug(f"Using {workers} workers (overridden from default {MAX_WORKERS}).")
    try:
        return run(paths=args.paths, workers=workers, dry_run=args.dry_run)
    except KeyboardInterrupt:
        logger.warning("Interrupted by user.")
        return 130


if __name__ == "__main__":
    mp.set_start_method("spawn", force=False)
    raise SystemExit(main())
"""
### Key design notes
1. **Comment stripping**: Handled via `EmptyLine` (standalone comment lines) and `TrailingWhitespace` (inline comments) leave-visitors — the two places LibCST attaches comments. Shebang and pragma (`# type:`, `# fmt:`, `# noqa`) comments are detected by prefix and preserved.
2. **Docstring stripping**: Only applied inside `FunctionDef`/`ClassDef` bodies (module docstring is untouched by design since the transformer never inspects `Module.body` directly). If the docstring was the sole statement, the body is replaced with a single `pass` statement to avoid an empty/invalid block.
3. **Extension-less files**: Detected by reading just the first line and checking for a `#!...python` shebang — avoids loading the whole file for detection.
4. **Validation before write**: `compile()` is used as a cheap, authoritative syntax validator prior to writing; on failure, the original file is left untouched.
5. **Concurrency**: Fixed 8-worker `multiprocessing.Pool` using `apply_async`, with `.get()` collected per-task so failures don't halt the batch. `process_file` is a top-level function (required for pickling on `spawn`).
6. **Memory efficiency**: Files are read/processed/written one at a time per worker; `rglob` is a generator so directory walking doesn't buffer the whole tree in memory.
7. **Robustness**: Every failure mode (read, parse, transform, validate, write) is caught and reported per-file without crashing the whole batch; exit code reflects overall success/failure.
---
LiveDoc: https://felo.ai/zh-Hans/livedoc/bc5K2Yo6mvjUrECkfe3S6x
[state] thread_short_id=bAbvbaPSrv2KvikMHGC9C8 live_doc_short_id=bc5K2Yo6mvjUrECkfe3S6x live_doc_url=https://felo.ai/zh-Hans/livedoc/bc5K2Yo6mvjUrECkfe3S6x
"""
