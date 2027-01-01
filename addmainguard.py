#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI tool that scans a directory tree for Python files missing an if-name-equals-main guard, reports them, and optionally injects a stub main() function plus guard into each file, using an 8-worker multiprocessing pool.

## Goal
Audit a Python project on device: find *.py files that never execute a main guard, list them, and (with -a) append a runnable entry point so every script is directly executable. Supports a preview mode (--dry-run) and extra exclude patterns. Logging goes through loguru; progress and summaries print to stdout with emoji-prefixed lines. Exit code 0 in all normal flows (including "no files found").

## Interface
Module constants: _RGLIB_SKIP_DIRS (set of .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); DEFAULT_EXCLUDES (tuple: .git, __pycache__, venv, .venv, env, dist, build, .pytest_cache, .mypy_cache); POOL_SIZE = 8; MAIN_GUARD_PATTERN, a compiled regex matching a main guard: the text if, whitespace, __name__, optional whitespace, ==, optional whitespace, either single or double quoted __main__, optional whitespace, colon; MAIN_FUNC_TEMPLATE (a stub: two leading newlines, a def main() -> None with docstring "Entry point for the script.", a TODO comment, and a print("Hello from main!") body); MAIN_GUARD_TEMPLATE (a leading blank line, the guard if __name__ == "__main__":, an indented raise SystemExit(main()), one trailing newline); Status = Literal["skipped", "missing", "would_add", "added", "error"].
- rglob(root, pattern="*", skip_dirs=None) -> list[Path] - os.scandir-based recursive matcher replacing Path.rglob.
- has_main_guard(content: str) -> bool - regex search over the file text.
- add_main_function(content: str) -> str - insert MAIN_FUNC_TEMPLATE after the last top-level import line when no "def main(" exists yet; otherwise return content unchanged.
- add_main_guard(content: str) -> str - append MAIN_GUARD_TEMPLATE to right-stripped content when the guard is absent; otherwise return content unchanged.
- process_file(path: Path, add: bool = False, dry_run: bool = False) -> ProcessResult - pool worker.
- find_python_files(directory: Path, exclude_patterns: Sequence[str] = DEFAULT_EXCLUDES) -> list[Path] - all *.py below directory whose path parts avoid the exclude set.
- build_parser() -> argparse.ArgumentParser; main() -> int.
ProcessResult is a TypedDict with fields status: Status, message: str, path: Path.
CLI (description "Find and optionally add main guard to Python files", RawDescriptionHelpFormatter, epilog with four example lines using %(prog)s): positional directory (nargs="?", default ".", "Directory to scan (default: current directory)"); -a/--add (store_true, "Add the main guard to missing files"); --dry-run (store_true, "Show what would be changed without actually modifying files"); --exclude (nargs="+", default [], "Additional directories to exclude").

## Behavior & Invariants
- Per-file classification (process_file): unreadable file (OSError) logs "Failed to read <path>: <exc>" and yields status error with the exception text as message. A file already containing a guard yields status skipped with message "Already has guard" and is never rewritten. Without -a, a guard-less file yields status missing with message "Missing guard". With -a and --dry-run, the transformed content is computed but not written, yielding would_add with message "Would add guard". With -a and no dry run the transformed text is written back as UTF-8 (OSError logs "Failed to write <path>: <exc>" and yields error); success yields added with message "Added guard successfully".
- Injection details: when the file has no def main( anywhere, MAIN_FUNC_TEMPLATE is inserted immediately after the last line that starts (stripped) with import or from, so it lands inside the import block with the template's own blank-line padding. The guard is appended to content with trailing whitespace stripped, giving a file that ends with exactly one newline after raise SystemExit(main()). Files that already define a main function get only the guard appended; files with a guard are never touched at all.
- Discovery: a nonexistent directory logs a warning "Directory does not exist: <dir>" and returns no files. Exclusion is part-based: a path is skipped when any component of its path (directory or file name) appears in the combined exclude set (DEFAULT_EXCLUDES plus --exclude entries). Symlinks are never followed and heavy/cache directories from the skip table are pruned during the walk.
- Concurrency: multiprocessing.Pool with exactly POOL_SIZE (8) processes; every file is submitted via apply_async up front; results are collected with get() in submission order; every tenth completion and the final one print "Processing: <done>/<total>". The pool is closed and joined in a finally block.
- Reporting: banner lines "Scanning: <resolved dir>", "Excluding: <comma-joined patterns>", "Using 8 parallel workers"; with no files found log a warning that no Python files were found and return 0. With -a: counts of already-guarded, would-add (dry run) or added (real run), and errors; errors are re-logged per path; a dry run with pending changes prints that it would have modified N files and tells the user to re-run without --dry-run; a real run with additions prints a final success count line. Without -a: print the count of guard-less files with each path listed sorted, shown relative to the scanned directory when possible (falling back to the absolute path), then either a hint naming the exact command to add guards (python <argv0> <directory> -a) or an all-good message.
- All statuses are bucketed into skipped, missing, added, would_add, and errors (errors store (path, message) tuples). Exit code is always 0 unless the interpreter dies.

## Constraints
- ; `from __future__ import annotations` required.
- Stdlib as used: argparse, collections.abc.Sequence, fnmatch.fnmatchcase, os, pathlib.Path, re, sys, typing (Final, Literal, TypedDict). multiprocessing.pool (Pool, AsyncResult) and loguru are imported lazily inside main and the worker functions. No other third-party dependencies; loguru logger is used for error/warning records only.
- Keep the regex-based guard detection (not AST), the import-block insertion strategy, and the fixed 8-worker apply_async pool.

## Spec Gaps
- Progress and summary lines in the original carry emoji prefixes; keep the same visible prefixes or a consistent plain-text equivalent, but the wording of each message is contract-relevant as quoted above.
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys
from typing import Final, Literal, TypedDict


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


DEFAULT_EXCLUDES: Final[tuple[str, ...]] = (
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

POOL_SIZE: Final[int] = 8

MAIN_GUARD_PATTERN: Final[re.Pattern[str]] = re.compile(r"if\s+__name__\s*==\s*[\"\']__main__[\"\']\s*:")

MAIN_FUNC_TEMPLATE: Final[str] = (
    "\n\ndef main() -> None:\n"
    '    """Entry point for the script."""\n'
    "    # TODO: Add your main logic here\n"
    '    print("Hello from main!")\n'
)

MAIN_GUARD_TEMPLATE: Final[str] = '\nif __name__ == "__main__":\n    raise SystemExit(main())\n'

Status = Literal["skipped", "missing", "would_add", "added", "error"]


class ProcessResult(TypedDict):
    status: Status
    message: str
    path: Path


def has_main_guard(content: str) -> bool:
    return bool(MAIN_GUARD_PATTERN.search(content))


def add_main_function(content: str) -> str:
    if "def main(" in content:
        return content

    lines: list[str] = content.split("\n")
    insert_pos: int = 0
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith(("import ", "from ")):
            insert_pos = i + 1
        elif stripped and insert_pos == 0:
            insert_pos = 0

    lines.insert(insert_pos, MAIN_FUNC_TEMPLATE)
    return "\n".join(lines)


def add_main_guard(content: str) -> str:
    if has_main_guard(content):
        return content
    return content.rstrip() + MAIN_GUARD_TEMPLATE


def process_file(path: Path, add: bool = False, dry_run: bool = False) -> ProcessResult:
    from loguru import logger

    try:
        content = path.read_text(encoding="utf-8")
    except OSError as exc:
        logger.error(f"Failed to read {path}: {exc}")
        return {"status": "error", "message": str(exc), "path": path}

    if has_main_guard(content):
        return {"status": "skipped", "message": "Already has guard", "path": path}

    if not add:
        return {"status": "missing", "message": "Missing guard", "path": path}

    new_content = add_main_guard(add_main_function(content))

    if dry_run:
        return {"status": "would_add", "message": "Would add guard", "path": path}

    try:
        path.write_text(new_content, encoding="utf-8")
    except OSError as exc:
        logger.error(f"Failed to write {path}: {exc}")
        return {"status": "error", "message": str(exc), "path": path}

    return {"status": "added", "message": "Added guard successfully", "path": path}


def find_python_files(directory: Path, exclude_patterns: Sequence[str] = DEFAULT_EXCLUDES) -> list[Path]:
    from loguru import logger

    if not directory.exists():
        logger.warning(f"Directory does not exist: {directory}")
        return []

    excluded: frozenset[str] = frozenset(exclude_patterns)
    results: list[Path] = []
    for path in rglob(directory, "*.py"):
        if excluded.intersection(path.parts):
            continue
        results.append(path)
    return results


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Find and optionally add main guard to Python files",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "\nExamples:\n"
            "  %(prog)s                    # Find missing guards in current directory\n"
            "  %(prog)s -a                 # Add guards to all missing files\n"
            "  %(prog)s src/ -a            # Check src/ directory and add guards\n"
            "  %(prog)s -a --dry-run       # Preview changes without modifying\n"
        ),
    )
    parser.add_argument("directory", nargs="?", default=".", help="Directory to scan (default: current directory)")
    parser.add_argument("-a", "--add", action="store_true", help="Add the main guard to missing files")
    parser.add_argument(
        "--dry-run", action="store_true", help="Show what would be changed without actually modifying files"
    )
    parser.add_argument("--exclude", nargs="+", default=[], help="Additional directories to exclude")
    return parser


def main() -> int:
    from multiprocessing.pool import AsyncResult, Pool
    from loguru import logger

    parser = build_parser()
    args = parser.parse_args()

    directory = Path(args.directory).resolve()
    exclude_patterns: tuple[str, ...] = DEFAULT_EXCLUDES + tuple(args.exclude)

    print(f"📂 Scanning: {directory}")
    print(f"🚫 Excluding: {', '.join(exclude_patterns)}")
    print(f"⚡ Using {POOL_SIZE} parallel workers")

    py_files = find_python_files(directory, exclude_patterns)
    total = len(py_files)

    if total == 0:
        logger.warning("⚠️  No Python files found!")
        return 0

    print(f"📄 Found {total} Python files")

    results: dict[str, list[Path | tuple[Path, str]]] = {
        "skipped": [],
        "missing": [],
        "added": [],
        "would_add": [],
        "errors": [],
    }

    pool = Pool(processes=POOL_SIZE)
    try:
        async_results: list[AsyncResult[ProcessResult]] = [
            pool.apply_async(process_file, (path, args.add, args.dry_run)) for path in py_files
        ]

        completed = 0
        for ar in async_results:
            result: ProcessResult = ar.get()
            completed += 1
            if completed % 10 == 0 or completed == total:
                print(f"⏳ Processing: {completed}/{total}")

            status = result["status"]
            path = result["path"]
            if status == "skipped":
                results["skipped"].append(path)
            elif status == "missing":
                results["missing"].append(path)
            elif status == "added":
                results["added"].append(path)
            elif status == "would_add":
                results["would_add"].append(path)
            elif status == "error":
                results["errors"].append((path, result["message"]))
    finally:
        pool.close()
        pool.join()

    has_guard = len(results["skipped"])

    if args.add:
        added = len(results["added"])
        would_add = len(results["would_add"])
        errors = len(results["errors"])

        print("📊 Results:")
        print(f"  ✅ Already had guard: {has_guard}")
        if args.dry_run:
            print(f"  🔍 Would add guard: {would_add}")
        else:
            print(f"  ➕ Added guard: {added}")
        print(f"  ❌ Errors: {errors}")

        if errors > 0:
            logger.error("❌ Errors encountered:")
            for path, error in results["errors"]:  # type: ignore[misc]
                logger.error(f"  {path}: {error}")

        if args.dry_run and would_add > 0:
            print(f"🔍 Dry run complete: Would have modified {would_add} files")
            print("   Run without --dry-run to apply changes")
    else:
        missing = len(results["missing"])
        print(f"📋 Found {missing} files without the main guard:")
        for path in sorted(results["missing"]):  # type: ignore[arg-type]
            path_obj = Path(path)
            try:
                rel_path = path_obj.relative_to(directory) if directory != Path(".") else path_obj
            except ValueError:
                rel_path = path_obj
            print(f"  {rel_path}")
        if missing > 0:
            print(f"💡 Run with -a to add the guard: python {sys.argv[0]} {args.directory} -a")
        else:
            print("✅ All Python files have the main guard!")

    if args.add and not args.dry_run and results["added"]:
        print(f"✅ Successfully added main guard to {len(results['added'])} files")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
