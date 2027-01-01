#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a directory scanner that strips hash-style (#) comments from non-binary text files in place, with dry-run, hidden-file, extension and size guards, running over a fixed 8-process pool.

## Goal
Given a root directory (default the current directory), find candidate files (everything not excluded by directory, extension, size, or hidden rules), remove Python-style comment lines and trailing comments while preserving string literals and multi-line string blocks, and rewrite changed files. A dry-run mode only lists candidates. Termux CLI; exit 0 normally, 1 when the root does not exist, 130 on Ctrl+C.

## Interface
Constants:
- EXCLUDE_EXTENSIONS: set of binary, media, office, and font suffixes (pyc, pyo, so, dll, dylib, class, exe, bin, dat, db, sqlite, sqlite3, jpg, jpeg, png, gif, bmp, ico, svg, mp3, mp4, avi, mov, wav, flac, zip, tar, gz, bz2, 7z, rar, pdf, doc, docx, xls, xlsx, ppt, pptx, ttf, otf, woff, woff2, eot, min.js, min.css).
- DEFAULT_EXCLUDE_DIRS: .git, __pycache__, node_modules, .venv, venv, env, .env, dist, build, .tox, .eggs, .idea, .vscode, vendor, bower_components.
- MAX_FILE_SIZE_BYTES = 10485760 (10 MiB); POOL_SIZE = 8.
- ProcessResult = tuple[Path, int, str | None, bool] (path, comments removed, error, was_binary).
Functions:
- remove_comments_from_content(content: str) -> tuple[str, int]: the line transformer described below.
- is_ignored_extension(path: Path) -> bool: suffix in EXCLUDE_EXTENSIONS, or the last TWO suffixes joined (for example a minified asset) in it.
- is_hidden(path: Path) -> bool: any path component starts with a dot.
- process_file(path: Path) -> ProcessResult: the dh.is_binary(str(path)) check runs first (binary -> (path, 0, None, True)); read utf-8, transform, write back with write_text ONLY when comments were removed; UnicodeDecodeError -> (path, 0, "Unable to read as text file (encoding issue)", True); any other exception -> (path, 0, str(exc), False).
- find_target_files(root_dir: Path, include_hidden: bool = False, exclude_dirs: set[str] | None = None, ignore_extensions: bool = True) -> list[Path]: the shared rglob walk (scandir-based, skips symlinks and _RGLIB_SKIP_DIRS heavy directories); keeps files only; drops paths containing an excluded directory name, hidden paths unless include_hidden, ignored extensions unless ignore_extensions is False, and files over 10 MiB (stat failures skip the file).
- _build_parser() -> argparse.ArgumentParser; _iter_results(results, total, root_dir, verbose) -> tuple[int, int, int, int, int] returning totals (removed, changed, errors, binary, completed); main() -> int; entry raise SystemExit(main()).
CLI: positional directory (nargs "?", default "."); --include-hidden; --no-ignore-extensions; --exclude-dirs nargs "+"; --dry-run; --verbose. All flags store_true.

## Behavior & Invariants
Comment removal rules (line-based; content split on newlines and rejoined):
- Inside a multi-line string block (entered when a line contains a triple-double-quote or triple-single-quote delimiter an odd number of times) every line is kept verbatim until the same delimiter closes the block.
- A line whose stripped form starts with the hash character is replaced by an empty line and counted.
- Elsewhere, scan characters tracking whether the cursor is inside a single- or double-quoted span (any quote character toggles the state); the first hash outside quotes starts a comment: the text before it is kept rstripped (empty result becomes an empty line) and counted.
- Lines without comments pass through unchanged. The returned count is the number of removed comment occurrences.
main: resolve the root; nonexistent -> loguru error "Directory '{path}' does not exist", exit 1. --exclude-dirs values are added to DEFAULT_EXCLUDE_DIRS. Print a scanning banner and "Found {n} file(s) to check". --dry-run prints "[Dry Run] Would check these files:" plus the first 20 sorted candidates relative to the root and, when more exist, "... and {n} more files", then exits 0 without touching anything. Otherwise a multiprocessing.Pool of POOL_SIZE workers runs process_file via apply_async in submission order (worker exceptions are logged with traceback and counted as errors); KeyboardInterrupt logs a warning and exits 130. _iter_results aggregates the results: changed files print "[{i}/{total}] Removed {n} comment(s): {relative path}"; errored files log loguru error lines "[{i}/{total}] Error: {path}: {message}"; skipped binary and unchanged files emit debug logs only under --verbose; the relative path falls back to the absolute path when the file is outside the root. Final summary block framed by 40-dash lines: "Summary:", "  Files scanned: {n}", "  Binary files skipped: {n}", "  Files changed: {n}", "  Total comments removed: {n}", plus "  Files with errors: {n}" only when nonzero. Exit 0.
loguru is imported lazily in main and _iter_results; loguru messages use brace placeholders which loguru itself formats.

## Constraints
Stdlib: argparse, collections.abc, fnmatch, os, pathlib, sys, typing, multiprocessing (imported inside main). External: dh.is_binary(path_str) -> bool (content sniffing; device-side helper); loguru. Keep the line-based comment transformer (no AST parsing), the write-only-when-changed rule, and the 8-worker apply_async pool. Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required; main guarded.

## Known Issues
Several status lines call print with brace placeholders (for example "Scanning directory: {}"), which prints the braces literally instead of the values; the intended behavior, specified above, is interpolated output for those lines. The file writes are plain write_text rather than atomic; that is acceptable as specified.
"""

from __future__ import annotations
import argparse
from collections.abc import Iterable
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
from typing import Final

from dh import is_binary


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


EXCLUDE_EXTENSIONS: Final[set[str]] = {
    ".pyc",
    ".pyo",
    ".so",
    ".dll",
    ".dylib",
    ".class",
    ".exe",
    ".bin",
    ".dat",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".bmp",
    ".ico",
    ".svg",
    ".mp3",
    ".mp4",
    ".avi",
    ".mov",
    ".wav",
    ".flac",
    ".zip",
    ".tar",
    ".gz",
    ".bz2",
    ".7z",
    ".rar",
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".ppt",
    ".pptx",
    ".ttf",
    ".otf",
    ".woff",
    ".woff2",
    ".eot",
    ".min.js",
    ".min.css",
}

DEFAULT_EXCLUDE_DIRS: Final[set[str]] = {
    ".git",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    "env",
    ".env",
    "dist",
    "build",
    ".tox",
    ".eggs",
    ".idea",
    ".vscode",
    "vendor",
    "bower_components",
}

MAX_FILE_SIZE_BYTES: Final[int] = 10 * 1024 * 1024
POOL_SIZE: Final[int] = 8

ProcessResult = tuple[Path, int, str | None, bool]


def remove_comments_from_content(content: str) -> tuple[str, int]:
    lines: list[str] = content.split("\n")
    modified_lines: list[str] = []
    removed_count: int = 0
    in_multiline_string: bool = False
    string_delimiter: str | None = None

    for line in lines:
        if in_multiline_string:
            modified_lines.append(line)
            if string_delimiter is not None and string_delimiter in line:
                in_multiline_string = False
                string_delimiter = None
            continue

        if '"""' in line or "'''" in line:
            for delim in ('"""', "'''"):
                if delim in line:
                    if line.count(delim) % 2 == 1:
                        in_multiline_string = not in_multiline_string
                        string_delimiter = delim if in_multiline_string else None
                    modified_lines.append(line)
                    break
            continue

        stripped: str = line.strip()
        if not stripped:
            modified_lines.append(line)
            continue

        if stripped.startswith("#"):
            removed_count += 1
            modified_lines.append("")
            continue

        quote_char: str | None = None
        comment_pos: int = -1
        for i, char in enumerate(line):
            if char in ('"', "'"):
                if quote_char is None:
                    quote_char = char
                elif quote_char == char:
                    quote_char = None
            elif char == "#" and quote_char is None:
                comment_pos = i
                break

        if comment_pos != -1:
            before_comment: str = line[:comment_pos].strip()
            removed_count += 1
            if before_comment:
                modified_lines.append(line[:comment_pos].rstrip())
            else:
                modified_lines.append("")
        else:
            modified_lines.append(line)

    return "\n".join(modified_lines), removed_count


def is_ignored_extension(path: Path) -> bool:
    suffix: str = path.suffix.lower()
    if suffix in EXCLUDE_EXTENSIONS:
        return True
    suffixes: list[str] = path.suffixes
    if len(suffixes) > 1:
        double_suffix: str = "".join(suffixes[-2:]).lower()
        if double_suffix in EXCLUDE_EXTENSIONS:
            return True
    return False


def is_hidden(path: Path) -> bool:
    return any(part.startswith(".") for part in path.parts)


def process_file(path: Path) -> ProcessResult:
    try:
        if is_binary(str(path)):
            return path, 0, None, True

        original_content: str = path.read_text(encoding="utf-8")
        modified_content: str
        removed_count: int
        modified_content, removed_count = remove_comments_from_content(original_content)

        if removed_count > 0:
            path.write_text(modified_content, encoding="utf-8")

        return path, removed_count, None, False
    except UnicodeDecodeError:
        return path, 0, "Unable to read as text file (encoding issue)", True
    except Exception as exc:  # noqa: BLE001
        return path, 0, str(exc), False


def find_target_files(
    root_dir: Path, include_hidden: bool = False, exclude_dirs: set[str] | None = None, ignore_extensions: bool = True
) -> list[Path]:
    if exclude_dirs is None:
        exclude_dirs = set(DEFAULT_EXCLUDE_DIRS)

    target_files: list[Path] = []
    for path in rglob(root_dir, "*"):
        if not path.is_file():
            continue
        if any(excluded in path.parts for excluded in exclude_dirs):
            continue
        if not include_hidden and is_hidden(path):
            continue
        if ignore_extensions and is_ignored_extension(path):
            continue
        try:
            if path.stat().st_size > MAX_FILE_SIZE_BYTES:
                continue
        except OSError:
            continue
        target_files.append(path)

    return target_files


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Remove comments from non-binary files using # comment syntax")
    parser.add_argument(
        "directory", nargs="?", default=".", help="Root directory to process (default: current directory)"
    )
    parser.add_argument(
        "--include-hidden", action="store_true", help="Include hidden files and directories (starting with .)"
    )
    parser.add_argument(
        "--no-ignore-extensions", action="store_true", help="Process files with typically ignored extensions"
    )
    parser.add_argument("--exclude-dirs", nargs="+", help="Additional directories to exclude")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be done without making changes")
    parser.add_argument("--verbose", action="store_true", help="Show detailed processing information")
    return parser


def _iter_results(
    results: Iterable[ProcessResult], total: int, root_dir: Path, verbose: bool
) -> tuple[int, int, int, int, int]:
    from loguru import logger

    total_removed: int = 0
    files_changed: int = 0
    files_with_errors: int = 0
    binary_files: int = 0
    completed: int = 0

    for path, removed, error, was_binary in results:
        completed += 1
        try:
            rel: Path = path.relative_to(root_dir)
        except ValueError:
            rel = path

        if was_binary:
            binary_files += 1
            if verbose:
                logger.debug("[{}/{}] Skipped binary: {}", completed, total, rel)
        elif error:
            logger.error("[{}/{}] Error: {}: {}", completed, total, rel, error)
            files_with_errors += 1
        elif removed > 0:
            print("[{}/{}] Removed {} comment(s): {}", completed, total, removed, rel)
            total_removed += removed
            files_changed += 1
        else:
            if verbose:
                logger.debug("[{}/{}] No changes: {}", completed, total, rel)

    return total_removed, files_changed, files_with_errors, binary_files, completed


def main() -> int:
    from multiprocessing import Pool
    from loguru import logger

    parser: argparse.ArgumentParser = _build_parser()
    args: argparse.Namespace = parser.parse_args()

    root_dir: Path = Path(args.directory).resolve()
    if not root_dir.exists():
        logger.error("Directory '{}' does not exist", root_dir)
        return 1

    exclude_dirs: set[str] = set(DEFAULT_EXCLUDE_DIRS)
    if args.exclude_dirs:
        exclude_dirs.update(args.exclude_dirs)

    print("Scanning directory: {}", root_dir)
    print("Finding non-binary files...")

    target_files: list[Path] = find_target_files(
        root_dir,
        include_hidden=bool(args.include_hidden),
        exclude_dirs=exclude_dirs,
        ignore_extensions=not bool(args.no_ignore_extensions),
    )

    if not target_files:
        print("No files found to process.")
        return 0

    print("Found {} file(s) to check", len(target_files))

    if args.dry_run:
        print("[Dry Run] Would check these files:")
        for f in sorted(target_files)[:20]:
            print("  {}", f.relative_to(root_dir))
        if len(target_files) > 20:
            print("  ... and {} more files", len(target_files) - 20)
        return 0

    total_removed: int = 0
    files_changed: int = 0
    files_with_errors: int = 0
    binary_files: int = 0

    print("Processing files in parallel with {} workers...", POOL_SIZE)

    results: list[ProcessResult] = []
    try:
        with Pool(processes=POOL_SIZE) as pool:
            async_results = [pool.apply_async(process_file, (path,)) for path in target_files]
            for async_result in async_results:
                try:
                    results.append(async_result.get())
                except Exception as exc:  # noqa: BLE001
                    logger.exception("Unexpected error in worker: {}", exc)
                    files_with_errors += 1
    except KeyboardInterrupt:
        logger.warning("Interrupted by user")
        return 130

    (total_removed, files_changed, files_with_errors_extra, binary_files, _completed) = _iter_results(
        results, len(target_files), root_dir, bool(args.verbose)
    )
    files_with_errors += files_with_errors_extra

    print("{}", "=" * 40)
    print("Summary:")
    print("  Files scanned: {}", len(target_files))
    print("  Binary files skipped: {}", binary_files)
    print("  Files changed: {}", files_changed)
    print("  Total comments removed: {}", total_removed)
    if files_with_errors > 0:
        print("  Files with errors: {}", files_with_errors)
    print("{}", "=" * 40)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
