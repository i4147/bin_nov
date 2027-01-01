#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI line-diff tool that compares two files line-by-line (stripping Python comments, docstrings, and annotations via LibCST before comparing) and reports which lines exist only in each file, in text, colored, JSON, or quiet summary form.

## Goal
Compare two text files and report the set-relationship of their lines: lines only in the first file, lines only in the second, and how many lines they share. Python files are normalized first (comments, docstrings, and type annotations removed) so that cosmetic differences do not count as diffs; other code files are compared with per-line indentation stripped. Runs on Termux; typical use is "did these two versions of a script really change?". Exit code 0 on success, 1 on usage/input errors.

## Interface
Module constants: POOL_SIZE = 6, LARGE_FILE_THRESHOLD = 1_000_000, MIN_CHUNK_SIZE = 1_000, CODE_EXT = frozenset of .py, .js, .ts, .c, .cpp, .h, .hpp, .cs, .java, .go, .rs, .rb, .sh, .lua; STRIPPER, a module-level code_utils.SourceStripper instance; type aliases FileLines = tuple[Path, list[str]] and DiffChunkArgs = tuple[list[str], frozenset[str], str].
- count_lines(path: Path) -> int - newline byte count plus one.
- strip_indentation(lines: Sequence[str]) -> list[str] - strip leading and trailing spaces/tabs per line.
- read_file_task(path: Path) -> FileLines - read, normalize, split (pool worker function).
- filter_diff_chunk(args: DiffChunkArgs) -> list[str] - pool worker: mode "only_in_first" keeps lines not in the exclude set, any other mode keeps lines in it.
- _chunked(lines: list[str], size: int) -> list[list[str]] - consecutive slices.
- find_two_files_in_current_dir() -> Optional[tuple[Path, Path]] - the two CWD files when exactly two exist, else None.
- compare_files(path1: Path, path2: Path, ignore_case: bool = False, ignore_whitespace: bool = False) -> dict - keys: file1, file2 (strings), only_in_first (list[str]), only_in_second (list[str]), common_count (int), lines1_count, lines2_count.
- build_text_report(result: dict) -> str - plain text, no ANSI.
- print_colored_report(result: dict) -> None - colored terminal output via dh.cprint.
- main(argv: Iterable[str] | None = None) -> int.
CLI (argparse, RawDescriptionHelpFormatter, description "Compare lines between two files and report differences. Python files are compared with comments, docstrings, and type annotations stripped (LibCST).", epilog shows example invocations): positional files (nargs="*", help about two paths or auto-detect); --ignore-case (store_true); --ignore-whitespace (store_true, strip leading/trailing whitespace before comparing); --format (choices text/json, default text); --output (type=Path, write to file instead of stdout); -q/--quiet (store_true, only the summary line); -v/--verbose (store_true, debug logging). Exit codes: 0 success, 1 for wrong argument count, failed auto-detection, or nonexistent input files.

## Behavior & Invariants
- Line counting is raw byte counting of newline characters plus one (a trailing-newline file counts its last line).
- read_file_task: read as UTF-8 with errors ignored; for .py files run the SourceStripper and on a LibCST ParserSyntaxError log a warning ("Could not parse <path> as Python; comparing raw source") and compare raw source instead; split into lines without endings; for suffixes in CODE_EXT additionally strip indentation. Order-sensitive duplicates are kept; comparison is multiset-agnostic (set membership plus ordered filtering).
- Normalization precedence in compare_files: whitespace stripping (str.strip) is applied first, then case folding (lower), when the respective flags are set; the flags affect the line lists and therefore both only-in sets and the common count, but not the raw lines1/lines2 counts (those come from count_lines).
- Parallel model: a multiprocessing.Pool of POOL_SIZE processes reads the two files via imap_unordered; when both files exceed LARGE_FILE_THRESHOLD lines, the first file's line list is chunked (chunk size max(MIN_CHUNK_SIZE, len // POOL_SIZE)) and only-in-first filtering runs in the pool against a frozenset of the second file's lines; otherwise all filtering is plain in-process set operations. Results are accumulated unordered (order within only_in_first is chunk order, not guaranteed file order).
- only_in_second and common_count are always computed in-process with sets.
- Logging: loguru is configured in main by removing the default handler and adding a colorized stderr handler at DEBUG (verbose), WARNING (quiet), or INFO otherwise.
- Input resolution: exactly two positional paths are used as given; zero paths trigger auto-detection of exactly two regular files in the CWD (failure logs an error listing how many files were found and their names, exit 1); any other count logs "Please provide exactly 2 file paths, or omit arguments for auto-detection." and exits 1. Each path must be an existing regular file, else "Not a valid file: <path>" and exit 1.
- Output rendering: JSON format takes precedence and is json.dumps(result, indent=2). Quiet mode yields one line "common=<n> only_in_<name1>=<n> only_in_<name2>=<n>" using file base names. Text mode emits, only when non-empty, a section "only in <name1>:" with each line indented two spaces and a dash, then the same for the second file, then a three-line summary (common lines, only-in counts). --output writes the chosen text (plus one trailing newline) as UTF-8 and logs "Results written to <path>"; on stdout, JSON is printed plainly, quiet is printed as three colored segments (cyan/green/yellow, space-separated), and text mode uses print_colored_report: cyan section headers and common-count line, green for first-file-only lines and its summary count, yellow for second-file-only lines and its count.

## Constraints
- ; `from __future__ import annotations` required.
- Stdlib as used: argparse, collections.abc, json, pathlib.Path, sys, typing. Third-party as used: code_utils.SourceStripper with a .strip(text) -> str method (comment/docstring/annotation removal); dh.cprint(text, color=..., end=...) colored print helper; libcst (ParserSyntaxError only); loguru (logger.remove/add with level and colorize). multiprocessing.Pool is imported lazily inside compare_files; libcst and loguru are imported lazily inside worker/main functions. Keep the pool-based read and the large-file chunked filtering design.

## Known Issues
- DiffChunkArgs declares its second element with a string annotation ("frozenset[str]"); with `from __future__ import annotations` in place the tuple alias must simply be tuple[list[str], frozenset[str], str]. Specify the clean alias.
"""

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
