#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI that extracts every page of each PDF into its own text file, with five swappable PDF-library backends, parallel chunk processing, per-page naming templates and pdfminer layout tuning.

## Goal

For each input PDF (files and/or directories, default: current directory), write one text file per page into an output directory named after the PDF stem (default location: beside the PDF; a base output directory may be given, and each PDF then gets a subdirectory named by its stem). Five extraction backends: pdfminer (default), plumber (pdfplumber), fitz (PyMuPDF), pypdf and pypdf2 (PyPDF2). Third-party libraries are lazy-imported inside worker functions so that only the backend actually selected must be installed. Built for Termux/Android batch use.

## Interface

- _BACKENDS maps each backend name to its worker function; _THREAD_BACKENDS is the set of backend names safe for threads, exactly fitz and plumber.
- Every backend worker has the shape _extract_X(pdf_path: str, page_indices: Sequence[int], opts: dict) -> list[tuple[int, str]]: it opens the PDF, extracts text for each 0-based index, and returns pairs of 1-based page numbers and text; a per-page exception prints an error to stderr and yields empty text for that page; missing text becomes the empty string.
- _extract_chunk(pdf_path: str, page_indices: Sequence[int], backend: str, opts: dict) dispatches to _BACKENDS[backend].
- _page_count(pdf_path: str, backend: str, password: str = "") -> int: page count via the chosen backend; ValueError for an unknown backend.
- _collect_pdfs(inputs: Sequence[str], recursive: bool = True) -> list[Path]: default inputs ["."]; plain files kept only with a lowercase .pdf suffix; directories scanned with rglob when recursive, otherwise a single-level sorted glob; warnings to stderr for missing paths and non-PDF files; dedup by resolved path in encounter order; returns resolved paths.
- _build_out_dir(pdf: Path, args: argparse.Namespace) -> Path: output_dir plus stem when set, else the PDF's parent plus stem.
- _format_name(template: str, stem: str, page: int, total: int) -> str: template.format with placeholders {stem}, {page}, {total} and {w}, where w = max(3, len(str(total))).
- _build_opts(args) -> dict: keys sort, password (or empty string), no_laparams, line_overlap, char_margin, line_margin, word_margin, boxes_flow, detect_vertical, all_texts.
- process_pdf(pdf: Path, args: argparse.Namespace) -> int: number of page files written.
- build_parser() -> argparse.ArgumentParser: prog pdf_pages_to_txt.py; the epilog is the module docstring text after the "Original script equivalents" heading.
- main(argv: Sequence[str] | None = None) -> int.

CLI: positional inputs nargs="*"; -b/--backend choices sorted backend names, default pdfminer; -o/--output-dir; -w/--workers int default 4; -P/--parallel choices auto, thread, process, none, default auto (auto means thread for fitz and plumber, process for the rest); --name-template default page_{page:0{w}d}.txt with placeholders {stem} {page} {total} {w}; -e/--encoding default utf-8; --skip-existing store_true; --no-recursive store_true; --sort store_true (fitz only); --password default None (pdfminer only); -m/--maxpages int default 0 (0 means all); -p/--page-numbers int nargs="+" default None (1-based page numbers); --no-laparams store_true; pdfminer LAParams knobs --line-overlap 0.5, --char-margin 2.0, --line-margin 0.5, --word-margin 0.1, --boxes-flow 0.5, plus --detect-vertical and --all-texts store_true flags. Exit codes: 0 after processing (even when individual PDFs error), 1 when no PDFs are found, and the argparse default 2 when workers < 1 (parser.error).

## Behavior and Invariants

- Page selection: --page-numbers values are 1-based and silently clamped to the actual page count; otherwise all pages are selected; --maxpages truncates the front of the selection; an empty selection prints a message and returns 0.
- The output directory is created with parents; with --skip-existing, already-present page files are counted and reported before extraction and excluded from work.
- Chunking: when the number of pages is at most the worker count, each page is its own chunk; otherwise pages are split into equal ceiling-sized chunks across workers. Chunk results are merged and each page file is written exactly once, in ascending page-number order.
- Parallelism: parallel mode none, a single chunk, or workers = 1 runs serially in-process; thread mode uses ThreadPoolExecutor and process mode ProcessPoolExecutor with max_workers = workers (minimum 1). An executor failure prints an error and still writes whatever results were collected; with no results it returns 0.
- Backend specifics: fitz uses page.get_text("text", sort=True) with --sort else page.get_text(), and always closes the document; pdfminer calls extract_text per single page with an LAParams built only when layout analysis is not disabled, always passing detect_vertical and all_texts and the numeric knobs, with the password defaulting to the empty string; plumber uses the pdfplumber.open context manager; pypdf and pypdf2 use PdfReader over a binary file handle.
- Per-page extraction failures degrade to empty text for that page and never abort the PDF.
- Progress output: per PDF, a header "Processing {name} ({selected}/{total} pages) -> {dir}", an existing-file skip count, and "Wrote N page file(s)"; main prints "Found N PDF file(s) to process.", a numbered "[i/N] name" line per PDF, and a final "Done. Total page files written: N". Zero-page PDFs are skipped with a message; an unopenable PDF prints an error and contributes 0.

## Known Issues

The documented promise that the script "runs with only the backend you use" is broken in the reference implementation: _page_count imports all five PDF libraries up front, so opening any PDF raises ImportError unless every backend is installed (surfacing as "Error opening PDF ..."). The correct intended behavior is that _page_count lazy-imports only the library needed for the selected backend, inside each backend branch.

## Constraints


- Stdlib: argparse, fnmatch, os, pathlib, sys, typing; concurrent.futures imported inside process_pdf.
- Third-party exactly (each lazy-imported inside the functions that use it, contracts as used): pdfplumber.open(path) context manager with .pages[idx].extract_text(); fitz.open(path), doc[idx].get_text(), doc.close(), len(doc); pypdf.PdfReader(fh).pages[i].extract_text(); PyPDF2.PdfReader likewise; pdfminer.high_level.extract_text(path, page_numbers=[i], password=..., laparams=...) plus pdfminer.layout.LAParams; pdfminer.pdfpage.PDFPage.get_pages(fh, password=...).
- Keep the _BACKENDS dispatch table, the thread-versus-process backend split, and per-page error isolation.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
from typing import Dict, List, Sequence, Tuple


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


def _extract_plumber(pdf_path: str, page_indices: Sequence[int], opts: dict) -> list[tuple[int, str]]:

    import pdfplumber

    out: list[tuple[int, str]] = []
    with pdfplumber.open(pdf_path) as pdf:
        for idx in page_indices:
            try:
                text = pdf.pages[idx].extract_text() or ""
            except Exception as exc:  # noqa: BLE001
                print(f"Error extracting page {idx + 1} from {pdf_path}: {exc}", file=sys.stderr)
                text = ""
            out.append((idx + 1, text))
    return out


def _extract_fitz(pdf_path: str, page_indices: Sequence[int], opts: dict) -> list[tuple[int, str]]:

    import fitz

    sort = bool(opts.get("sort", False))
    out: list[tuple[int, str]] = []
    doc = fitz.open(pdf_path)
    try:
        for idx in page_indices:
            try:
                page = doc[idx]
                text = page.get_text("text", sort=True) if sort else page.get_text()
            except Exception as exc:  # noqa: BLE001
                print(f"Error extracting page {idx + 1} from {pdf_path}: {exc}", file=sys.stderr)
                text = ""
            out.append((idx + 1, text))
    finally:
        doc.close()
    return out


def _extract_pypdf(pdf_path: str, page_indices: Sequence[int], opts: dict) -> list[tuple[int, str]]:

    from pypdf import PdfReader

    out: list[tuple[int, str]] = []
    with open(pdf_path, "rb") as fh:
        reader = PdfReader(fh)
        for idx in page_indices:
            try:
                text = reader.pages[idx].extract_text() or ""
            except Exception as exc:  # noqa: BLE001
                print(f"Error extracting page {idx + 1} from {pdf_path}: {exc}", file=sys.stderr)
                text = ""
            out.append((idx + 1, text))
    return out


def _extract_pypdf2(pdf_path: str, page_indices: Sequence[int], opts: dict) -> list[tuple[int, str]]:

    import PyPDF2

    out: list[tuple[int, str]] = []
    with open(pdf_path, "rb") as fh:
        reader = PyPDF2.PdfReader(fh)
        for idx in page_indices:
            try:
                text = reader.pages[idx].extract_text() or ""
            except Exception as exc:  # noqa: BLE001
                print(f"Error extracting page {idx + 1} from {pdf_path}: {exc}", file=sys.stderr)
                text = ""
            out.append((idx + 1, text))
    return out


def _extract_pdfminer(pdf_path: str, page_indices: Sequence[int], opts: dict) -> list[tuple[int, str]]:

    from pdfminer.high_level import extract_text
    from pdfminer.layout import LAParams

    laparams = None
    if not opts.get("no_laparams", False):
        kw: dict = {
            "detect_vertical": bool(opts.get("detect_vertical", False)),
            "all_texts": bool(opts.get("all_texts", False)),
        }
        for key in ("line_overlap", "char_margin", "line_margin", "word_margin", "boxes_flow"):
            val = opts.get(key)
            if val is not None:
                kw[key] = val
        laparams = LAParams(**kw)

    password = opts.get("password") or ""
    out: list[tuple[int, str]] = []
    for idx in page_indices:
        try:
            text = extract_text(pdf_path, page_numbers=[idx], password=password, laparams=laparams) or ""
        except Exception as exc:  # noqa: BLE001
            print(f"Error extracting page {idx + 1} from {pdf_path}: {exc}", file=sys.stderr)
            text = ""
        out.append((idx + 1, text))
    return out


_BACKENDS = {
    "plumber": _extract_plumber,
    "fitz": _extract_fitz,
    "pypdf": _extract_pypdf,
    "pypdf2": _extract_pypdf2,
    "pdfminer": _extract_pdfminer,
}

_THREAD_BACKENDS = {"fitz", "plumber"}


def _extract_chunk(pdf_path: str, page_indices: Sequence[int], backend: str, opts: dict) -> list[tuple[int, str]]:
    return _BACKENDS[backend](pdf_path, page_indices, opts)


def _page_count(pdf_path: str, backend: str, password: str = "") -> int:
    import fitz
    from pdfminer.pdfpage import PDFPage
    import pdfplumber
    from pypdf import PdfReader
    import PyPDF2

    if backend == "plumber":
        with pdfplumber.open(pdf_path) as pdf:
            return len(pdf.pages)

    if backend == "fitz":
        doc = fitz.open(pdf_path)
        try:
            return len(doc)
        finally:
            doc.close()

    if backend == "pypdf":
        with open(pdf_path, "rb") as fh:
            return len(PdfReader(fh).pages)

    if backend == "pypdf2":
        with open(pdf_path, "rb") as fh:
            return len(PyPDF2.PdfReader(fh).pages)

    if backend == "pdfminer":
        with open(pdf_path, "rb") as fh:
            return sum(1 for _ in PDFPage.get_pages(fh, password=password or ""))

    raise ValueError(f"Unknown backend: {backend}")


def _collect_pdfs(inputs: Sequence[str], recursive: bool = True) -> list[Path]:
    if not inputs:
        inputs = ["."]

    seen: set = set()
    result: list[Path] = []
    for item in inputs:
        path = Path(item).expanduser()
        if path.is_file():
            if path.suffix.lower() == ".pdf":
                resolved = path.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    result.append(resolved)
            else:
                print(f"Warning: {path} is not a PDF file", file=sys.stderr)
        elif path.is_dir():
            iterator = rglob(path, "*") if recursive else path.glob("*")
            for candidate in sorted(iterator):
                if candidate.is_file() and candidate.suffix.lower() == ".pdf":
                    resolved = candidate.resolve()
                    if resolved not in seen:
                        seen.add(resolved)
                        result.append(resolved)
        else:
            print(f"Warning: {path} does not exist", file=sys.stderr)
    return result


def _build_out_dir(pdf: Path, args: argparse.Namespace) -> Path:
    if args.output_dir:
        return Path(args.output_dir).expanduser() / pdf.stem
    return pdf.parent / pdf.stem


def _format_name(template: str, stem: str, page: int, total: int) -> str:
    width = max(3, len(str(total)))
    return template.format(stem=stem, page=page, total=total, w=width)


def _build_opts(args: argparse.Namespace) -> dict:
    return {
        "sort": args.sort,
        "password": args.password or "",
        "no_laparams": args.no_laparams,
        "line_overlap": args.line_overlap,
        "char_margin": args.char_margin,
        "line_margin": args.line_margin,
        "word_margin": args.word_margin,
        "boxes_flow": args.boxes_flow,
        "detect_vertical": args.detect_vertical,
        "all_texts": args.all_texts,
    }


def process_pdf(pdf: Path, args: argparse.Namespace) -> int:

    from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed

    try:
        total = _page_count(str(pdf), args.backend, args.password or "")
    except Exception as exc:  # noqa: BLE001
        print(f"Error opening PDF {pdf}: {exc}", file=sys.stderr)
        return 0

    if total == 0:
        print(f"Skipping empty PDF: {pdf}")
        return 0

    if args.page_numbers:
        page_indices = [p - 1 for p in args.page_numbers if 1 <= p <= total]
    else:
        page_indices = list(range(total))
    if args.maxpages and args.maxpages > 0:
        page_indices = page_indices[: args.maxpages]
    if not page_indices:
        print(f"Nothing to extract from {pdf.name}")
        return 0

    out_dir = _build_out_dir(pdf, args)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Processing {pdf.name} ({len(page_indices)}/{total} pages) -> {out_dir}")

    to_process: list[int] = []
    skipped = 0
    for idx in page_indices:
        name = _format_name(args.name_template, pdf.stem, idx + 1, total)
        if args.skip_existing and (out_dir / name).exists():
            skipped += 1
            continue
        to_process.append(idx)
    if skipped:
        print(f"  Skipped {skipped} existing page file(s)")
    if not to_process:
        return 0

    workers = max(1, args.workers)
    if len(to_process) <= workers:
        chunks: list[list[int]] = [[idx] for idx in to_process]
    else:
        chunk_size = max(1, (len(to_process) + workers - 1) // workers)
        chunks = [to_process[i : i + chunk_size] for i in range(0, len(to_process), chunk_size)]

    opts = _build_opts(args)

    parallel = args.parallel
    if parallel == "auto":
        parallel = "thread" if args.backend in _THREAD_BACKENDS else "process"

    results: list[tuple[int, str]] = []
    try:
        if parallel == "none" or workers == 1 or len(chunks) == 1:
            for chunk in chunks:
                results.extend(_extract_chunk(str(pdf), chunk, args.backend, opts))
        elif parallel == "thread":
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futures = [ex.submit(_extract_chunk, str(pdf), c, args.backend, opts) for c in chunks]
                for fut in as_completed(futures):
                    results.extend(fut.result())
        elif parallel == "process":
            with ProcessPoolExecutor(max_workers=workers) as ex:
                futures = [ex.submit(_extract_chunk, str(pdf), c, args.backend, opts) for c in chunks]
                for fut in as_completed(futures):
                    results.extend(fut.result())
        else:
            raise ValueError(f"Unknown parallel mode: {parallel}")
    except Exception as exc:  # noqa: BLE001
        print(f"Error processing {pdf}: {exc}", file=sys.stderr)

        if not results:
            return 0

    written = 0
    for page_1based, text in sorted(results):
        name = _format_name(args.name_template, pdf.stem, page_1based, total)
        (out_dir / name).write_text(text, encoding=args.encoding)
        written += 1
    print(f"  Wrote {written} page file(s)")
    return written


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pdf_pages_to_txt.py",
        description="Extract every PDF page into its own .txt file.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__.split("Original script equivalents", 1)[-1]
        if "Original script equivalents" in __doc__
        else None,
    )
    p.add_argument("inputs", nargs="*", help="PDF files and/or directories (default: cwd).")
    p.add_argument(
        "-b",
        "--backend",
        choices=sorted(_BACKENDS.keys()),
        default="pdfminer",
        help="PDF library backend (default: pdfminer).",
    )
    p.add_argument("-o", "--output-dir", default=None, help="Base output directory (default: <pdf_dir>/<stem>/).")
    p.add_argument("-w", "--workers", type=int, default=4, help="Number of parallel workers (default: 4).")
    p.add_argument(
        "-P",
        "--parallel",
        choices=["auto", "thread", "process", "none"],
        default="auto",
        help="Parallelism mode (default: auto — thread for fitz/plumber, process for pypdf/pypdf2/pdfminer).",
    )
    p.add_argument(
        "--name-template",
        default="page_{page:0{w}d}.txt",
        help="Output filename template. Placeholders: {stem} {page} {total} {w}. Default: page_{page:0{w}d}.txt",
    )
    p.add_argument("-e", "--encoding", default="utf-8", help="Output file encoding (default: utf-8).")
    p.add_argument("--skip-existing", action="store_true", help="Skip pages whose output file already exists.")
    p.add_argument("--no-recursive", action="store_true", help="Do not descend into subdirectories.")

    # fitz
    p.add_argument(
        "--sort", action="store_true", help="Sort text blocks top-to-bottom/left-to-right (fitz backend only)."
    )

    # pdfminer
    p.add_argument("--password", default=None, help="Password for encrypted PDFs (pdfminer backend).")
    p.add_argument("-m", "--maxpages", type=int, default=0, help="Maximum pages per PDF (0 = all).")
    p.add_argument(
        "-p", "--page-numbers", type=int, nargs="+", default=None, help="Specific 1-based page numbers to extract."
    )
    p.add_argument("--no-laparams", action="store_true", help="Disable pdfminer layout analysis.")
    p.add_argument("--line-overlap", type=float, default=0.5, help="pdfminer LAParams.line_overlap (default: 0.5).")
    p.add_argument("--char-margin", type=float, default=2.0, help="pdfminer LAParams.char_margin (default: 2.0).")
    p.add_argument("--line-margin", type=float, default=0.5, help="pdfminer LAParams.line_margin (default: 0.5).")
    p.add_argument("--word-margin", type=float, default=0.1, help="pdfminer LAParams.word_margin (default: 0.1).")
    p.add_argument("--boxes-flow", type=float, default=0.5, help="pdfminer LAParams.boxes_flow (default: 0.5).")
    p.add_argument("--detect-vertical", action="store_true", help="pdfminer LAParams.detect_vertical.")
    p.add_argument("--all-texts", action="store_true", help="pdfminer LAParams.all_texts.")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.workers < 1:
        parser.error("--workers must be >= 1")

    pdfs = _collect_pdfs(args.inputs, recursive=not args.no_recursive)
    if not pdfs:
        print("No PDF files found.", file=sys.stderr)
        return 1

    print(f"Found {len(pdfs)} PDF file(s) to process.")
    total_written = 0
    for i, pdf in enumerate(pdfs, 1):
        print(f"[{i}/{len(pdfs)}] {pdf.name}")
        total_written += process_pdf(pdf, args)
    print(f"Done. Total page files written: {total_written}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
