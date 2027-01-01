#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement ppage.py, which splits PDFs into one file per page or extracts per-page text using PyMuPDF, concurrently.

## Goal
Take PDFs from the command line (or scan the current directory recursively) and, for each, either write single-page PDFs or per-page text files into an output directory, processing PDFs in parallel threads.

## Interface
- _RGLIB_SKIP_DIRS and rglob(root, pattern="*", skip_dirs=None): the shared helper contract.
- split_pdf_by_page(pdf_path: Path, output_dir: Path) -> None
- extract_text_by_page(pdf_path: Path, output_dir: Path) -> None
- process_pdfs(input_paths: list[str] | None = None, output_dir: Path | None = None, text_mode: bool = False) -> None
Entry: the __main__ block strips a -t flag from raw argv wherever it appears, passes the remaining arguments (or None when empty) as input_paths, and calls process_pdfs(input_paths=..., text_mode=...). No main() function, no argparse.

## Behavior & Invariants
- output_dir defaults to cwd/output and is created with exist_ok.
- No input paths: rglob(cwd, "*.pdf"); otherwise each path is appended when it is a file with lowercased suffix .pdf, or expanded via rglob over its *.pdf files when it is a directory.
- No PDFs found: print "No PDF files found." and return.
- Worker choice: text mode extracts, the default splits.
- Split mode: open with pymupdf as a context-managed document; for each page index build a new empty document, insert_pdf(source, from_page=i, to_page=i), and save as "{stem}_{padded}.pdf" where padded is the 1-based page number zero-filled to the width of the decimal page count; close the new document.
- Text mode: load_page(i).get_text() written as "{stem}_{padded}.txt" via dh.atomic_write (UTF-8, atomic rename).
- Concurrency: one ThreadPoolExecutor (default worker count) with one submitted task per PDF; the call returns only after all tasks finish; then print "Processing complete. Output files in: {output_dir}".
- pymupdf is imported inside the split and extract functions; concurrent.futures is imported inside process_pdfs.

## Constraints
 Stdlib: fnmatch.fnmatchcase, os, pathlib, sys, typing, concurrent.futures. External: dh.atomic_write; third-party pymupdf (open, Document.insert_pdf, Document.page_count, Document.load_page, Page.get_text, Document.save). No argparse.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
from typing import TYPE_CHECKING

from dh import atomic_write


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


def split_pdf_by_page(pdf_path: Path, output_dir: Path) -> None:

    import pymupdf

    with pymupdf.open(pdf_path) as document:
        stem: str = pdf_path.stem
        total_pages: int = document.page_count
        padding: int = len(str(total_pages))
        for page_index in range(total_pages):
            new_doc: pymupdf.Document = pymupdf.open()
            new_doc.insert_pdf(document, from_page=page_index, to_page=page_index)
            padded_num: str = str(page_index + 1).zfill(padding)
            output_path: Path = output_dir / f"{stem}_{padded_num}.pdf"
            new_doc.save(str(output_path))
            new_doc.close()


def extract_text_by_page(pdf_path: Path, output_dir: Path) -> None:

    import pymupdf

    with pymupdf.open(pdf_path) as document:
        stem: str = pdf_path.stem
        total_pages: int = document.page_count
        padding: int = len(str(total_pages))
        for page_index in range(total_pages):
            page: pymupdf.Page = document.load_page(page_index)
            text: str = page.get_text()
            padded_num: str = str(page_index + 1).zfill(padding)
            output_path: Path = output_dir / f"{stem}_{padded_num}.txt"
            atomic_write(output_path, text, encoding="utf-8")


def process_pdfs(input_paths: list[str] | None = None, output_dir: Path | None = None, text_mode: bool = False) -> None:

    from concurrent.futures import ThreadPoolExecutor

    if output_dir is None:
        output_dir = Path.cwd() / "output"
    output_dir.mkdir(exist_ok=True)
    pdf_files: list[Path] = []
    if input_paths is None or len(input_paths) == 0:
        pdf_files = list(rglob(Path.cwd(), "*.pdf"))
    else:
        for path in input_paths:
            p: Path = Path(path)
            if p.is_file() and p.suffix.lower() == ".pdf":
                pdf_files.append(p)
            elif p.is_dir():
                pdf_files.extend(rglob(p, "*.pdf"))
    if not pdf_files:
        print("No PDF files found.")
        return
    worker = extract_text_by_page if text_mode else split_pdf_by_page
    with ThreadPoolExecutor() as executor:
        for pdf_file in pdf_files:
            executor.submit(worker, pdf_file, output_dir)
    print(f"Processing complete. Output files in: {output_dir}")


if __name__ == "__main__":
    raw_args: list[str] = sys.argv[1:]
    text_mode: bool = False
    if "-t" in raw_args:
        text_mode = True
        raw_args.remove("-t")
    input_paths: list[str] | None = raw_args or None
    process_pdfs(input_paths=input_paths, text_mode=text_mode)
