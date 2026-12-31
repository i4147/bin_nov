#!/data/data/com.termux/files/usr/bin/env python
"""Move (or remove) files containing only an empty class/function (body == pass)."""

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
