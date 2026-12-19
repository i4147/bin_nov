#!/data/data/com.termux/files/usr/bin/env python
"""
Move .py files with syntax errors to an 'error' directory in their
parent folder.

"""

import ast
import shutil
from multiprocessing import Pool, cpu_count
from pathlib import Path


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
    root_path = Path(root).resolve()
    print(f"Scanning: {root_path}")

    # Collect all .py files recursively
    py_files = list(root_path.rglob("*.py"))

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
