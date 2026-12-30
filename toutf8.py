#!/data/data/com.termux/files/usr/bin/env python
"""
Convert non-UTF8 text files to UTF-8 in place.
Detects each file's encoding with chardet, skips binary/unsupported
files via dh.is_binary, and rewrites non-UTF8 sources as UTF-8
with errors="replace".
Files are processed with a fixed multiprocessing.Pool of 8 workers.
Logging via loguru.

"""

import argparse
from collections.abc import Generator
from fnmatch import fnmatchcase
import os
from pathlib import Path
from typing import Final

from dh import get_nobinary, is_binary  # type: ignore[import-untyped]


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


MAX_WORKERS: Final[int] = 8
SAMPLE_SIZE: Final[int] = 100_000

ConvertResult = tuple[Path, bool, str]


def detect_encoding(file_path: Path) -> str:
    import chardet  # type: ignore[import-untyped]

    try:
        with file_path.open("rb") as f:
            raw_data: bytes = f.read(SAMPLE_SIZE)
        result: dict[str, str | float | None] = chardet.detect(raw_data)
        encoding: str | float | None = result.get("encoding")
        if isinstance(encoding, str) and encoding:
            return encoding
        return "utf-8"
    except Exception:
        return "utf-8"


def convert_file(file_path: Path) -> ConvertResult:
    try:
        if is_binary(file_path):
            return file_path, False, "Skipped (binary/unsupported)"

        encoding: str = detect_encoding(file_path)
        if encoding.lower() == "utf-8":
            return file_path, True, "Already UTF8"

        with file_path.open("r", encoding=encoding, errors="replace") as f:
            content: str = f.read()
        with file_path.open("w", encoding="utf-8") as f:
            f.write(content)

        return file_path, True, f"Converted from {encoding}"
    except Exception as exc:
        return file_path, False, f"Error: {exc!s}"


def collect_files(paths: list[str]) -> Generator[Path, None, None]:
    from loguru import logger

    for path_str in paths:
        path: Path = Path(path_str).resolve()
        if path.is_file():
            yield path
        elif path.is_dir():
            for child in rglob(path, "*"):
                if child.is_file():
                    yield child
        else:
            logger.warning(f"⚠ {path} not found")


def main() -> int:
    from multiprocessing import Pool
    from multiprocessing.pool import AsyncResult

    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Convert non-UTF8 files to UTF8 encoding (in-place)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python script.py                    # Process current directory\n"
            "  python script.py ./src ./docs       # Process specific directories\n"
            "  python script.py file.txt dir/      # Process file and directory"
        ),
    )
    parser.add_argument("paths", nargs="*", help="Files or directories to process (default: current directory)")
    parser.add_argument("-v", "--verbose", action="store_true", help="Show detailed output for each file")
    args: argparse.Namespace = parser.parse_args()

    input_paths: list[str] = list(args.paths) if args.paths else ["."]
    cwd: Path = Path.cwd()

    if args.paths:
        files: list[Path] = list(collect_files(input_paths))
    else:
        files = list(get_nobinary(cwd))

    if not files:
        print("No files to process.")
        return 0

    print(f"Processing {len(files)} file(s) with {MAX_WORKERS} worker(s)...\n")

    converted: int = 0
    skipped: int = 0
    errors: int = 0

    with Pool(processes=MAX_WORKERS) as pool:
        async_results: list[AsyncResult[ConvertResult]] = [pool.apply_async(convert_file, (f,)) for f in files]
        for async_res in async_results:
            file_path, success, message = async_res.get()
            if args.verbose:
                status: str = "✓" if success else "✗"
                try:
                    rel: Path = file_path.relative_to(cwd)
                except ValueError:
                    rel = file_path
                print(f"{status} {rel} - {message}")
            if success:
                if "Already UTF8" in message or "Skipped" in message:
                    skipped += 1
                else:
                    converted += 1
            else:
                errors += 1

    print("=" * 40)
    print("Summary:")
    print(f"  Converted: {converted}")
    print(f"  Skipped:   {skipped}")
    print(f"  Errors:    {errors}")
    print("=" * 40)

    return 0 if errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
