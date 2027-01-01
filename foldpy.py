#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement foldpy.py, a Termux CLI tool that sorts the .py files of the current directory by whether they parse cleanly, optionally moving them into ok, warn, and error folders.

## Goal
Compile each .py file directly inside the current directory (non-recursive) in a process pool with a rich progress bar, group them as ok (parses and compiles with no SyntaxWarning), warn (compiled but raised a SyntaxWarning), or error (unreadable or invalid syntax), print the groups, and with the write flag move each file into a folder named after its status.

## Interface
- Status = Literal["ok", "error", "warn"].
- check_file(path: Path) -> tuple[Path, Status]: read the file as utf-8 (any read failure is error); ast.parse with the filename set (SyntaxError is error); compile the source inside a catch_warnings recorder with simplefilter "always" (any compile exception is error); if any recorded warning is a SyntaxWarning subclass the status is warn, otherwise ok.
- main() -> None. argparse: a bare parser with one flag -w/--write, action store_true, no help text. Entry: raise SystemExit(main()) under the main guard.

## Behavior and Invariants
Collect files with cwd.glob("*.py"); none prints "No .py files found." and returns. Checking runs inside a rich Progress context with a task labeled "Processing .py files" totaling the file count, using a ProcessPoolExecutor: one check_file submission per file, results appended as futures complete and the task advanced by one per completion (so within each status group the order is completion order, not sorted). Report: for each group in the fixed order ok, error, warn print "{status}: {n} files" followed by one indented two-space line per file name. With -w/--write: for each non-empty group create the folder cwd/{status} if needed and shutil.move every file into it, then print "Moved files."; without it print "Dry-run. Use -a or --apply to move files.". Progress and grouping never crash the run; per-file failures are captured as the error status, not exceptions.

## Constraints
; from __future__ import annotations. Stdlib: argparse, ast, pathlib, shutil, typing (TYPE_CHECKING, Literal), warnings, concurrent.futures (imported inside main). Third-party rich (rich.progress Progress) imported inside main.

## Known Issues
The dry-run hint text references "-a or --apply" while the implemented flag is -w/--write; keep the implemented flag as specified and the hint string as quoted (or fix the hint to say -w) - the flag contract is -w/--write.
"""

from __future__ import annotations
import argparse
import ast
from pathlib import Path
import shutil
from typing import TYPE_CHECKING, Literal
import warnings


Status = Literal["ok", "error", "warn"]


def check_file(path: Path) -> tuple[Path, Status]:

    try:
        source = path.read_text(encoding="utf-8")
    except Exception:
        return path, "error"
    try:
        ast.parse(source, filename=str(path))
    except SyntaxError:
        return path, "error"
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        try:
            compile(source, str(path), "exec")
        except Exception:
            return path, "error"
        if any(issubclass(x.category, SyntaxWarning) for x in w):
            return path, "warn"
    return path, "ok"


def main() -> None:

    from concurrent.futures import ProcessPoolExecutor, as_completed
    from rich.progress import Progress

    parser = argparse.ArgumentParser()
    parser.add_argument("-w", "--write", action="store_true")
    args = parser.parse_args()
    cwd = Path.cwd()
    files = list(cwd.glob("*.py"))
    if not files:
        print("No .py files found.")
        return
    results: list[tuple[Path, Status]] = []
    with Progress() as progress:
        task = progress.add_task("Processing .py files", total=len(files))
        with ProcessPoolExecutor() as executor:
            futures = {executor.submit(check_file, f): f for f in files}
            for future in as_completed(futures):
                results.append(future.result())
                progress.update(task, advance=1)
    groups: dict[str, list[Path]] = {"ok": [], "error": [], "warn": []}
    for path, status in results:
        groups[status].append(path)
    for status, paths in groups.items():
        print(f"{status}: {len(paths)} files")
        for p in paths:
            print(f"  {p.name}")
    if args.write:
        for status, paths in groups.items():
            if not paths:
                continue
            target_dir = cwd / status
            target_dir.mkdir(exist_ok=True)
            for p in paths:
                shutil.move(str(p), str(target_dir / p.name))
        print("Moved files.")
    else:
        print("Dry-run. Use -a or --apply to move files.")


if __name__ == "__main__":
    raise SystemExit(main())
