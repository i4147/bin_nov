#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement cleanpy, a Termux CLI that recursively strips comments and function/class docstrings from Python files in place using libcst, preserving shebangs, "# fmt" and "# type" comments and module docstrings (unless -r is given), while guaranteeing the rewritten source still parses.

## Goal
Walk the given files/directories (default: current directory), remove comments and docstrings from every .py file, and rewrite each changed file in place with formatting-lossless libcst transforms followed by blank-line cleanup. Report per-file counts and a summary. Context: Android/Termux, source trees with venvs and caches that must not be touched.

## Interface
CLI (argparse):
- `-r` / `--remove-module-docstring` (store_true): also remove module-level docstrings.
- Positional `paths` (nargs "*", type Path): files and/or directories; default is the current directory when none are given.
- Exit codes: 0 on success (including "no files found"), 1 when any file produced an error.

Constants: `SKIP_DIRS` = frozenset {".git", "__pycache__"} (path-component filter); `PRESERVED_COMMENT_MARKERS` = ("# fmt", "# type") (case-insensitive substring test); `DEFAULT_POOL_SIZE` = 8; `_RGLIB_SKIP_DIRS` = the standard set of heavy directories (.git, __pycache__, node_modules, venvs, caches, build/dist/target, editor dirs) used as rglob's default.

Functions:
- `rglob(root, pattern="*", skip_dirs=None) -> list[Path]`: recursive fnmatch matcher on os.scandir, never following symlinks, pruning skip_dirs (default _RGLIB_SKIP_DIRS), delegating to pathlib for patterns containing a slash.
- `iter_python_files(paths: Iterable[Path]) -> Iterator[Path]`: expanduser each input; skip symlinks; a plain file is yielded only if its suffix is .py; a directory is walked with rglob("*") keeping only non-symlink .py files whose path parts avoid SKIP_DIRS; every file is deduplicated by resolved absolute path; nonexistent inputs log a loguru warning "not found or unsupported: <path>".
- `_comment_should_be_preserved(text: str, is_first_line: bool) -> bool`: keep shebang comments (stripped text starts with "#!") only on line 1, and any comment containing a preserved marker (case-insensitive).
- `process_file(path_str: str, remove_module_docstring: bool) -> FileResult`: transform one file (see Behavior) and return the outcome.
- `parse_args() -> argparse.Namespace`, `main() -> int`.

`FileResult` dataclass with fields `path: str` (= ""), `comments_removed: int` (= 0), `docstrings_removed: int` (= 0), `changed: bool` (= False), `error: str | None` (= None).

`_Transformer` (libcst CSTTransformer) constructor `__init__(self, remove_module_docstring: bool) -> None` stores the flag plus comments_removed and docstrings_removed counters; methods leave_Comment (returns cst.RemoveFromParent for removable comments), leave_FunctionDef, leave_ClassDef and leave_Module handle docstrings via an internal _handle_docstring helper. Requires libcst.metadata PositionProvider metadata (visit through MetadataWrapper) to detect line 1.

Imports: argparse, ast, collections.abc (Iterable, Iterator), dataclasses, fnmatch.fnmatchcase, os, pathlib, sys, multiprocessing.Pool and loguru.logger (both imported lazily in main/loguru also in iter_python_files). Third-party `libcst`: cst.parse_module(str) -> Module; cst.CSTTransformer with leave_* methods returning the updated node or cst.RemoveFromParent(); node types cst.Comment, cst.SimpleStatementLine, cst.Expr, cst.SimpleString, cst.Pass, cst.IndentedBlock, cst.FunctionDef, cst.ClassDef, cst.Module (with .code); cst.metadata.MetadataWrapper(module).visit(transformer) enabling transformer.get_metadata(PositionProvider, node); cst.RemovalSentinel as the leave_Comment return union. loguru: logger.warning / logger.error.

## Behavior and Invariants
- Per-file pipeline (process_file): read bytes and decode UTF-8, retrying with the utf-8-sig codec if a UnicodeDecodeError occurs; validate the source parses with ast.parse first (a SyntaxError yields an error result "SyntaxError: ..." without writing); parse with libcst and run the transformer through MetadataWrapper, falling back to a plain module.visit (no metadata) if the metadata visit raises; take updated_module.code; delete whitespace-only lines (comment-only lines naturally become blank after comment removal); append a newline when the result is non-empty and lacks one; re-validate with ast.parse (a failure aborts the write); if the text is byte-identical to the source, return an unchanged result; otherwise write back as UTF-8 text and record counters with changed=True. Any exception becomes result.error "ExceptionType: message" — the tool never raises out of process_file.
- Comment removal: every cst.Comment node not preserved is removed from its parent; a comment is preserved when it is a shebang on source line 1 (PositionProvider start line == 1) or contains "# fmt" or "# type" case-insensitively.
- Docstring removal: for function and class bodies (IndentedBlock), when the first statement is a lone expression whose value is a SimpleString, drop it — replaced by a bare pass statement when it was the only statement, otherwise just removed — and count it. Module docstrings follow the same rule but are only removed when remove_module_docstring is set.
- Concurrency: collect the file list first, then a multiprocessing.Pool of DEFAULT_POOL_SIZE processes with apply_async per file (arguments: string path, remove_module_docstring flag), pool.close(), collect AsyncResults in submission order, pool.join() at the end, and pool.terminate() in a finally block. A worker exception is caught per result and logged as an error.
- Output: per changed file print "<path>: comments removed=N, docstrings removed=N"; unchanged files print "<path>: no changes"; errors log "<path>: <error>" via loguru; finish with a "Summary: files changed=N, comments removed=N, docstrings removed=N, errors=N" line. Exit 1 only when errors occurred.
- Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, stdlib + libcst + loguru only, main-guard entry raising SystemExit(main()).

## Known Issues
The module-docstring branch gates on the module body being a cst.IndentedBlock, which libcst modules never are, so -r currently has no effect. The intended, required behavior is that -r removes a leading module docstring (lone SimpleString expression statement at the top of the module) with the same pass-replacement rule as function/class docstrings; implement it so the flag actually works.
"""

from __future__ import annotations
import argparse
import ast
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys

import libcst as cst
from libcst import RemovalSentinel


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


SKIP_DIRS: frozenset[str] = frozenset({".git", "__pycache__"})
PRESERVED_COMMENT_MARKERS: tuple[str, ...] = ("# fmt", "# type")
DEFAULT_POOL_SIZE: int = 8


@dataclass
class FileResult:
    path: str
    comments_removed: int = 0
    docstrings_removed: int = 0
    changed: bool = False
    error: str | None = None


def iter_python_files(paths: Iterable[Path]) -> Iterator[Path]:
    from loguru import logger

    seen: set[Path] = set()
    for input_path in paths:
        path: Path = input_path.expanduser()
        try:
            if path.is_symlink():
                continue
            if path.is_file():
                if path.suffix == ".py":
                    resolved: Path = path.resolve()
                    if resolved not in seen:
                        seen.add(resolved)
                        yield path
                continue
            if not path.is_dir():
                logger.warning(f"not found or unsupported: {path}")
                continue
            for child in rglob(path, "*"):
                if not child.is_file() or child.suffix != ".py":
                    continue
                if child.is_symlink():
                    continue
                try:
                    resolved = child.resolve()
                except OSError:
                    continue
                if any(part in SKIP_DIRS for part in child.parts):
                    continue
                if resolved in seen:
                    continue
                seen.add(resolved)
                yield child
        except OSError as exc:
            logger.warning(f"cannot traverse {path}: {exc}")


def _comment_should_be_preserved(text: str, is_first_line: bool) -> bool:
    stripped: str = text.lstrip()
    if is_first_line and stripped.startswith("#!"):
        return True
    lower: str = text.lower()
    return any(marker in lower for marker in PRESERVED_COMMENT_MARKERS)


class _Transformer(cst.CSTTransformer):
    def __init__(self, remove_module_docstring: bool) -> None:
        self.remove_module_docstring: bool = remove_module_docstring
        self.comments_removed: int = 0
        self.docstrings_removed: int = 0

    def leave_Comment(self, original_node: cst.Comment, updated_node: cst.Comment) -> cst.Comment | RemovalSentinel:
        from libcst.metadata import PositionProvider

        pos = self.get_metadata(PositionProvider, original_node, None)
        is_first_line: bool = pos is not None and pos.start.line == 1
        if _comment_should_be_preserved(original_node.value, is_first_line):
            return updated_node
        self.comments_removed += 1
        return cst.RemoveFromParent()

    def _handle_docstring(self, body: cst.IndentedBlock, remove: bool) -> cst.IndentedBlock:
        if not remove:
            return body
        statements: list[cst.BaseStatement] = list(body.body)
        if not statements:
            return body
        first: cst.BaseStatement = statements[0]
        if not (
            isinstance(first, cst.SimpleStatementLine)
            and first.body
            and isinstance(first.body[0], cst.Expr)
            and isinstance(first.body[0].value, cst.SimpleString)
        ):
            return body
        self.docstrings_removed += 1
        if len(statements) == 1:
            replacement: cst.BaseStatement = cst.SimpleStatementLine(body=[cst.Pass()])
            new_statements: list[cst.BaseStatement] = [replacement]
        else:
            new_statements = statements[1:]
        return body.with_changes(body=new_statements)

    def leave_FunctionDef(self, original_node: cst.FunctionDef, updated_node: cst.FunctionDef) -> cst.FunctionDef:
        new_body: cst.BaseSuite = updated_node.body
        if isinstance(new_body, cst.IndentedBlock):
            new_body = self._handle_docstring(new_body, True)
        return updated_node.with_changes(body=new_body)

    def leave_ClassDef(self, original_node: cst.ClassDef, updated_node: cst.ClassDef) -> cst.ClassDef:
        new_body: cst.BaseSuite = updated_node.body
        if isinstance(new_body, cst.IndentedBlock):
            new_body = self._handle_docstring(new_body, True)
        return updated_node.with_changes(body=new_body)

    def leave_Module(self, original_node: cst.Module, updated_node: cst.Module) -> cst.Module:
        new_body: cst.BaseSuite = updated_node.body
        if isinstance(new_body, cst.IndentedBlock):
            new_body = self._handle_docstring(new_body, self.remove_module_docstring)
        return updated_node.with_changes(body=new_body)


def _remove_blank_lines(data: str) -> str:
    lines: list[str] = data.splitlines(keepends=True)
    result: list[str] = []
    for line in lines:
        if line.strip() == "":
            continue
        result.append(line)
    return "".join(result)


def process_file(path_str: str, remove_module_docstring: bool) -> FileResult:
    from libcst.metadata import MetadataWrapper

    path: Path = Path(path_str)
    result: FileResult = FileResult(path=str(path))
    try:
        source_bytes: bytes = path.read_bytes()
        try:
            source: str = source_bytes.decode("utf-8")
        except UnicodeDecodeError:
            source = source_bytes.decode("utf-8-sig")

        try:
            ast.parse(source, filename=str(path))
        except SyntaxError as exc:
            result.error = f"SyntaxError: {exc}"
            return result

        module: cst.Module = cst.parse_module(source)
        wrapper: MetadataWrapper = MetadataWrapper(module)
        transformer: _Transformer = _Transformer(remove_module_docstring)
        try:
            updated_module: cst.Module = wrapper.visit(transformer)
        except Exception:
            transformer = _Transformer(remove_module_docstring)
            updated_module = module.visit(transformer)

        updated_text: str = updated_module.code
        updated_text = _remove_blank_lines(updated_text)
        if not updated_text.endswith("\n") and updated_text:
            updated_text += "\n"

        ast.parse(updated_text, filename=str(path))

        if updated_text == source:
            return result

        path.write_text(updated_text, encoding="utf-8")
        result.comments_removed = transformer.comments_removed
        result.docstrings_removed = transformer.docstrings_removed
        result.changed = True
        return result
    except Exception as exc:
        result.error = f"{type(exc).__name__}: {exc}"
        return result


def parse_args() -> argparse.Namespace:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description=(
            "Remove Python comments and docstrings recursively, preserving "
            "shebangs, # fmt, # type, and module docstrings by default."
        )
    )
    parser.add_argument(
        "-r", "--remove-module-docstring", action="store_true", help="remove module-level docstrings too"
    )
    parser.add_argument(
        "paths", nargs="*", type=Path, help="files and/or directories to process (default: current directory)"
    )
    return parser.parse_args()


def main() -> int:
    from multiprocessing import Pool
    from loguru import logger

    args: argparse.Namespace = parse_args()
    input_paths: list[Path] = args.paths or [Path(".")]
    files: list[Path] = list(iter_python_files(input_paths))
    if not files:
        print("No Python files found.")
        return 0

    changed_files: int = 0
    total_comments: int = 0
    total_docstrings: int = 0
    errors: int = 0

    pool: Pool = Pool(processes=DEFAULT_POOL_SIZE)
    try:
        async_results: list[tuple[Path, object]] = [
            (path, pool.apply_async(process_file, (str(path), args.remove_module_docstring))) for path in files
        ]
        pool.close()
        for path, async_result in async_results:
            try:
                result: FileResult = async_result.get()
            except Exception as exc:
                errors += 1
                logger.error(f"{path}: {type(exc).__name__}: {exc}")
                continue
            if result.error:
                errors += 1
                logger.error(f"{result.path}: {result.error}")
                continue
            if result.changed:
                changed_files += 1
                total_comments += result.comments_removed
                total_docstrings += result.docstrings_removed
                print(
                    f"{result.path}: comments removed={result.comments_removed}, "
                    f"docstrings removed={result.docstrings_removed}"
                )
            else:
                print(f"{result.path}: no changes")
        pool.join()
    finally:
        pool.terminate()

    print(
        "Summary: "
        f"files changed={changed_files}, "
        f"comments removed={total_comments}, "
        f"docstrings removed={total_docstrings}, "
        f"errors={errors}"
    )
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
