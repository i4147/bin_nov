#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement astevaal.py, a Termux script that moves .py files with syntax errors into an "error" directory beside them.

## Goal
Parse every Python file under a root with ast; files that fail to parse are moved to <parent>/error/ with collision-safe names; a summary lists every move.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks; skips the fixed set of VCS/cache/venv/node_modules/build dirs; slashed patterns delegate to Path.rglob.
- has_syntax_error(file_path: Path) -> bool: parses the UTF-8 text with ast.parse; SyntaxError means True; UnicodeDecodeError and OSError print "[SKIP] Cannot read <path>: <reason>" and mean False.
- process_file(file_path: Path) -> tuple[Path, Path] | None: (source, destination) when moved, None otherwise.
- main(root: str = ".") (no annotations on return); entry under the main guard calls main(".").

## Behavior & Invariants
- process_file creates the error directory (exist_ok) only when a syntax error was found; a destination name collision appends "_1", "_2", ... to the stem until free; the move uses shutil.move.
- main() resolves the root, prints "Scanning: <path>", and collects "*.py" files, excluding any path containing an "error" part so previously quarantined files are never reprocessed.
- With no candidate files the function returns after printing the found count.
- Checks run in a multiprocessing Pool sized to cpu_count() via pool.map.
- Afterwards print "Moved <n> file(s) with syntax errors:" followed by "  <src>  ->  <dst>" lines; when nothing moved print "No syntax errors found." with a celebration emoji.

## Constraints
Termux shebang; no __future__ import; stdlib only (ast, fnmatch, os, pathlib, shutil; multiprocessing.Pool and cpu_count imported inside main).
"""

import ast
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil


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


def has_syntax_error(file_path: Path) -> bool:
    """Check if a Python file has a syntax error."""
    try:
        source = file_path.read_text(encoding="utf-8")
        ast.parse(source, filename=str(file_path))
        return False
    except SyntaxError:
        return True
    except (UnicodeDecodeError, OSError) as e:
        # Treat unreadable files as errors too (optional - remove if not desired)
        print(f"[SKIP] Cannot read {file_path}: {e}")
        return False


def process_file(file_path: Path) -> tuple[Path, Path] | None:
    """
    Check a single file and move it if it has a syntax error.
    Returns (source, destination) tuple if moved, else None.
    """
    if not has_syntax_error(file_path):
        return None

    # Destination: <parent>/error/<filename>
    error_dir = file_path.parent / "error"
    error_dir.mkdir(exist_ok=True)

    dest = error_dir / file_path.name

    # Handle name collisions
    if dest.exists():
        counter = 1
        while dest.exists():
            dest = error_dir / f"{file_path.stem}_{counter}{file_path.suffix}"
            counter += 1

    shutil.move(str(file_path), str(dest))
    return (file_path, dest)


def main(root: str = "."):
    from multiprocessing import Pool, cpu_count

    root_path = Path(root).resolve()
    print(f"Scanning: {root_path}")

    # Collect all .py files recursively
    py_files = list(rglob(root_path, "*.py"))

    # Skip files already inside an 'error' directory to avoid reprocessing
    py_files = [f for f in py_files if "error" not in f.parts]

    print(f"Found {len(py_files)} .py file(s) to check.")

    if not py_files:
        return

    # Process in parallel
    with Pool(processes=cpu_count()) as pool:
        results = pool.map(process_file, py_files)

    moved = [r for r in results if r is not None]

    print(f"\nMoved {len(moved)} file(s) with syntax errors:")
    for src, dst in moved:
        print(f"  {src}  ->  {dst}")

    if not moved:
        print("No syntax errors found. 🎉")


if __name__ == "__main__":
    main(".")
