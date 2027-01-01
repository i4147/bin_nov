#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a libcst-based in-place stripper that removes type annotations from Python files, validates every rewrite with compile before writing, and processes whole trees in a process pool.

## Goal
CLI that rewrites .py files (given as plain path arguments, defaulting to the current working directory), removing parameter and return annotations, PEP 695 type-parameter lists and annotated assignments, while guaranteeing that a failed transformation never corrupts the original file.

## Interface
Constants: _RGLIB_SKIP_DIRS (module skip-name set); WORKERS = 8; SKIP_DIR_NAMES = frozenset({"__pycache__"}).

- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive fnmatch walk that never follows symlinks, prunes skip_dirs names, silently ignores unreadable directories, and delegates to Path.rglob for patterns containing a slash.
- class TypeAnnotationRemover(cst.CSTTransformer): leave_Param drops any parameter annotation; leave_FunctionDef drops the return annotation and type_parameters when present; leave_ClassDef drops type_parameters; leave_AnnAssign removes annotation-only statements from the parent (cst.RemoveFromParent) and rewrites annotated assignments that have a value into a plain cst.Assign (target kept, semicolon preserved); leave_SimpleStatementLine removes lines left with empty bodies; leave_SimpleStatementSuite and leave_IndentedBlock insert a Pass statement when a body would become empty, keeping the output parseable.
- _read_source(path: Path) -> tuple[str, str]: reads bytes and detects the encoding with tokenize.detect_encoding; returns (text, encoding).
- _atomic_write(path: Path, text: str, encoding: str) -> None: writes a hidden temp file ".<name>.<pid>.tmp" in the same directory, copies the original file mode (best effort), replaces the target with os.replace, and removes the temp file if anything failed.
- process_file(path_str: str) -> tuple[str, str | None, bool]: returns (path, error message or None, changed flag). Failure buckets with prefixed messages: read failed (OSError, SyntaxError, UnicodeDecodeError), parse failed (libcst.ParserSyntaxError or anything else), transform failed (defensive), validation failed (compile of the new source raising SyntaxError or ValueError), write failed (OSError). Unchanged output gives (path, None, False).
- _iter_python_files(root: Path) -> Iterable[Path]: rglob "*.py" entries that are files and contain no SKIP_DIR_NAMES part.
- collect_files(inputs: Sequence[str]) -> list[Path]: roots default to Path.cwd() when the list is empty; directories are walked; non-.py files warn "warning: not a .py file: <p>" on stderr; missing paths warn "warning: path not found: <p>"; entries deduplicate by resolved path and sort by string form.
- main(argv: Sequence[str] | None = None) -> int: argv defaults to sys.argv[1:]; there is no argparse. No files means "No Python files to process." on stderr and return 0. Announce the file count and worker count on stderr; a multiprocessing Pool of WORKERS runs starmap over one-argument tasks with chunksize max(1, n // (WORKERS * 4)); print "ERROR <path>: <reason>" lines for failures; finish with "Done: X modified, Y unchanged, Z error(s)."; return 1 when any error occurred else 0. Guard: raise SystemExit(main()).

## Constraints
. No __future__ import. Stdlib: collections.abc, fnmatch, io, os, pathlib, sys, tokenize, multiprocessing. Third-party: libcst (parse_module, CSTTransformer, RemoveFromParent, Assign, AssignTarget, Pass, ParserSyntaxError).
"""

from collections.abc import Iterable, Sequence
from fnmatch import fnmatchcase
import io
import os
from pathlib import Path
import sys
import tokenize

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


WORKERS = 8
SKIP_DIR_NAMES = frozenset({"__pycache__"})


class TypeAnnotationRemover(cst.CSTTransformer):
    def leave_Param(self, original_node, updated_node):
        if updated_node.annotation is None:
            return updated_node
        return updated_node.with_changes(annotation=None)

    def leave_FunctionDef(self, original_node, updated_node):
        changes = {}
        if updated_node.returns is not None:
            changes["returns"] = None
        if getattr(updated_node, "type_parameters", None) is not None:
            changes["type_parameters"] = None
        if not changes:
            return updated_node
        return updated_node.with_changes(**changes)

    def leave_ClassDef(self, original_node, updated_node):
        if getattr(updated_node, "type_parameters", None) is not None:
            return updated_node.with_changes(type_parameters=None)
        return updated_node

    def leave_AnnAssign(self, original_node, updated_node):
        if updated_node.value is None:
            return cst.RemoveFromParent()

        return cst.Assign(
            targets=[cst.AssignTarget(target=updated_node.target)],
            value=updated_node.value,
            semicolon=updated_node.semicolon,
        )

    def leave_SimpleStatementLine(self, original_node, updated_node):
        if not updated_node.body:
            return cst.RemoveFromParent()
        return updated_node

    def leave_SimpleStatementSuite(self, original_node, updated_node):

        if not updated_node.body:
            return updated_node.with_changes(body=[cst.Pass()])
        return updated_node

    def leave_IndentedBlock(self, original_node, updated_node):

        if not updated_node.body:
            return updated_node.with_changes(body=[cst.SimpleStatementLine(body=[cst.Pass()])])
        return updated_node


def _read_source(path: Path) -> tuple[str, str]:
    raw = path.read_bytes()
    encoding, _ = tokenize.detect_encoding(io.BytesIO(raw).readline)
    return raw.decode(encoding), encoding


def _atomic_write(path: Path, text: str, encoding: str) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(text, encoding=encoding)
        try:
            os.chmod(tmp, path.stat().st_mode)
        except OSError:
            pass
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def process_file(path_str: str) -> tuple[str, str | None, bool]:
    path = Path(path_str)

    try:
        source, encoding = _read_source(path)
    except (OSError, SyntaxError, UnicodeDecodeError) as exc:
        return path_str, f"read failed: {exc}", False

    try:
        module = cst.parse_module(source)
    except cst.ParserSyntaxError as exc:
        return path_str, f"parse failed: {exc}", False
    except Exception as exc:
        return path_str, f"parse failed: {exc!r}", False

    try:
        new_code = module.visit(TypeAnnotationRemover()).code
    except Exception as exc:  # defensive
        return path_str, f"transform failed: {exc!r}", False

    if new_code == source:
        return path_str, None, False

    try:
        compile(new_code, str(path), "exec")
    except (SyntaxError, ValueError) as exc:
        return path_str, f"validation failed: {exc}", False

    try:
        _atomic_write(path, new_code, encoding)
    except OSError as exc:
        return path_str, f"write failed: {exc}", False

    return path_str, None, True


def _iter_python_files(root: Path) -> Iterable[Path]:
    for candidate in rglob(root, "*.py"):
        if not candidate.is_file():
            continue
        if any(part in SKIP_DIR_NAMES for part in candidate.parts):
            continue
        yield candidate


def collect_files(inputs: Sequence[str]) -> list[Path]:
    roots: list[Path] = [Path(p) for p in inputs] if inputs else [Path.cwd()]
    seen: set[Path] = set()
    files: list[Path] = []

    for root in roots:
        if root.is_dir():
            candidates: Iterable[Path] = _iter_python_files(root)
        elif root.is_file():
            if root.suffix != ".py":
                print(f"warning: not a .py file: {root}", file=sys.stderr)
                continue
            candidates = (root,)
        else:
            print(f"warning: path not found: {root}", file=sys.stderr)
            continue

        for path in candidates:
            try:
                key = path.resolve()
            except OSError:
                key = path
            if key in seen:
                continue
            seen.add(key)
            files.append(path)

    files.sort(key=lambda p: str(p))
    return files


def main(argv: Sequence[str] | None = None) -> int:
    import multiprocessing as mp

    args = list(sys.argv[1:] if argv is None else argv)
    files = collect_files(args)

    if not files:
        print("No Python files to process.", file=sys.stderr)
        return 0

    print(f"Processing {len(files)} file(s) with {WORKERS} worker(s)...", file=sys.stderr)

    tasks = [(str(p),) for p in files]

    chunksize = max(1, len(tasks) // (WORKERS * 4))

    with mp.Pool(processes=WORKERS) as pool:
        results = pool.starmap(process_file, tasks, chunksize=chunksize)

    changed = 0
    unchanged = 0
    errors = 0
    for path_str, error, was_changed in results:
        if error is not None:
            errors += 1
            print(f"ERROR {path_str}: {error}", file=sys.stderr)
        elif was_changed:
            changed += 1
        else:
            unchanged += 1

    print(f"Done: {changed} modified, {unchanged} unchanged, {errors} error(s).", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
