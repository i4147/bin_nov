#!/data/data/com.termux/files/usr/bin/env python
"""
OCR every page of a PDF and print the extracted text. Opens the document with PyMuPDF, renders each page through its OCR text page (English, 300 dpi) in a pool of four workers and joins the page texts with newlines.

Usage:
    ocrpdf FILE.pdf

Examples:
    $ ocrpdf scan.pdf > scan.txt Runs as a script (python ocrpdf.py) in the directory it should act on; the module can also be imported.

"""

from __future__ import annotations
from typing import TYPE_CHECKING


if TYPE_CHECKING:
    from typing import Optional

    import pymupdf
from pathlib import Path


_DOC: Optional[pymupdf.Document] = None


def _init_worker(pdf_path: str) -> None:
    import pymupdf

    global _DOC
    _DOC = pymupdf.open(pdf_path)


def _ocr_page(page_num: int) -> str:
    import pymupdf

    assert _DOC is not None
    page: pymupdf.Page = _DOC.load_page(page_num)
    textpage: pymupdf.TextPage = page.get_textpage_ocr(flags=0, language="eng", dpi=300, full=True)
    return page.get_text("text", textpage=textpage)


def extract_text(pdf_path: Path, workers: int = 4) -> str:
    import multiprocessing as mp

    import pymupdf

    with pymupdf.open(str(pdf_path)) as doc:
        page_count: int = doc.page_count
    with mp.Pool(
        processes=workers,
        initializer=_init_worker,
        initargs=(str(pdf_path),),
    ) as pool:
        pages: list[str] = pool.map(_ocr_page, range(page_count))
    return "\n".join(pages)


if __name__ == "__main__":
    import sys

    pdf_file = Path(sys.argv[1])
    print(extract_text(pdf_file, workers=4))
