#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a PDF text-extraction CLI with four selectable backends, optional per-page output files, space normalization, and password support.

## Goal
Extract the text of one or more PDF files on Termux. Default output: all pages printed to stdout joined by newline characters. With --perpage: one UTF-8 text file per page under a folder named after the PDF, written atomically.

## Interface
Extractor class:
- __init__(self, backend: str = "pymupdf", password: str = "", encoding: str = "utf-8", normalize_spaces: bool = True) -> None; backend is stored lowercased.
- extract_pages(self, pdf_path: Path) -> list[str]: one string per page in document order.
- __call__(self, pdf_path: Path) -> str: the pages joined with a newline character.
CLI (argparse):
- positional pdffiles, nargs "+".
- -p/--perpage: store_true.
- -b/--backend: default "pypdf", choices ["pymupdf", "pypdf", "pdfplumber", "pdfminer"].
- -P/--password: default "" (empty means no password).
Exit 0.

## Behavior & Invariants
- An unknown backend raises ValueError "Unsupported backend: {backend}".
- pymupdf: open the document, call authenticate(password) when a password is set, page.get_text() per page, then close.
- pypdf: PdfReader, constructed with password= only when set; page.extract_text() or "" per page.
- pdfplumber: pdfplumber.open with a password keyword only when set; page.extract_text() or "" per page.
- pdfminer: PDFResourceManager(caching=True); LAParams(detect_vertical=True, char_margin=1.0, line_margin=0.3, word_margin=0.3); iterate PDFPage.get_pages(fp, password=..., caching=True, check_extractable=True); render each page through TextConverter(codec=self.encoding, laparams=...) into a fresh StringIO.
- When normalize_spaces is set, every page has runs of consecutive spaces collapsed to a single space.
- main: nonexistent input files are skipped silently. With --perpage: out_dir = pdf.parent / pdf.stem, created with parents; page N (1-based) becomes out_dir/page_N.txt via dh.atomic_write(out_file, text, encoding="utf-8"). Otherwise print the pages joined with newline characters.

## Constraints

- stdlib: argparse, io.StringIO, pathlib, re, typing.
- Third-party, imported lazily inside extract_pages so all must be installed: pymupdf, pypdf (PdfReader), pdfplumber, pdfminer.six (converter.TextConverter, layout.LAParams, pdfinterp.PDFPageInterpreter and PDFResourceManager, pdfpage.PDFPage).
- dh.atomic_write(path, content, encoding=...) writes text to path atomically through a temp file.
- Entry: raise SystemExit(main()).
"""

from __future__ import annotations
import argparse
from io import StringIO
from pathlib import Path
import re
from typing import TYPE_CHECKING, Any

from dh import atomic_write


class Extractor(object):
    def __init__(
        self, backend: str = "pymupdf", password: str = "", encoding: str = "utf-8", normalize_spaces: bool = True
    ) -> None:
        self.backend = backend.lower()
        self.password = password
        self.encoding = encoding
        self.normalize_spaces = normalize_spaces

    def extract_pages(self, pdf_path: Path) -> list[str]:

        from pdfminer.converter import TextConverter
        from pdfminer.layout import LAParams
        from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
        from pdfminer.pdfpage import PDFPage
        import pdfplumber
        import pymupdf
        from pypdf import PdfReader

        pdf_path = Path(pdf_path)
        pages = []
        if self.backend == "pymupdf":
            doc = pymupdf.open(pdf_path)
            if self.password:
                doc.authenticate(self.password)
            for page in doc:
                pages.append(page.get_text())
            doc.close()
        elif self.backend == "pypdf":
            reader = PdfReader(pdf_path, password=self.password) if self.password else PdfReader(pdf_path)
            for page in reader.pages:
                pages.append(page.extract_text() or "")
        elif self.backend == "pdfplumber":
            kwargs: dict[str, Any] = {"password": self.password} if self.password else {}
            with pdfplumber.open(pdf_path, **kwargs) as pdf:
                for page in pdf.pages:
                    pages.append(page.extract_text() or "")
        elif self.backend == "pdfminer":
            rsrcmgr = PDFResourceManager(caching=True)
            laparams = LAParams(detect_vertical=True, char_margin=1.0, line_margin=0.3, word_margin=0.3)
            with open(pdf_path, "rb") as fp:
                for page in PDFPage.get_pages(fp, password=self.password, caching=True, check_extractable=True):
                    outfp = StringIO()
                    device = TextConverter(rsrcmgr, outfp, codec=self.encoding, laparams=laparams)
                    interpreter = PDFPageInterpreter(rsrcmgr, device)
                    interpreter.process_page(page)
                    pages.append(outfp.getvalue())
                    device.close()
                    outfp.close()
        else:
            msg = f"Unsupported backend: {self.backend}"
            raise ValueError(msg)
        if self.normalize_spaces:
            pages = [re.sub(r" +", " ", page) for page in pages]
        return pages

    def __call__(self, pdf_path: Path) -> str:
        return "\n".join(self.extract_pages(pdf_path))


def main() -> None:

    parser = argparse.ArgumentParser()
    parser.add_argument("pdffiles", nargs="+")
    parser.add_argument("-p", "--perpage", action="store_true")
    parser.add_argument("-b", "--backend", default="pypdf", choices=["pymupdf", "pypdf", "pdfplumber", "pdfminer"])
    parser.add_argument("-P", "--password", default="")
    args = parser.parse_args()
    extractor = Extractor(backend=args.backend, password=args.password)
    for fname in args.pdffiles:
        pdf_path = Path(fname)
        if not pdf_path.exists():
            continue
        pages = extractor.extract_pages(pdf_path)
        if args.perpage:
            out_dir = pdf_path.parent / pdf_path.stem
            out_dir.mkdir(parents=True, exist_ok=True)
            for idx, page_text in enumerate(pages, start=1):
                out_file = out_dir / f"page_{idx}.txt"
                atomic_write(out_file, page_text, encoding="utf-8")
        else:
            print("\n".join(pages))


if __name__ == "__main__":
    raise SystemExit(main())
