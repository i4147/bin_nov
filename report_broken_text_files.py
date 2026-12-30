#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations
from fnmatch import fnmatchcase
import json
import os
import pathlib
from pathlib import Path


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


def is_binary(file_path: str) -> bool:
    """
    Checks if a file contains binary data by looking for null bytes
    in the first 1024 bytes.
    """
    try:
        with open(file_path, "rb") as f:
            chunk = f.read(1024)
            if b"\x00" in chunk:
                return True
            # Also check if it can be decoded as utf-8
            chunk.decode("utf-8")
            return False
    except UnicodeDecodeError:
        return True
    except Exception:
        return False


def check_file(file_path: str) -> str | None:
    """
    Wrapper for the pool to return the relative path if the file is binary.
    """
    if is_binary(file_path):
        return str(file_path.relative_to("."))
    return None


def main() -> None:
    import multiprocessing as mp

    root = pathlib.Path(".")
    # Define text extensions to check
    text_extensions = {".txt", ".py", ".md", ".json", ".csv", ".xml", ".html", ".css", ".js"}

    files_to_check = []

    # Recursively gather files, skipping symlinks and .git directories
    for path in rglob(root, "*"):
        if path.is_symlink():
            continue
        if ".git" in path.parts:
            continue
        if path.is_file() and path.suffix.lower() in text_extensions:
            files_to_check.append(path)

    # Process files using a multiprocessing pool
    with mp.Pool(processes=mp.cpu_count()) as pool:
        results = pool.map(check_file, files_to_check)

    # Filter out None values
    binary_text_files = [r for r in results if r is not None]

    # Report to console
    if binary_text_files:
        print("Files with text extensions containing binary content:")
        for file in binary_text_files:
            print(file)
    else:
        print("No binary files with text extensions found.")

    # Save to JSON report
    with open("binary_report.json", "w", encoding="utf-8") as f:
        json.dump(binary_text_files, f, indent=4)

    print(f"\nReport saved to binary_report.json. Found {len(binary_text_files)} files.")


if __name__ == "__main__":
    raise SystemExit(main())
