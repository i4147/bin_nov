#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Report which Python files in the current tree depend only on the standard library.

## Goal
Parse every *.py file under "." (sorted, via Path.rglob), classify each as stdlib-only, third-party-importing, or unparsable using sys.stdlib_module_names, write the stdlib-only posix paths (largest file first) to stdlib.txt under a rich progress bar, and print "{n} of {m} file(s) are stdlib-only, saved to stdlib.txt" plus any unparsable list.

## Interface
- top_level_import_roots(tree: ast.AST) -> set[str]: the first dotted component of every ast.Import alias name, plus the module of every absolute ast.ImportFrom (level 0 with a module name); relative imports are excluded.
- check_file(path: Path) -> tuple[Path, bool | None, int]: stat size, read_text utf-8 with errors replaced, ast.parse; OSError/SyntaxError/ValueError → (path, None, 0); otherwise (path, no third-party roots, size).
- main() -> None, called directly under the __main__ guard (no SystemExit).
Constant: OUTPUT_FILE = "stdlib.txt".

## Behavior
Python below 3.10 → sys.exit("This script needs Python 3.10+ (for sys.stdlib_module_names)."). No files → "No .py files found in the current directory tree." and return. Progress: rich Progress with SpinnerColumn, a description TextColumn, BarColumn, TaskProgressColumn, a "{task.completed}/{task.total} files" TextColumn, and TimeElapsedColumn; task description "Scanning .py files..."; multiprocessing.Pool imap_unordered(check_file, files, chunksize=8) advancing the bar per result. stdlib_only sorts by size descending; the output file holds one posix path per line; unparsable files print under a count header, indented two spaces.

## Constraints
 with the annotations future import; stdlib: ast, sys, multiprocessing, pathlib. Third-party: rich.progress (only the columns named above).
"""

from __future__ import annotations

import ast
import sys
from multiprocessing import Pool
from pathlib import Path

from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
)

OUTPUT_FILE = "stdlib.txt"


def top_level_import_roots(tree: ast.AST) -> set[str]:
    """Return the set of top-level module names imported anywhere in the file."""
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            # node.level > 0 means a relative import of a local module,
            # which is not a third-party dependency.
            if node.level == 0 and node.module:
                roots.add(node.module.split(".")[0])
    return roots


def check_file(path: Path) -> tuple[Path, bool | None, int]:
    """Classify one file.

    Returns (path, True, size) if stdlib-only, (path, False, size) if it imports
    third-party modules, or (path, None, 0) if the file could not be parsed.
    """
    try:
        size = path.stat().st_size
        source = path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(source, filename=str(path))
    except (OSError, SyntaxError, ValueError):
        return path, None, 0

    roots = top_level_import_roots(tree)
    third_party = [r for r in roots if r not in sys.stdlib_module_names]
    return path, not third_party, size


def main() -> None:
    if sys.version_info < (3, 10):
        sys.exit("This script needs Python 3.10+ (for sys.stdlib_module_names).")

    files = sorted(p for p in Path(".").rglob("*.py") if p.is_file())
    if not files:
        print("No .py files found in the current directory tree.")
        return

    stdlib_only: list[tuple[Path, int]] = []
    unparsable: list[Path] = []

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        TextColumn("{task.completed}/{task.total} files"),
        TimeElapsedColumn(),
    ) as progress:
        task = progress.add_task("Scanning .py files...", total=len(files))
        with Pool() as pool:
            # imap_unordered keeps results streaming in so the bar moves smoothly.
            for path, result, size in pool.imap_unordered(check_file, files, chunksize=8):
                if result is None:
                    unparsable.append(path)
                elif result:
                    stdlib_only.append((path, size))
                progress.advance(task)

    # Largest file first.
    stdlib_only.sort(key=lambda item: item[1], reverse=True)

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        for path, _size in stdlib_only:
            f.write(f"{path.as_posix()}\n")

    print(f"{len(stdlib_only)} of {len(files)} file(s) are stdlib-only, saved to {OUTPUT_FILE}")

    if unparsable:
        print(f"{len(unparsable)} file(s) could not be parsed and were skipped:")
        for path in unparsable:
            print(f"  {path.as_posix()}")


if __name__ == "__main__":
    # The __main__ guard is required on Windows (spawn start method)
    # and is good practice everywhere else.
    main()
