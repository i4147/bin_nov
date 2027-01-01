#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Python-source lint-and-fix CLI that rewrites print separator expressions to one fixed form, running in dry-run mode by default with an in-place autofix flag.

## Goal
Scans given files and directories (default: the current directory) for *.py files and rewrites separator calls. The target pattern is a call to print or cprint whose first argument is a single-character string literal (single or double quoted) followed by a multiplication sign and an integer literal, with optional further arguments before the closing parenthesis and arbitrary whitespace around the parentheses and operator. Every match is replaced by the exact text print('-'*42). Default behavior is dry-run; -a/--autofix writes changes back.

## Interface
- ProcessResult(NamedTuple): file: Path; replacements: int; status: str; error: str | None = None.
- rglob(root, pattern="*", skip_dirs=None): corpus-standard scandir glob (never follows symlinks, skips heavy directories, swallows OSError per subtree, slashed patterns delegate to pathlib).
- normalize_separators(content: str) -> tuple[str, int]: re.subn-based; returns (new_text, match_count).
- process_file(args: tuple[Path, bool]) -> ProcessResult.
- find_python_files(paths: list[str]) -> list[Path].
- report_stats(results: list[ProcessResult], autofix: bool) -> None.
- main() -> None.

CLI (description "Normalize print separators in Python files.", RawDescriptionHelpFormatter with an epilog of example invocations): positionals paths (nargs "*", files or directories, default current directory); -a/--autofix (store_true, modify in place; default dry-run only).

## Behavior & Invariants
- find_python_files: an empty path list means ["."]; a plain file counts only when its suffix is .py; directories are searched recursively via rglob; results are resolved, deduplicated through a set, and returned sorted.
- process_file: reads UTF-8, normalizes, and writes back only when replacements > 0 AND autofix is set; any exception becomes an error result carrying str(e) with status "error"; otherwise status "success" with the match count.
- main uses a multiprocessing Pool (default worker count) to map process_file over (path, autofix) pairs.
- No files found: print "No Python files found." and exit 1.
- report_stats prints a header line tagged [AUTOFIX] or [DRY-RUN] with columns File (width 55), Replacements, Status; a dashed rule; one row per file with the path relative to the cwd when possible (absolute otherwise), the count, and a status cell of check-mark Success or cross-mark Error (error text truncated to 20 characters); another dashed rule; totals for total files, files would change, total replacements, successful, and errors; and, in dry-run mode with pending changes, a hint line telling the user to rerun with --autofix (or -a) to apply the N change(s).
- Exit code: 1 when any result has status "error", else 0.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib only: argparse, fnmatch (fnmatchcase), os, pathlib, re, sys, typing (NamedTuple); multiprocessing.Pool imported inside main.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys
from typing import NamedTuple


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


class ProcessResult(NamedTuple):
    file: Path
    replacements: int
    status: str
    error: str | None = None


def normalize_separators(content: str) -> tuple[str, int]:
    pattern = r"(cprint|print)\s*\(\s*['\"](.)['\"](\s*\*\s*)(\d+)([^)]*)\)"
    replacement = "print('-'*42)"
    new_content, count = re.subn(pattern, replacement, content)
    return new_content, count


def process_file(args: tuple[Path, bool]) -> ProcessResult:
    path, autofix = args
    try:
        content = path.read_text(encoding="utf-8")
        new_content, replacements = normalize_separators(content)
        if replacements > 0 and autofix:
            path.write_text(new_content, encoding="utf-8")
        return ProcessResult(file=path, replacements=replacements, status="success")
    except Exception as e:
        return ProcessResult(file=path, replacements=0, status="error", error=str(e))


def find_python_files(paths: list[str]) -> list[Path]:
    if not paths:
        paths = ["."]
    all_files = set()
    for path_str in paths:
        path = Path(path_str)
        if path.is_file() and path.suffix == ".py":
            all_files.add(path.resolve())
        elif path.is_dir():
            all_files.update(rglob(path.resolve(), "*.py"))
    return sorted(all_files)


def report_stats(results: list[ProcessResult], autofix: bool) -> None:
    total_files = len(results)
    total_replacements = sum(r.replacements for r in results)
    success_count = sum(1 for r in results if r.status == "success")
    modified_count = sum(1 for r in results if r.replacements > 0)
    cwd = Path.cwd()
    rel_results = [(r.file.relative_to(cwd) if cwd in r.file.parents or r.file == cwd else r.file, r) for r in results]
    mode = "AUTOFIX" if autofix else "DRY-RUN"
    print(f"\n[{mode}] {'File':<55} {'Replacements':<15} {'Status':<15}")
    print("-" * 40)
    for rel_path, result in rel_results:
        status_str = "✓ Success" if result.status == "success" else "✗ Error"
        if result.error:
            status_str += f": {result.error[:20]}"
        print(f"{rel_path!s:<55} {result.replacements:<15} {status_str:<15}")
    print("-" * 40)
    print(f"Total files:        {total_files}")
    print(f"Files would change: {modified_count}")
    print(f"Total replacements: {total_replacements}")
    print(f"Successful:         {success_count}")
    print(f"Errors:             {total_files - success_count}")
    if not autofix and modified_count > 0:
        print(f"\n💡 Run with --autofix (or -a) to apply {total_replacements} change(s)")


def main() -> None:
    from multiprocessing import Pool

    parser = argparse.ArgumentParser(
        description="Normalize print separators in Python files.",
        epilog="Examples:\n"
        "  %(prog)s                  # Dry-run current directory\n"
        "  %(prog)s -a src/          # Autofix files in src/ directory\n"
        "  %(prog)s --autofix file.py other.py  # Autofix specific files",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("paths", nargs="*", help="Files or directories to process (default: current directory)")
    parser.add_argument("-a", "--autofix", action="store_true", help="Modify files in-place (default: dry-run only)")
    args = parser.parse_args()
    python_files = find_python_files(args.paths)
    if not python_files:
        print("No Python files found.")
        sys.exit(1)
    print(f"Found {len(python_files)} Python file(s). Processing in parallel...")
    file_args = [(f, args.autofix) for f in python_files]
    with Pool() as pool:
        results = pool.map(process_file, file_args)
    report_stats(results, args.autofix)
    errors = [r for r in results if r.status == "error"]
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    raise SystemExit(main())
