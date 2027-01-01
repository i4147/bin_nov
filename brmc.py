#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a docstring stripper that removes docstring and bare-string-expression statements from Python files in place, always preserving a module-level docstring, with syntax validation before each write.

## Goal

Given files or directories (default: current directory, recursive), rewrite every Python file so that all bare string-expression statements (function, class, and nested docstrings, plus any standalone string literal statement) are deleted from the source text, while the module docstring at the top of the file is preserved. Only files whose cleaned source still parses are written. Termux/Android CLI; parallel processing.

## Interface

- _first_statement_is_docstring(tree: ast.Module) -> bool: true when the module body's first node is an expression statement whose value is a string constant.
- _remove_docstrings_from_source(source: str) -> tuple[str, int]: parse the source; a SyntaxError returns (source, 0) unchanged. Locate the span (start line/col through end line/col) of every expression statement whose value is a string constant, skipping the module docstring when the first statement is one. Delete the spans bottom-up: a single-line span is excised in place; a multi-line span keeps the text before the start column on its first line and after the end column on its last line, blanking the lines between. Returns the rewritten source and the number of spans removed.
- _validate_syntax(source: str) -> bool: true when ast.parse succeeds on the source.
- _collect_py_files(paths: list[Path], *, recursive: bool = True) -> list[Path]: for each target, .py files are taken directly; directories contribute "**/*.py" (recursive) or "*.py" (not). Results are resolved, deduplicated, and sorted.
- process_file(path: Path, cwd: Path) -> tuple[str, int] | None: compute the path relative to cwd (as str). Read as UTF-8; on UnicodeDecodeError retry as latin-1; other read failures yield None. Strip docstrings; if nothing changed yield None; if the stripped source no longer parses yield None (file left untouched); write back as UTF-8 (write failures yield None). Success returns (relative path, docstrings removed count).
- main() -> None: argparse, description "Strip docstrings from Python files (preserves module docstrings)."; positional targets, nargs "*", help "Files or directories to process (default: current directory, recursive).". With targets, collect files recursively from the resolved targets; without, use dh.get_pyfiles on the current directory, deduplicated and sorted. An empty selection returns silently. Dispatch process_file over a multiprocessing Pool of 8 processes with apply_async, collecting results in submission order. Print each changed file's relative path (sorted), followed by "  docstrings removed: {n}" when n > 0. Entry point: raise SystemExit(main()) under the main guard.

## Behavior & Invariants

- The module docstring is never removed; everything below it that is a bare string expression is.
- A file is written only when the rewrite both changed the text and still parses; unreadable, unchanged, invalid, or unwritable files are silently skipped (no error output).
- Span removal is purely line/column based on the original source; no re-printing or formatting of surviving code.
- Processing is parallel (8 workers); results are reported in sorted relative-path order regardless of completion order.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: argparse, ast, pathlib, multiprocessing (imported in main). Third-party: dh (get_pyfiles(directory) returning the Python files below a directory).
"""

from __future__ import annotations
import argparse
import ast
from pathlib import Path

from dh import get_pyfiles


def _first_statement_is_docstring(tree: ast.Module) -> bool:
    if not tree.body:
        return False
    node = tree.body[0]
    return (
        isinstance(node, ast.Expr)
        and isinstance(getattr(node, "value", None), ast.Constant)
        and isinstance(node.value.value, str)
    )


def _remove_docstrings_from_source(source: str) -> tuple[str, int]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source, 0
    to_remove: list[tuple[int, int, int, int]] = []
    preserve_module = _first_statement_is_docstring(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Expr):
            continue
        val = getattr(node, "value", None)
        if not isinstance(val, ast.Constant) or not isinstance(val.value, str):
            continue
        if preserve_module and tree.body and node is tree.body[0]:
            continue
        if hasattr(node, "lineno") and hasattr(node, "end_lineno"):
            to_remove.append((node.lineno, node.col_offset, node.end_lineno, node.end_col_offset))
    if not to_remove:
        return source, 0
    lines = source.splitlines(keepends=True)
    to_remove.sort(key=lambda r: (r[0], r[1]), reverse=True)
    for sline, scol, eline, ecol in to_remove:
        sidx = sline - 1
        eidx = eline - 1
        if sidx < 0 or eidx >= len(lines):
            continue
        if sidx == eidx:
            line = lines[sidx]
            lines[sidx] = line[:scol] + "" + line[ecol:]
        else:
            first = lines[sidx]
            last = lines[eidx]
            lines[sidx] = first[:scol]
            lines[eidx] = last[ecol:]
            for mid in range(sidx + 1, eidx):
                lines[mid] = ""
    new_source = "".join(lines)
    return new_source, len(to_remove)


def _validate_syntax(source: str) -> bool:
    try:
        ast.parse(source)
        return True
    except SyntaxError:
        return False


def _collect_py_files(paths: list[Path], *, recursive: bool = True) -> list[Path]:
    py_files: list[Path] = []
    for target in paths:
        if target.is_file():
            if target.suffix == ".py":
                py_files.append(target)
        elif target.is_dir():
            pattern = "**/*.py" if recursive else "*.py"
            py_files.extend(target.glob(pattern))
    return sorted({p.resolve() for p in py_files})


def process_file(path: Path, cwd: Path) -> tuple[str, int] | None:
    rel = str(path.relative_to(cwd))
    try:
        source = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        source = path.read_text(encoding="latin-1")
    except Exception:
        return None
    new_source, doc_count = _remove_docstrings_from_source(source)
    if new_source == source:
        return None
    if not _validate_syntax(new_source):
        return None
    try:
        path.write_text(new_source, encoding="utf-8")
    except Exception:
        return None
    return rel, doc_count


def main() -> None:
    import multiprocessing as mp

    parser = argparse.ArgumentParser(description="Strip docstrings from Python files (preserves module docstrings).")
    parser.add_argument(
        "targets", nargs="*", help="Files or directories to process (default: current directory, recursive)."
    )
    args = parser.parse_args()
    cwd = Path.cwd()
    if args.targets:
        targets = [Path(t).resolve() for t in args.targets]
        py_files = _collect_py_files(targets, recursive=True)
    else:
        py_files = get_pyfiles(cwd)
        py_files = sorted(set(py_files))
    if not py_files:
        return
    changed: list[tuple[str, int]] = []
    with mp.Pool(processes=8) as pool:
        async_results = [pool.apply_async(process_file, (p, cwd)) for p in py_files]
        for async_res in async_results:
            res = async_res.get()
            if res is not None:
                changed.append(res)
    for rel, doc_count in sorted(changed, key=lambda x: x[0]):
        print(rel)
        if doc_count > 0:
            print(f"  docstrings removed: {doc_count}")


if __name__ == "__main__":
    raise SystemExit(main())
