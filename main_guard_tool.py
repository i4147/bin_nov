#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement check and fix subcommands that detect Python files missing an if __name__ == "__main__" guard and add one, either by wrapping top-level code into a main() function (AST method) or by appending a guard (regex method).

## Goal

A Termux tool that audits a tree of Python files for main guards and repairs them. check reports the files without a guard (exit 1 when any are missing); fix adds guards via two strategies, with a dry-run preview mode and extra exclusion directories.

## Interface

Constants:
- _RGLIB_SKIP_DIRS standard heavy-directory skip set; SKIP_DIRS tuple (.git, __pycache__, venv, .venv, env, dist, build, .pytest_cache, .mypy_cache)
- MAIN_GUARD_PATTERN: matches a guard line tolerating arbitrary whitespace — the if keyword, __name__, the equality operator, a single- or double-quoted __main__, and a trailing colon.
- GUARD_SNIPPET: two blank lines, then the guard line, then an indented raise SystemExit(main()) line, ending with one newline.
- Status literal "skipped" | "missing" | "would_add" | "added" | "fixed" | "error"; Method literal "ast" | "regex".

Dataclass (slots=True) FileResult: path: Path; status: Status; message: str = "".

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]
- is_main_guard(node: ast.stmt) -> bool
- has_main_guard(tree: ast.Module) -> bool
- should_wrap(node: ast.stmt) -> bool
- indent_block(block: str, spaces: int = 4) -> str
- fix_file_ast(path: Path, dry_run: bool = False) -> FileResult
- fix_file_regex(path: Path, dry_run: bool = False) -> FileResult
- collect_files(inputs: Sequence[str], excludes: Sequence[str]) -> list[Path]
- cmd_check(files: list[Path]) -> int
- cmd_fix(files: list[Path], method: Method, dry_run: bool) -> int
- build_parser() -> argparse.ArgumentParser
- main(argv: Sequence[str] | None = None) -> int

CLI: description "Detect and add main guards to Python files."; RawDescriptionHelpFormatter with an examples epilog; two subparsers with dest mode, both named check and fix, each taking paths nargs="*" (files or directories, default current dir) and -e/--exclude nargs="+" metavar DIR default [] (extra directories to exclude); fix additionally takes -m/--method choices (ast, regex) default ast and -d/--dry-run store_true. Exit codes: check 1 when any file lacks a guard else 0; fix 2 when any file errored else 0.

dh usage: atomic_write(path, data, encoding=...) atomic temp-plus-rename write.

## Behavior & Invariants

Guard detection: an ast.If whose test is exactly the comparison __name__ == "__main__" (one Eq operator, Name on the left, string Constant on the right); has_main_guard inspects only top-level statements. should_wrap excludes FunctionDef, AsyncFunctionDef, ClassDef, Import, ImportFrom, bare string-expression statements (docstrings), and the guard itself; every other top-level statement belongs inside main().

collect_files: roots from inputs or the current directory; directories walked for *.py with the shared helper; candidates must be files with the .py suffix and contain no excluded directory name in any path part (excludes are SKIP_DIRS plus the user's -e values); result is a sorted set.

check: parse each file (SyntaxError and OSError silently increment the error count); print "Summary: {missing} missing, {guarded} with guard, {errors} errors", then each missing path indented two spaces; return 1 if any missing else 0.

fix, AST method: read strict UTF-8 and parse; SyntaxError -> FileResult error "Parse error: {exc}"; already guarded -> skipped "Already has main guard"; nothing to wrap -> skipped "Nothing to wrap"; a node without end_lineno -> error "Missing end_lineno (AST limitation)". Reconstruction partitions the original source lines by node line spans: kept statements remain in their original relative positions, wrapped statements move into a new "def main() -> None:" body indented four spaces (an empty body becomes "pass"), and GUARD_SNIPPET is appended. Dry-run returns would_add "Would wrap code in main() (dry-run)"; otherwise the file is written atomically as UTF-8 and the result is fixed "Wrapped code in main() and added guard".

fix, regex method: read UTF-8 (OSError -> error "Failed to read: {exc}"); a MAIN_GUARD_PATTERN hit -> skipped "Already has guard"; dry-run -> would_add "Would add guard (dry-run)"; otherwise write content.rstrip() plus GUARD_SNIPPET (OSError -> error "Failed to write: {exc}") with status added "Added guard successfully".

cmd_fix prints "{path}: {status} - {message}" per file, tallies statuses (unknown statuses count as error), prints a Results line "Results: fixed={n} added={n} would_add={n} skipped={n} errors={n}", and returns 2 only when errors occurred.

main: collect files; none -> print "No Python files found." and return 0; otherwise print "Found {n} Python file(s)" and dispatch to check or fix.

## Constraints

; from __future__ import annotations. Stdlib: argparse, ast, collections.abc, dataclasses, fnmatch, os, pathlib, re, typing (Literal); dh.atomic_write as above. Keep both fix methods; the AST method must only splice line ranges of parsed nodes so the rewritten file preserves the original program's structure.

## Known Issues

fix_file_ast reads the file outside its error handling, so unreadable files raise instead of returning an error FileResult the way the regex method does; wrap the read so read failures yield FileResult(path, "error", "Failed to read: {exc}").
"""

from __future__ import annotations
import argparse
import ast
from collections.abc import Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
from typing import TYPE_CHECKING, Literal

from dh import atomic_write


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


SKIP_DIRS: tuple[str, ...] = (
    ".git",
    "__pycache__",
    "venv",
    ".venv",
    "env",
    "dist",
    "build",
    ".pytest_cache",
    ".mypy_cache",
)
MAIN_GUARD_PATTERN: re.Pattern[str] = re.compile(r"""if\s+__name__\s*==\s*["']__main__["']\s*:""")
GUARD_SNIPPET: str = '\n\nif __name__ == "__main__":\n    raise SystemExit(main())\n'
Status = Literal["skipped", "missing", "would_add", "added", "fixed", "error"]
Method = Literal["ast", "regex"]


@dataclass(slots=True)
class FileResult:
    path: Path
    status: Status
    message: str = ""


def is_main_guard(node: ast.stmt) -> bool:

    if not isinstance(node, ast.If):
        return False
    test: ast.expr = node.test
    return (
        isinstance(test, ast.Compare)
        and len(test.ops) == 1
        and isinstance(test.ops[0], ast.Eq)
        and isinstance(test.left, ast.Name)
        and test.left.id == "__name__"
        and len(test.comparators) == 1
        and isinstance(test.comparators[0], ast.Constant)
        and test.comparators[0].value == "__main__"
    )


def has_main_guard(tree: ast.Module) -> bool:
    return any(is_main_guard(node) for node in tree.body)


def should_wrap(node: ast.stmt) -> bool:

    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom)):
        return False
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
        return False
    return not is_main_guard(node)


def indent_block(block: str, spaces: int = 4) -> str:
    prefix: str = " " * spaces
    return "".join(prefix + line if line.strip() else line for line in block.splitlines(True))


def fix_file_ast(path: Path, dry_run: bool = False) -> FileResult:

    src: str = path.read_text(encoding="utf-8")
    try:
        tree: ast.Module = ast.parse(src, filename=str(path))
    except SyntaxError as exc:
        return FileResult(path, "error", f"Parse error: {exc}")
    if has_main_guard(tree):
        return FileResult(path, "skipped", "Already has main guard")
    wrap_nodes: list[ast.stmt] = [node for node in tree.body if should_wrap(node)]
    if not wrap_nodes:
        return FileResult(path, "skipped", "Nothing to wrap")
    lines: list[str] = src.splitlines(True)
    keep: list[tuple[int, int]] = []
    main_parts: list[str] = []
    for node in tree.body:
        if node.end_lineno is None:
            return FileResult(path, "error", "Missing end_lineno (AST limitation)")
        segment: str = "".join(lines[node.lineno - 1 : node.end_lineno])
        if should_wrap(node):
            main_parts.append(segment.rstrip() + "\n")
        else:
            keep.append((node.lineno, node.end_lineno))
    new_parts: list[str] = []
    cursor: int = 1
    for start, end in sorted(keep):
        if start > cursor:
            new_parts.append("".join(lines[cursor - 1 : start - 1]))
        new_parts.append("".join(lines[start - 1 : end]))
        cursor = end + 1
    if cursor <= len(lines):
        new_parts.append("".join(lines[cursor - 1 :]))
    main_body: str = "".join(main_parts).rstrip("\n")
    main_fn: str = "\n\ndef main() -> None:\n"
    main_fn += (indent_block(main_body + "\n").rstrip("\n") + "\n") if main_body.strip() else "    pass\n"
    new_src: str = "".join(new_parts).rstrip() + main_fn + GUARD_SNIPPET
    if dry_run:
        return FileResult(path, "would_add", "Would wrap code in main() (dry-run)")
    atomic_write(path, new_src, encoding="utf-8")
    return FileResult(path, "fixed", "Wrapped code in main() and added guard")


def fix_file_regex(path: Path, dry_run: bool = False) -> FileResult:

    try:
        content: str = path.read_text(encoding="utf-8")
    except OSError as exc:
        return FileResult(path, "error", f"Failed to read: {exc}")
    if MAIN_GUARD_PATTERN.search(content):
        return FileResult(path, "skipped", "Already has guard")
    if dry_run:
        return FileResult(path, "would_add", "Would add guard (dry-run)")
    try:
        atomic_write(path, content.rstrip() + GUARD_SNIPPET, encoding="utf-8")
    except OSError as exc:
        return FileResult(path, "error", f"Failed to write: {exc}")
    return FileResult(path, "added", "Added guard successfully")


def collect_files(inputs: Sequence[str], excludes: Sequence[str]) -> list[Path]:

    excluded: frozenset[str] = frozenset(excludes)
    roots: list[Path] = [Path(item) for item in inputs] or [Path()]
    out: set[Path] = set()
    for root in roots:
        candidates = rglob(root, "*.py") if root.is_dir() else iter((root,))
        for path in candidates:
            if path.is_file() and path.suffix == ".py" and not excluded.intersection(path.parts):
                out.add(path)
    return sorted(out)


def cmd_check(files: list[Path]) -> int:

    missing: list[Path] = []
    guarded: int = 0
    errors: int = 0
    for path in files:
        try:
            tree: ast.Module = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (SyntaxError, OSError):
            errors += 1
            continue
        if has_main_guard(tree):
            guarded += 1
        else:
            missing.append(path)
    print(f"Summary: {len(missing)} missing, {guarded} with guard, {errors} errors")
    for path in missing:
        print(f"  {path}")
    return 1 if missing else 0


def cmd_fix(files: list[Path], method: Method, dry_run: bool) -> int:
    fix: object = fix_file_ast if method == "ast" else fix_file_regex
    counts: dict[str, int] = {"fixed": 0, "added": 0, "would_add": 0, "skipped": 0, "error": 0}
    for path in files:
        result: FileResult = fix(path, dry_run)
        counts[result.status if result.status in counts else "error"] += 1
        print(f"{path}: {result.status} - {result.message}")
    print(
        f"\nResults: fixed={counts['fixed']} added={counts['added']} "
        f"would_add={counts['would_add']} skipped={counts['skipped']} errors={counts['error']}"
    )
    return 2 if counts["error"] else 0


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(
        description="Detect and add main guards to Python files.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Examples:\n  %(prog)s check src/\n  %(prog)s fix --method ast --dry-run",
    )
    sub = parser.add_subparsers(dest="mode", required=True)
    for name, help_text in (("check", "Detect missing guards"), ("fix", "Add guards to files")):
        child = sub.add_parser(name, help=help_text)
        child.add_argument("paths", nargs="*", help="Files or directories (default: current dir)")
        child.add_argument("-e", "--exclude", nargs="+", default=[], metavar="DIR", help="Extra directories to exclude")
    fix_parser = sub.choices["fix"]
    fix_parser.add_argument("-m", "--method", choices=("ast", "regex"), default="ast", help="Fix method (default: ast)")
    fix_parser.add_argument("-d", "--dry-run", action="store_true", help="Preview changes without modifying files")
    return parser


def main(argv: Sequence[str] | None = None) -> int:

    args: argparse.Namespace = build_parser().parse_args(argv)
    files: list[Path] = collect_files(args.paths, (*SKIP_DIRS, *args.exclude))
    if not files:
        print("No Python files found.")
        return 0
    print(f"Found {len(files)} Python file(s)")
    if args.mode == "check":
        return cmd_check(files)
    return cmd_fix(files, method=args.method, dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
