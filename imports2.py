#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a requirements scanner that collects the third-party top-level imports used by Python files under a folder and writes them, one per line, to an output file.

## Goal
Scan a root folder (default: current directory) recursively for Python sources — .py files and extensionless files whose first line mentions python — parse their imports with ast, exclude standard-library, local and __future__ names, and write the sorted remainder to requirements.txt (or a custom path). Requires Python 3.10+ for sys.stdlib_module_names.

## Interface
- SKIP_DIRS = {.git, .hg, .svn, .tox, .venv, venv, env, __pycache__, node_modules, site-packages}; STDLIB = frozenset(sys.stdlib_module_names) when available, else empty; EXCLUDED = {__future__}.
- is_python_file(path: Path) -> bool: .py suffix; or empty suffix plus a first UTF-8 line containing the substring python; IO and decode failures yield False.
- iter_python_files(root: Path, skip_name: str): os.walk pruning directory names in SKIP_DIRS and any dotted name; yields is_python_file paths except the file named skip_name (the output file itself).
- get_imports(path: Path) -> set[str]: ast.walk collecting the first dotted component of every import and of every absolute from-import (relative imports, level > 0, excluded); unreadable or unparsable files yield an empty set; defined at module level so worker processes can pickle it.
- scan_all(files: list[Path], workers: int) -> list[set[str]]: serial when workers <= 1; otherwise ProcessPoolExecutor.map with chunksize 16; on OSError, ImportError or NotImplementedError print a warning to stderr that multiprocessing is unavailable and scan serially (some Termux setups lack semaphore support).
- local_names(root: Path) -> set[str]: stems of root/*.py plus the names of direct subdirectories containing __init__.py.
- unique_path(path: Path) -> Path: inserts _1, _2, ... before the suffix until the name is unused.
- build_parser() -> argparse.ArgumentParser: description "Find third-party imports used by Python files."; RawDescriptionHelpFormatter epilog with five example lines; --root default "."; -o/--output default "requirements.txt"; --overwrite store_true (replace instead of creating name_1, name_2, ...); --workers int default os.cpu_count() or 1.
- main(argv: list[str] | None = None) -> int. Entry raises SystemExit(main()).

## Behavior & Invariants
- A non-directory root prints "Error: {root} is not a directory." to stderr and returns 1; an empty STDLIB prints a warning that Python 3.10+ is needed and results may include stdlib names.
- No Python files prints an info line and returns 0; no third-party imports prints an info line and returns 0.
- The output file's own name is excluded from scanning; an existing output is replaced only with --overwrite, otherwise unique_path picks a fresh name.
- Output is the sorted names joined by newline with a trailing newline; the success line reports the output name, the package count and the scanned file count; returns 0.

## Constraints
Shebang line: #!/data/data/com.termux/files/usr/bin/env python. Must include from __future__ import annotations. Stdlib: argparse, ast, os, pathlib, sys; concurrent.futures imported lazily in scan_all. Stdlib-only module (no third-party imports).
"""

from __future__ import annotations
import argparse
import ast
import os
from pathlib import Path
import sys


SKIP_DIRS = {".git", ".hg", ".svn", ".tox", ".venv", "venv", "env", "__pycache__", "node_modules", "site-packages"}
STDLIB = frozenset(getattr(sys, "stdlib_module_names", ()))
EXCLUDED = {"__future__"}


def is_python_file(path: Path) -> bool:
    """Return True for *.py files and extensionless Python scripts."""
    if path.suffix == ".py":
        return True
    if path.suffix == "":
        try:
            with path.open(encoding="utf-8") as f:
                return "python" in f.readline()
        except (OSError, UnicodeDecodeError):
            return False
    return False


def iter_python_files(root: Path, skip_name: str):
    """Yield Python files under root, pruning junk directories early."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        base = Path(dirpath)
        for name in filenames:
            if name == skip_name:
                continue
            path = base / name
            if is_python_file(path):
                yield path


def get_imports(path: Path) -> set[str]:
    """Return top-level module names imported in one file.

    Defined at module level so ProcessPoolExecutor can pickle it.
    """
    imports: set[str] = set()
    try:
        source = Path(path).read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
    except (SyntaxError, UnicodeDecodeError, OSError, ValueError):
        return imports  # Skip unreadable or unparsable files.
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            imports.add(node.module.split(".")[0])
    return imports


def scan_all(files: list[Path], workers: int) -> list[set[str]]:
    """Scan files in parallel, falling back to serial if processes are unavailable."""
    from concurrent.futures import ProcessPoolExecutor

    if workers <= 1:
        return [get_imports(f) for f in files]
    try:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(get_imports, files, chunksize=16))
    except (OSError, ImportError, NotImplementedError) as exc:
        # Some Termux setups lack the semaphore support multiprocessing needs.
        print(f"⚠️  Multiprocessing unavailable ({exc}); scanning serially.", file=sys.stderr)
        return [get_imports(f) for f in files]


def local_names(root: Path) -> set[str]:
    """Names of local modules and packages, which are not third-party."""
    names = {p.stem for p in root.glob("*.py")}
    names.update(p.name for p in root.iterdir() if p.is_dir() and (p / "__init__.py").exists())
    return names


def unique_path(path: Path) -> Path:
    """Return path, or path_1, path_2, ... if it already exists."""
    n = 1
    while True:
        candidate = path.with_name(f"{path.stem}_{n}{path.suffix}")
        if not candidate.exists():
            return candidate
        n += 1


def build_parser() -> argparse.ArgumentParser:
    epilog = """examples:
  python3 scan_imports.py                       # scan cwd, write requirements.txt
  python3 scan_imports.py --root ~/projects/app # scan another folder
  python3 scan_imports.py -o deps.txt           # custom output file
  python3 scan_imports.py --overwrite           # replace an existing file
  python3 scan_imports.py --workers 1           # serial mode (low memory)
"""
    parser = argparse.ArgumentParser(
        description="Find third-party imports used by Python files.",
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--root", default=".", help="folder to scan (default: current folder)")
    parser.add_argument("-o", "--output", default="requirements.txt", help="output file (default: requirements.txt)")
    parser.add_argument(
        "--overwrite", action="store_true", help="overwrite the output file instead of creating name_1, name_2, ..."
    )
    parser.add_argument(
        "--workers", type=int, default=os.cpu_count() or 1, help="parallel worker processes (default: CPU count)"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"Error: {root} is not a directory.", file=sys.stderr)
        return 1
    if not STDLIB:
        print("⚠️  Python 3.10+ is needed to detect stdlib modules; results may include them.", file=sys.stderr)

    out_name = Path(args.output).name
    files = list(iter_python_files(root, out_name))
    if not files:
        print("ℹ️  No Python files found.")
        return 0

    all_imports: set[str] = set()
    for found in scan_all(files, args.workers):
        all_imports |= found

    local = local_names(root)
    third_party = sorted(
        name for name in all_imports if name and name not in STDLIB and name not in local and name not in EXCLUDED
    )
    if not third_party:
        print("ℹ️  No third-party imports found.")
        return 0

    out_path = Path(args.output)
    if out_path.exists() and not args.overwrite:
        out_path = unique_path(out_path)
    out_path.write_text("\n".join(third_party) + "\n", encoding="utf-8")
    print(f"✅ {out_path.name} created with {len(third_party)} packages (scanned {len(files)} files).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
