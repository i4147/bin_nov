#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations
import argparse
from collections.abc import Iterable, Sequence
import json
from pathlib import Path
import sys
from typing import Final, Optional, Tuple

from code_utils import SourceStripper
from dh import cprint  # <-- added


POOL_SIZE: Final[int] = 6
LARGE_FILE_THRESHOLD: Final[int] = 1_000_000
MIN_CHUNK_SIZE: Final[int] = 1_000

CODE_EXT: Final[frozenset[str]] = frozenset({
    ".py",
    ".js",
    ".ts",
    ".c",
    ".cpp",
    ".h",
    ".hpp",
    ".cs",
    ".java",
    ".go",
    ".rs",
    ".rb",
    ".sh",
    ".lua",
})

STRIPPER: Final[SourceStripper] = SourceStripper()

FileLines = tuple[Path, list[str]]
DiffChunkArgs = tuple[list[str], "frozenset[str]", str]


def count_lines(path: Path) -> int:
    return path.read_bytes().count(b"\n") + 1


def strip_indentation(lines: Sequence[str]) -> list[str]:
    return [line.strip(" \t") for line in lines]


def read_file_task(path: Path) -> FileLines:
    import libcst as cst
    from loguru import logger

    text: str = path.read_text(encoding="utf-8", errors="ignore")
    if path.suffix.lower() == ".py":
        try:
            text = STRIPPER.strip(text)
        except cst.ParserSyntaxError:
            logger.warning("Could not parse {} as Python; comparing raw source", path)
    lines: list[str] = text.splitlines(keepends=False)
    if path.suffix.lower() in CODE_EXT:
        lines = strip_indentation(lines)
    return path, lines


def filter_diff_chunk(args: DiffChunkArgs) -> list[str]:
    chunk, exclude_set, mode = args
    if mode == "only_in_first":
        return [p for p in chunk if p not in exclude_set]
    return [p for p in chunk if p in exclude_set]


def _chunked(lines: list[str], size: int) -> list[list[str]]:
    return [lines[i : i + size] for i in range(0, len(lines), size)]


def find_two_files_in_current_dir() -> Optional[tuple[Path, Path]]:
    """Return a (path1, path2) tuple if exactly 2 files exist in the CWD, else None."""
    files = [f for f in Path.cwd().iterdir() if f.is_file()]
    if len(files) == 2:
        return files[0], files[1]
    return None


def compare_files(path1: Path, path2: Path, ignore_case: bool = False, ignore_whitespace: bool = False) -> dict:
    from multiprocessing import Pool

    lines1_count: int = count_lines(path1)
    lines2_count: int = count_lines(path2)

    with Pool(processes=POOL_SIZE) as pool:
        file_map: dict[Path, list[str]] = {}
        for path, lines in pool.imap_unordered(read_file_task, [path1, path2]):
            file_map[path] = lines

    lines1: list[str] = file_map[path1]
    lines2: list[str] = file_map[path2]

    if ignore_whitespace:
        lines1 = [ln.strip() for ln in lines1]
        lines2 = [ln.strip() for ln in lines2]
    if ignore_case:
        lines1 = [ln.lower() for ln in lines1]
        lines2 = [ln.lower() for ln in lines2]

    set1: set[str] = set(lines1)
    set2: set[str] = set(lines2)

    only_in_first: list[str]
    if lines1_count > LARGE_FILE_THRESHOLD and lines2_count > LARGE_FILE_THRESHOLD:
        chunk_size: int = max(MIN_CHUNK_SIZE, len(lines1) // POOL_SIZE)
        chunks: list[list[str]] = _chunked(lines1, chunk_size)
        frozen2: frozenset[str] = frozenset(set2)
        args_list: list[DiffChunkArgs] = [(chunk, frozen2, "only_in_first") for chunk in chunks]
        only_in_first = []
        with Pool(processes=POOL_SIZE) as pool:
            for partial in pool.imap_unordered(filter_diff_chunk, args_list):
                only_in_first.extend(partial)
    else:
        only_in_first = [p for p in lines1 if p not in set2]

    only_in_second: list[str] = [p for p in lines2 if p not in set1]
    common_count: int = len(set1 & set2)

    return {
        "file1": str(path1),
        "file2": str(path2),
        "only_in_first": only_in_first,
        "only_in_second": only_in_second,
        "common_count": common_count,
        "lines1_count": lines1_count,
        "lines2_count": lines2_count,
    }


def build_text_report(result: dict) -> str:
    """Plain-text report (used for --output; never contains ANSI codes)."""
    path1_name = Path(result["file1"]).name
    path2_name = Path(result["file2"]).name
    lines: list[str] = []
    if result["only_in_first"]:
        lines.append(f"only in {path1_name}:")
        lines.extend(f"  - {line}" for line in result["only_in_first"])
    if result["only_in_second"]:
        lines.append(f"only in {path2_name}:")
        lines.extend(f"  - {line}" for line in result["only_in_second"])
    lines.append(
        f"common lines: {result['common_count']}\n"
        f"only in {path1_name}: {len(result['only_in_first'])}\n"
        f"only in {path2_name}: {len(result['only_in_second'])}"
    )
    return "\n".join(lines)


def print_colored_report(result: dict) -> None:
    """Colorized report for terminal output.

    - Section headers ('only in <file>:') -> cyan
    - Lines only in the first file        -> green
    - Lines only in the second file       -> yellow
    - Summary lines                       -> cyan / green / yellow respectively
    """
    path1_name = Path(result["file1"]).name
    path2_name = Path(result["file2"]).name

    if result["only_in_first"]:
        cprint(f"only in {path1_name}:", color="cyan")
        for line in result["only_in_first"]:
            cprint(f"  - {line}", color="green")

    if result["only_in_second"]:
        cprint(f"only in {path2_name}:", color="cyan")
        for line in result["only_in_second"]:
            cprint(f"  - {line}", color="yellow")

    cprint(f"common lines: {result['common_count']}", color="cyan")
    cprint(f"only in {path1_name}: {len(result['only_in_first'])}", color="green")
    cprint(f"only in {path2_name}: {len(result['only_in_second'])}", color="yellow")


def main(argv: Iterable[str] | None = None) -> int:
    from loguru import logger

    parser = argparse.ArgumentParser(
        description="Compare lines between two files and report differences. Python files are compared with comments, docstrings, and type annotations stripped (LibCST).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python difflines.py file1.txt file2.txt     # Compare two specific files\n"
            "  python difflines.py                          # Auto-detect 2 files in current dir\n"
            "  python difflines.py --ignore-case a.py b.py # Case-insensitive comparison\n"
            "  python difflines.py --format json a.py b.py # JSON output"
        ),
    )
    parser.add_argument(
        "files", nargs="*", help="Two file paths to compare. If omitted, auto-detects 2 files in the current directory."
    )
    parser.add_argument("--ignore-case", action="store_true", help="Perform case-insensitive comparison.")
    parser.add_argument(
        "--ignore-whitespace", action="store_true", help="Strip leading/trailing whitespace before comparing."
    )
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text).")
    parser.add_argument("--output", type=Path, help="Write results to a file instead of stdout.")
    parser.add_argument(
        "-q", "--quiet", action="store_true", help="Only show the summary line, suppress detailed diff output."
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging.")

    args = parser.parse_args(list(argv) if argv is not None else sys.argv[1:])

    logger.remove()
    if args.verbose:
        logger.add(sys.stderr, level="DEBUG", colorize=True)
    elif args.quiet:
        logger.add(sys.stderr, level="WARNING", colorize=True)
    else:
        logger.add(sys.stderr, level="INFO", colorize=True)

    # Resolve input files
    if len(args.files) == 2:
        path1, path2 = Path(args.files[0]), Path(args.files[1])
    elif len(args.files) == 0:
        detected = find_two_files_in_current_dir()
        if detected is None:
            found = [f.name for f in Path.cwd().iterdir() if f.is_file()]
            logger.error(
                "No files specified and auto-detection failed. "
                "Expected exactly 2 files in the current directory, found {}: {}",
                len(found),
                found,
            )
            return 1
        path1, path2 = detected
        logger.info("Auto-detected files: {} and {}", path1.name, path2.name)
    else:
        logger.error("Please provide exactly 2 file paths, or omit arguments for auto-detection.")
        return 1

    for p in (path1, path2):
        if not p.is_file():
            logger.error("Not a valid file: {}", p)
            return 1

    result = compare_files(path1, path2, ignore_case=args.ignore_case, ignore_whitespace=args.ignore_whitespace)

    if args.format == "json":
        output_text = json.dumps(result, indent=2)
    elif args.quiet:
        path1_name = Path(result["file1"]).name
        path2_name = Path(result["file2"]).name
        output_text = (
            f"common={result['common_count']} "
            f"only_in_{path1_name}={len(result['only_in_first'])} "
            f"only_in_{path2_name}={len(result['only_in_second'])}"
        )
    else:
        output_text = build_text_report(result)

    if args.output:
        args.output.write_text(output_text + "\n", encoding="utf-8")
        logger.info("Results written to {}", args.output)
    elif args.format == "json":
        print(output_text)
    elif args.quiet:
        path1_name = Path(result["file1"]).name
        path2_name = Path(result["file2"]).name
        cprint(f"common={result['common_count']}", color="cyan", end=" ")
        cprint(f"only_in_{path1_name}={len(result['only_in_first'])}", color="green", end=" ")
        cprint(f"only_in_{path2_name}={len(result['only_in_second'])}", color="yellow")
    else:
        print_colored_report(result)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
