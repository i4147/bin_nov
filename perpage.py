#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a PDF splitter that writes one PDF (or, with --text, one UTF-8 text file) per page using pypdf, processing files with a fixed 8-worker multiprocessing pool selectable by four pool methods.

## Goal
Inputs are PDF files and/or directories (default: scan the current directory recursively for *.pdf). Outputs land in -o (default ./output, created). Page filenames zero-pad the page number to the width of the total page count: "{stem}_{padded}.pdf" when splitting (each output holds exactly one page) or "{stem}_{padded}.txt" for per-page extracted text (empty string when a page has no text). Per-file results log "{pdf}: processed {n} pages" and the run ends logging "Processing complete. Output files in: {dir}". The CLI always exits 0; "No PDF files found." is a loguru warning when nothing matched.

## Interface
- Constants: POOL_WORKERS = 8; POOL_METHODS = ("map", "starmap", "imap_unordered", "apply_async"); DEFAULT_OUTPUT_DIR = "output"; type aliases SplitTask = tuple[Path, Path, bool] (pdf, output dir, text mode) and SplitResult = tuple[Path, int].
- _RGLIB_SKIP_DIRS standard skip set; rglob(root, pattern="*", skip_dirs=None) scandir-based recursive matcher (no symlink following, prune skip_dirs, swallow OSError, delegate slashed patterns).
- split_pdf_by_page(pdf_path: Path, output_dir: Path) -> int: pypdf PdfReader plus a PdfWriter per page written to an open binary file; returns the page count.
- extract_text_by_page(pdf_path: Path, output_dir: Path) -> int: page.extract_text() or an empty string, written UTF-8; returns the page count.
- _process_pdf(task: SplitTask) -> SplitResult: dispatch by text mode; any exception logs the loguru error "Error processing {pdf}: {exc}" and yields (pdf, 0).
- _process_pdf_tuple(item: tuple[SplitTask]) -> SplitResult: single-element adapter used by map-style pools.
- _run_pool(tasks: Sequence[SplitTask], method: str) -> list[SplitResult]: multiprocessing.pool.Pool with POOL_WORKERS; map and imap_unordered wrap tasks in one-element tuples for the adapter, starmap and apply_async call _process_pdf directly; imap_unordered is materialized with list; an unknown method raises ValueError.
- collect_pdfs(input_paths: Sequence[str]) -> list[Path]: empty input -> rglob of the current directory for *.pdf files; otherwise each input contributes itself when it is a .pdf file (case-insensitive suffix) or, when a directory, its recursive *.pdf files.
- process_pdfs(input_paths: Sequence[str] | None, output_dir: Path | None, pool_method: str, text_mode: bool) -> int: resolves the default output dir, collects, warns when empty, runs the pool, logs per-file counts, returns len(results).
- parse_args() -> argparse.Namespace (parser description is the module docstring); main() -> int (always 0).

CLI: positional paths (nargs "*"); -o/--output-dir default None; -t/--text store_true; --pool-method choices POOL_METHODS default "map".

## Behavior & Invariants
- pypdf and loguru imports are lazy (inside functions).
- A file that fails contributes zero pages but does not abort the run.

## Constraints
Stdlib argparse, collections.abc, fnmatch, os, pathlib, typing, plus multiprocessing.pool and pypdf/loguru lazily. Third-party pypdf and loguru. Shebang and from __future__ import annotations required. Entrypoint raises SystemExit(main()).
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from fnmatch import fnmatchcase
import os
from pathlib import Path
from typing import Final, TypeAlias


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


POOL_WORKERS: Final[int] = 8
POOL_METHODS: Final[tuple[str, ...]] = ("map", "starmap", "imap_unordered", "apply_async")

DEFAULT_OUTPUT_DIR: Final[str] = "output"

SplitTask: TypeAlias = tuple[Path, Path, bool]
SplitResult: TypeAlias = tuple[Path, int]


def split_pdf_by_page(pdf_path: Path, output_dir: Path) -> int:
    from pypdf import PdfReader, PdfWriter  # type: ignore[import-untyped]

    reader = PdfReader(pdf_path)
    stem = pdf_path.stem
    total_pages = len(reader.pages)
    padding = len(str(total_pages))

    for page_num, page in enumerate(reader.pages, 1):
        writer = PdfWriter()
        writer.add_page(page)
        padded_num = str(page_num).zfill(padding)
        output_path = output_dir / f"{stem}_{padded_num}.pdf"
        with output_path.open("wb") as f:
            writer.write(f)

    return total_pages


def extract_text_by_page(pdf_path: Path, output_dir: Path) -> int:
    from pypdf import PdfReader

    reader = PdfReader(pdf_path)
    stem = pdf_path.stem
    total_pages = len(reader.pages)
    padding = len(str(total_pages))

    for page_num, page in enumerate(reader.pages, 1):
        padded_num = str(page_num).zfill(padding)
        output_path = output_dir / f"{stem}_{padded_num}.txt"
        text = page.extract_text() or ""
        output_path.write_text(text, encoding="utf-8")

    return total_pages


def _process_pdf(task: SplitTask) -> SplitResult:
    from loguru import logger

    pdf_path, output_dir, text_mode = task
    try:
        if text_mode:
            count = extract_text_by_page(pdf_path, output_dir)
        else:
            count = split_pdf_by_page(pdf_path, output_dir)
        return (pdf_path, count)
    except Exception as exc:  # noqa: BLE001
        logger.error(f"Error processing {pdf_path}: {exc}")
        return (pdf_path, 0)


def _process_pdf_tuple(item: tuple[SplitTask]) -> SplitResult:
    return _process_pdf(item[0])


def _run_pool(tasks: Sequence[SplitTask], method: str) -> list[SplitResult]:
    from multiprocessing.pool import AsyncResult, Pool

    with Pool(processes=POOL_WORKERS) as pool:
        if method == "map":
            return pool.map(_process_pdf_tuple, [(task,) for task in tasks])

        if method == "starmap":
            return pool.starmap(_process_pdf, [(task,) for task in tasks])

        if method == "imap_unordered":
            return list(pool.imap_unordered(_process_pdf_tuple, [(task,) for task in tasks]))

        if method == "apply_async":
            async_results: list[AsyncResult[SplitResult]] = [pool.apply_async(_process_pdf, (task,)) for task in tasks]
            return [result.get() for result in async_results]

    raise ValueError(f"Unsupported pool method: {method}")


def collect_pdfs(input_paths: Sequence[str]) -> list[Path]:
    if not input_paths:
        return [p for p in rglob(Path.cwd(), "*.pdf") if p.is_file()]

    pdf_files: list[Path] = []
    for raw in input_paths:
        p = Path(raw)
        if p.is_file() and p.suffix.lower() == ".pdf":
            pdf_files.append(p)
        elif p.is_dir():
            pdf_files.extend(x for x in rglob(p, "*.pdf") if x.is_file())
    return pdf_files


def process_pdfs(input_paths: Sequence[str] | None, output_dir: Path | None, pool_method: str, text_mode: bool) -> int:
    from loguru import logger

    if output_dir is None:
        output_dir = Path.cwd() / DEFAULT_OUTPUT_DIR
    output_dir.mkdir(parents=True, exist_ok=True)

    pdf_files = collect_pdfs(list(input_paths) if input_paths else [])
    if not pdf_files:
        logger.warning("No PDF files found.")
        return 0

    tasks: list[SplitTask] = [(pdf, output_dir, text_mode) for pdf in pdf_files]
    results = _run_pool(tasks, pool_method)

    for pdf_path, page_count in results:
        if page_count:
            logger.info(f"{pdf_path}: processed {page_count} pages")

    logger.info(f"Processing complete. Output files in: {output_dir}")
    return len(results)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", help="PDF files or directories to scan; defaults to CWD.")
    parser.add_argument("-o", "--output-dir", default=None, help="Directory to write outputs into (default: ./output).")
    parser.add_argument(
        "-t", "--text", action="store_true", help="Extract per-page text to .txt files instead of splitting PDF pages."
    )
    parser.add_argument(
        "--pool-method", choices=POOL_METHODS, default="map", help="Multiprocessing pool method to use for processing."
    )
    return parser.parse_args()


def main() -> int:
    args: argparse.Namespace = parse_args()
    pool_method: str = args.pool_method
    text_mode: bool = bool(args.text)
    output_dir: Path | None = Path(args.output_dir) if args.output_dir is not None else None
    paths: list[str] = list(args.paths)

    process_pdfs(
        input_paths=paths if paths else None, output_dir=output_dir, pool_method=pool_method, text_mode=text_mode
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
