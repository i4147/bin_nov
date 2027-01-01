#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Merge PDF files of the current directory (or given paths) into merged.pdf, ordered by a trailing _N index.

## Interface
- def extract_index(filename: str) -> tuple: returns (int N,) when the filename ends with _N.pdf where N is digits; otherwise (infinity,), so unnumbered files sort last.
- def merge_pdfs(input_paths=None, output_file: str = "merged.pdf") -> None.
Third-party pypdf: PdfReader to read pages, PdfWriter to collect and write them; both imported inside merge_pdfs.

## Behavior
- input_paths None or empty: all *.pdf directly in the current directory.
- Otherwise each given path that is a file with suffix .pdf (case-insensitive) is taken, each directory contributes its direct *.pdf glob, and other paths are ignored.
- Sort candidates by extract_index. No candidates: print "No PDF files found." and write nothing.
- Append every page of every file, in order, to one PdfWriter; write it in bytes mode to output_file inside the current directory; print "Merged {n} files into: {path}".
- CLI: no argparse; sys.argv[1:] are the input paths (None when no arguments). Unreadable or corrupt PDFs propagate their exception (no catching).

## Constraints
; from __future__ import annotations; stdlib pathlib, re, sys; third-party pypdf only. Exit 0 on both the merged and the no-files paths.
"""

from __future__ import annotations
from pathlib import Path
import re
import sys


def extract_index(filename: str) -> tuple:
    match = re.search(r"_(\d+)\.pdf$", filename)
    if match:
        return (int(match.group(1)),)
    return (float("inf"),)


def merge_pdfs(input_paths=None, output_file: str = "merged.pdf") -> None:
    from pypdf import PdfReader, PdfWriter

    if input_paths is None or len(input_paths) == 0:
        pdf_files = sorted(Path.cwd().glob("*.pdf"), key=lambda p: extract_index(p.name))
    else:
        pdf_files = []
        for path in input_paths:
            p = Path(path)
            if p.is_file() and p.suffix.lower() == ".pdf":
                pdf_files.append(p)
            elif p.is_dir():
                pdf_files.extend(p.glob("*.pdf"))
        pdf_files = sorted(pdf_files, key=lambda p: extract_index(p.name))
    if not pdf_files:
        print("No PDF files found.")
        return
    writer = PdfWriter()
    for pdf_file in pdf_files:
        reader = PdfReader(pdf_file)
        for page in reader.pages:
            writer.add_page(page)
    output_path = Path.cwd() / output_file
    with open(output_path, "wb") as f:
        writer.write(f)
    print(f"Merged {len(pdf_files)} files into: {output_path}")


if __name__ == "__main__":
    args = sys.argv[1:] if len(sys.argv) > 1 else None
    merge_pdfs(input_paths=args)
