#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a sweep that finds Python files whose entire content is a single class or function stubbed with pass and moves them into an empty/ subdirectory or deletes them.

## Goal
Given a directory of generated entity files, identify those whose AST is exactly one top-level ClassDef, FunctionDef, or AsyncFunctionDef whose body is only pass statements (an optional leading docstring is ignored), and either move each into an "empty" sibling subdirectory with collision-safe names or delete them. Plain Python 3 with no __future__ import; work is distributed over a multiprocessing Pool.

## Interface
SUBDIR = "empty"; EPILOG is an examples block referencing move_empty.py invocations.
- is_empty_entity(source: str) -> bool: SyntaxError returns False; the module body must hold exactly one statement of the allowed types; strip one leading string-constant expression treated as a docstring; the remaining body must be non-empty and every statement an ast.Pass.
- process(path: Path, dry_run: bool, remove: bool) -> tuple[str, str, str]: returns (status, path string, detail) with status one of moved, would-move, removed, would-remove, kept, error. Read failures (OSError, UnicodeDecodeError) return ("error", path, str(exc)). A non-empty entity returns ("kept", path, ""). In remove mode: dry-run yields would-remove; unlink (OSError becomes error) yields removed. In move mode the destination directory is the file's own parent plus "empty"; a name collision resolves to stem_1, stem_2, ... keeping the original suffix; dry-run yields would-move with the destination as detail; mkdir(exist_ok=True) then rename (OSError becomes error) yields moved with the destination as detail.
- main(argv=None) -> int. Entry: sys.exit(main()).

## CLI contract
argparse (RawDescriptionHelpFormatter, epilog EPILOG): positional directory (nargs "?", default "output", type Path), the folder holding the entity files; -p/--pattern (default "*.py"), glob pattern for candidate files; -w/--workers (type int, default mp.cpu_count()), number of worker processes; -r/--remove (store_true), delete empty entity files instead of moving them to empty/ (irreversible); --dry-run (store_true). Validation: a non-directory prints parser.error("not a directory: {directory}"); workers below 1 prints parser.error("--workers must be >= 1").

## Behavior & Invariants
- Candidates: sorted directory.glob(pattern) restricted to files; when none, print "No matching files found." and return 0.
- Workers: mp.Pool(processes=workers) with imap_unordered over functools.partial(process, dry_run=..., remove=...), chunksize max(1, len(files) // (workers * 4)).
- Per result prints: "moved: {path} -> {dest}" and "would-move: {path} -> {dest}"; "removed: {path}" and "would-remove: {path}"; errors go to stderr as "error: {path}: {detail}".
- A final summary line counts all six statuses (moved, would-move, removed, would-remove, kept, errors). Exit code is 1 when any error occurred, otherwise 0.

## Constraints
; no from __future__ import; stdlib only: argparse, ast, multiprocessing, sys, functools (partial), pathlib.
"""

import argparse
import ast
import multiprocessing as mp
import sys
from functools import partial
from pathlib import Path

SUBDIR = "empty"

EPILOG = """\
example usage:
  python move_empty.py output
  python move_empty.py output --dry-run
  python move_empty.py ~/proj/output -w 4 -p "*.py"
  python move_empty.py output -r --dry-run
  python move_empty.py output -r -w 8
"""


def is_empty_entity(source: str) -> bool:
    """True if the file holds exactly one class/function whose body is only 'pass'."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False

    if len(tree.body) != 1:
        return False

    node = tree.body[0]
    if not isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
        return False

    body = node.body
    # Ignore an optional docstring as the first statement.
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        body = body[1:]

    return bool(body) and all(isinstance(stmt, ast.Pass) for stmt in body)


def process(path: Path, dry_run: bool, remove: bool) -> tuple[str, str, str]:
    """Return (status, path, detail).

    status is one of: 'moved', 'would-move', 'removed', 'would-remove',
    'kept', 'error'.
    """
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return "error", str(path), str(exc)

    if not is_empty_entity(source):
        return "kept", str(path), ""

    if remove:
        if dry_run:
            return "would-remove", str(path), ""
        try:
            path.unlink()
        except OSError as exc:
            return "error", str(path), str(exc)
        return "removed", str(path), ""

    dest_dir = path.parent / SUBDIR
    dest = dest_dir / path.name
    counter = 1
    while dest.exists():  # avoid overwriting an existing file
        dest = dest_dir / f"{path.stem}_{counter}{path.suffix}"
        counter += 1

    if dry_run:
        return "would-move", str(path), str(dest)

    try:
        dest_dir.mkdir(exist_ok=True)
        path.rename(dest)  # atomic within the same filesystem
    except OSError as exc:
        return "error", str(path), str(exc)
    return "moved", str(path), str(dest)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Move or remove empty class/function entity files.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "directory", nargs="?", default="output", type=Path, help="folder holding the entity files (default: output)"
    )
    parser.add_argument("-p", "--pattern", default="*.py", help="glob pattern for candidate files (default: *.py)")
    parser.add_argument(
        "-w", "--workers", type=int, default=mp.cpu_count(), help="number of worker processes (default: CPU count)"
    )
    parser.add_argument(
        "-r",
        "--remove",
        action="store_true",
        help="delete empty entity files instead of moving them to 'empty/' (irreversible)",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="show what would be moved or removed without changing anything"
    )
    args = parser.parse_args(argv)

    if not args.directory.is_dir():
        parser.error(f"not a directory: {args.directory}")
    if args.workers < 1:
        parser.error("--workers must be >= 1")

    files = sorted(p for p in args.directory.glob(args.pattern) if p.is_file())
    if not files:
        print("No matching files found.")
        return 0

    worker = partial(process, dry_run=args.dry_run, remove=args.remove)
    chunksize = max(1, len(files) // (args.workers * 4))
    counts = {"moved": 0, "would-move": 0, "removed": 0, "would-remove": 0, "kept": 0, "error": 0}

    with mp.Pool(processes=args.workers) as pool:
        for status, path, detail in pool.imap_unordered(worker, files, chunksize=chunksize):
            counts[status] += 1
            if status in ("moved", "would-move"):
                print(f"{status}: {path} -> {detail}")
            elif status in ("removed", "would-remove"):
                print(f"{status}: {path}")
            elif status == "error":
                print(f"error: {path}: {detail}", file=sys.stderr)

    print(
        f"\nDone. moved={counts['moved']} would-move={counts['would-move']} "
        f"removed={counts['removed']} would-remove={counts['would-remove']} "
        f"kept={counts['kept']} errors={counts['error']}"
    )
    return 1 if counts["error"] else 0


if __name__ == "__main__":
    sys.exit(main())
