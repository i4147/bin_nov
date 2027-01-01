#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement ocrpdf.py, a tool that OCRs every page of a PDF with PyMuPDF in a process pool and prints the extracted text.

## Interface
- Module global _DOC: Optional[pymupdf.Document] = None, the per-worker document handle.
- def _init_worker(pdf_path: str) -> None: pool initializer; opens the PDF into _DOC.
- def _ocr_page(page_num: int) -> str: asserts _DOC is open; loads the page; builds its OCR textpage via page.get_textpage_ocr(flags=0, language="eng", dpi=300, full=True); returns page.get_text("text", textpage=that textpage).
- def extract_text(pdf_path: Path, workers: int = 4) -> str.

## Behavior and invariants
extract_text opens the document once just to read page_count (closing it), then maps _ocr_page over range(page_count) on a multiprocessing.Pool with the initializer and its initargs, and joins the page texts with newlines in page order. Every worker opens its own document instance, so pages are processed independently.
CLI (under the main guard, no main function): the PDF path comes from sys.argv[1] and print(extract_text(path, workers=4)) writes to stdout. No argument validation is performed; a missing argument raises IndexError naturally.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib typing.Optional, with multiprocessing imported inside extract_text; third-party pymupdf imported at top level. English Tesseract data must be available on the device.

## Spec Gaps
Corrupt PDFs and OCR failures propagate as exceptions; no retry or error handling is specified.
"""

from __future__ import annotations
from pathlib import Path
from typing import TYPE_CHECKING, Optional

import pymupdf


_DOC: Optional[pymupdf.Document] = None


def _init_worker(pdf_path: str) -> None:

    global _DOC
    _DOC = pymupdf.open(pdf_path)


def _ocr_page(page_num: int) -> str:

    assert _DOC is not None
    page: pymupdf.Page = _DOC.load_page(page_num)
    textpage: pymupdf.TextPage = page.get_textpage_ocr(flags=0, language="eng", dpi=300, full=True)
    return page.get_text("text", textpage=textpage)


def extract_text(pdf_path: Path, workers: int = 4) -> str:

    import multiprocessing as mp

    with pymupdf.open(str(pdf_path)) as doc:
        page_count: int = doc.page_count
    with mp.Pool(processes=workers, initializer=_init_worker, initargs=(str(pdf_path),)) as pool:
        pages: list[str] = pool.map(_ocr_page, range(page_count))
    return "\n".join(pages)


if __name__ == "__main__":
    import sys

    pdf_file = Path(sys.argv[1])
    print(extract_text(pdf_file, workers=4))
