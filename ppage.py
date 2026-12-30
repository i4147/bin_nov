#!/data/data/com.termux/files/usr/bin/env python

"""
Split PDFs into one file per page, or extract their text page by page. Uses PyMuPDF on the PDFs named on the command line (or below the current directory) and writes the pages concurrently; -t writes the per-page text instead of single-page PDFs.

Usage:
    ppage [pdfs ...] [-t]

Examples:
    $ ppage book.pdf $ ppage book.pdf -t Runs as a script (python ppage.py) in the directory it should act on; the module can also be imported.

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
