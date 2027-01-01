#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement pdftools, a Termux CLI built on PyMuPDF that extracts per-page text, splits PDFs into single-page PDFs, merges inputs, and extracts embedded images, fonts and attached files, running the per-page work in a process pool.

## Goal
Given one or more PDF files and at least one operation flag, write outputs under a base output directory (default: current directory): per-page text files, one-PDF-per-page splits, a merged PDF, or extracted resources, all in a folder named after the input stem.suited for Android/Termux with PyMuPDF doing the PDF work and parallelism hiding I/O latency.

## Interface
CLI (argparse, prog "pdftools"):
- Positional `inputs` (nargs "+", type Path, metavar "PDF"): one or more input PDFs.
- `-p` / `--per-page` (store_true): write the text of every page as separate .txt files in <stem>/.
- `-s` / `--split` (store_true): write one single-page PDF per page in <stem>/.
- `-m` / `--merge` (store_true): merge all inputs, in the order given, into merged.pdf in the output root.
- `-x` / `--extract` (store_true): extract images, fonts and attachments into <stem>/images, <stem>/fonts, <stem>/attachments.
- `-o` / `--output-dir` (type Path, default Path()): base output directory.
- Validation inside parse_args: if no operation flag is set, parser.error("choose at least one of -p, -s, -m, -x"); if dh.MAX_WORKERS is below 1, parser.error("--jobs must be at least 1").
- Exit codes: 0 when nothing failed, 1 when any input was skipped or any operation raised.

Constants: `MERGED_NAME` = "merged.pdf"; `UNSAFE` = compiled regex matching any run of characters outside A-Z a-z 0-9 . _ - (used to sanitize names).

Functions (signatures fixed):
- `count_pages(pdf_path: Path) -> int`
- `extract_one_page(job: tuple[str, int]) -> str`
- `safe_name(value: str, fallback: str) -> str`: replace UNSAFE matches with "_", strip leading/trailing "." and "_", return the fallback when the result is empty.
- `is_readable(path: Path) -> bool`
- `chunked(items: Sequence[int], parts: int) -> list[list[int]]`: split into at most `parts` contiguous chunks using ceil division, minimum chunk size 1.
- `split_one_page(job: tuple[str, int, str]) -> str`
- `scan_resources(job: tuple[str, int, int]) -> tuple[list[int], list[int]]`
- `extract_images(job: tuple[str, list[int], str]) -> int`, `extract_fonts(job: tuple[str, list[int], str]) -> int`, `extract_annotation_files(job: tuple[str, int, int, str]) -> int` (each returns the number of files written)
- `extract_embedded_files(pdf: Path, target: Path) -> int`
- `run_per_page(pdf: Path, out_root: Path, pool: ProcessPoolExecutor, jobs: int) -> int`, `run_split(...) -> int`, `run_extract(...) -> dict[str, int]`
- `merge_pdfs(pdfs: Sequence[Path], target: Path) -> int`
- `parse_args(argv: Sequence[str] | None) -> argparse.Namespace`, `main(argv: Sequence[str] | None = None) -> int`

Imports: argparse, collections.abc.Sequence, concurrent.futures.ProcessPoolExecutor, pathlib, re, sys, typing.TYPE_CHECKING, dh (MAX_WORKERS, atomic_write). Third-party `pymupdf` imported lazily inside each worker function; used as: pymupdf.open(path) context manager supporting len() and .needs_pass; document.load_page(n); page.get_text("text"); page.annots(types=[pymupdf.PDF_ANNOT_FILE_ATTACHMENT]) with annot.file_info dict and annot.get_file() bytes; document.get_page_images(n, full=True) and get_page_fonts(n, full=True) returning rows whose first item is the xref; document.extract_image(xref) giving a dict with "image" bytes and "ext"; document.extract_font(xref) giving (name, ext, kind, content); empty-document pymupdf.open() with insert_pdf(source, from_page=, to_page=) and save(target, garbage=3, deflate=True); embfile_names(), embfile_info(name) (ufilename/filename keys) and embfile_get(name). dh.atomic_write(path, data, encoding=None) writes a file atomically (bytes by default, text when encoding given).

## Behavior and Invariants
- Input filtering: each input must exist as a file and pass is_readable (opens with pymupdf, not password-protected, at least one page; any exception means unreadable). Unreadable/missing inputs print "skipped (missing, unreadable, empty or encrypted): <path>" to stderr and set the failure flag; if no usable PDFs remain, exit 1.
- Parallel model: one ProcessPoolExecutor with MAX_WORKERS workers wraps all per-PDF work; worker tasks take plain-string paths so they pickle. Per-page runs use chunksize max(1, total // (jobs * 4)).
- Per-page text (-p): create <out>/<stem>/, extract each page's text (trailing form-feed characters stripped), and atomically write "<stem>_page_<N>.txt" with N starting at 1 and zero-padded to the width of the page count; print "<name>: text of N pages -> <folder>".
- Split (-s): one PDF per page via insert_pdf(from_page=n, to_page=n) saved with garbage=3 and deflate, named like the text files but .pdf; print the split summary line.
- Extract (-x): first scan pages in parallel (pages split into jobs*2 ranges) to collect image and font xrefs (union across the document, xref 0 discarded, sorted), then extract images ("<stem>/images/image_<xref:06d>.<ext>", ext defaulting to "bin"), fonts ("<stem>/fonts/<sanitized font name>_<xref:06d>.<ext>", skipping empty content or ext "n/a"), plus attachments: annotation file-attachment annots written as "page<NNNN>_<index:02d>_<sanitized filename>" and document-level embedded files written as "embedded_<index:03d>_<sanitized name>" (embedded extraction runs in the parent process). Image/font xref extraction failures are skipped silently. Counts are reported as "images=N, fonts=N, attachments=N" with a summary print per PDF; empty output folders are removed (each subfolder, then the stem folder if it ends up empty).
- Merge (-m): runs after the per-PDF loop, appending every usable input in order into <output-dir>/merged.pdf, saved with garbage=3 and deflate; prints "merged N files (P pages) -> <target>".
- Error containment: exceptions during a PDF's operations print "<name>: failed: <error>" to stderr and mark failure but do not stop other PDFs; merge failures print "merge failed: <error>".
- Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, stdlib + dh + pymupdf only, main-guard entry raising SystemExit(main()).
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING

from dh import MAX_WORKERS, atomic_write


MERGED_NAME: str = "merged.pdf"
UNSAFE: re.Pattern[str] = re.compile(r"[^A-Za-z0-9._-]+")


def count_pages(pdf_path: Path) -> int:

    import pymupdf

    with pymupdf.open(pdf_path) as document:
        return len(document)


def extract_one_page(job: tuple[str, int]) -> str:

    import pymupdf

    pdf_name, page_number = job
    with pymupdf.open(pdf_name) as document:
        page = document.load_page(page_number)
        return page.get_text("text").rstrip("\f")


def safe_name(value: str, fallback: str) -> str:
    cleaned = UNSAFE.sub("_", value).strip("._")
    return cleaned or fallback


def is_readable(path: Path) -> bool:

    import pymupdf

    try:
        with pymupdf.open(path) as document:
            return not document.needs_pass and len(document) > 0
    except Exception:
        return False


def chunked(items: Sequence[int], parts: int) -> list[list[int]]:
    size = max(1, -(-len(items) // max(1, parts)))
    return [list(items[i : i + size]) for i in range(0, len(items), size)]


def split_one_page(job: tuple[str, int, str]) -> str:

    import pymupdf

    pdf_name, page_number, target = job
    with pymupdf.open(pdf_name) as source, pymupdf.open() as output:
        output.insert_pdf(source, from_page=page_number, to_page=page_number)
        output.save(target, garbage=3, deflate=True)
    return target


def scan_resources(job: tuple[str, int, int]) -> tuple[list[int], list[int]]:

    import pymupdf

    pdf_name, start, end = job
    images: set[int] = set()
    fonts: set[int] = set()
    with pymupdf.open(pdf_name) as document:
        for number in range(start, end):
            images.update(item[0] for item in document.get_page_images(number, full=True))
            fonts.update(item[0] for item in document.get_page_fonts(number, full=True))
    images.discard(0)
    fonts.discard(0)
    return sorted(images), sorted(fonts)


def extract_images(job: tuple[str, list[int], str]) -> int:

    import pymupdf

    pdf_name, xrefs, target = job
    folder = Path(target)
    saved = 0
    with pymupdf.open(pdf_name) as document:
        for xref in xrefs:
            try:
                info = document.extract_image(xref)
            except (RuntimeError, ValueError):
                continue
            if not info or not info.get("image"):
                continue
            ext = str(info.get("ext") or "bin")
            atomic_write((folder / f"image_{xref:06d}.{ext}"), info["image"])
            saved += 1
    return saved


def extract_fonts(job: tuple[str, list[int], str]) -> int:

    import pymupdf

    pdf_name, xrefs, target = job
    folder = Path(target)
    saved = 0
    with pymupdf.open(pdf_name) as document:
        for xref in xrefs:
            try:
                name, ext, _kind, content = document.extract_font(xref)
            except (RuntimeError, ValueError):
                continue
            if not content or ext == "n/a":
                continue
            atomic_write((folder / f"{safe_name(str(name), 'font')}_{xref:06d}.{ext}"), content)
            saved += 1
    return saved


def extract_annotation_files(job: tuple[str, int, int, str]) -> int:

    import pymupdf

    pdf_name, start, end, target = job
    folder = Path(target)
    saved = 0
    with pymupdf.open(pdf_name) as document:
        for number in range(start, end):
            page = document.load_page(number)
            for index, annot in enumerate(page.annots(types=[pymupdf.PDF_ANNOT_FILE_ATTACHMENT])):
                try:
                    info = annot.file_info
                    content = annot.get_file()
                except (RuntimeError, ValueError):
                    continue
                filename = safe_name(str(info.get("filename") or ""), "attachment")
                atomic_write((folder / f"page{number + 1:04d}_{index:02d}_{filename}"), content)
                saved += 1
    return saved


def extract_embedded_files(pdf: Path, target: Path) -> int:

    import pymupdf

    saved = 0
    with pymupdf.open(pdf) as document:
        for index, name in enumerate(document.embfile_names()):
            info = document.embfile_info(name)
            raw_name = str(info.get("ufilename") or info.get("filename") or name)
            filename = safe_name(raw_name, f"embedded_{index}")
            atomic_write((target / f"embedded_{index:03d}_{filename}"), document.embfile_get(name))
            saved += 1
    return saved


def run_per_page(pdf: Path, out_root: Path, pool: ProcessPoolExecutor, jobs: int) -> int:

    total = count_pages(pdf)
    width = len(str(total))
    folder = out_root / pdf.stem
    folder.mkdir(parents=True, exist_ok=True)
    tasks = [(str(pdf), number) for number in range(total)]
    chunksize = max(1, total // (jobs * 4))
    results = pool.map(extract_one_page, tasks, chunksize=chunksize)
    for number, text in enumerate(results, start=1):
        atomic_write((folder / f"{pdf.stem}_page_{number:0{width}d}.txt"), text, encoding="utf-8")
    return total


def run_split(pdf: Path, out_root: Path, pool: ProcessPoolExecutor, jobs: int) -> int:
    total = count_pages(pdf)
    width = len(str(total))
    folder = out_root / pdf.stem
    folder.mkdir(parents=True, exist_ok=True)
    tasks = [(str(pdf), number, str(folder / f"{pdf.stem}_page_{number + 1:0{width}d}.pdf")) for number in range(total)]
    chunksize = max(1, total // (jobs * 4))
    for _ in pool.map(split_one_page, tasks, chunksize=chunksize):
        pass
    return total


def run_extract(pdf: Path, out_root: Path, pool: ProcessPoolExecutor, jobs: int) -> dict[str, int]:

    total = count_pages(pdf)
    base = out_root / pdf.stem
    folders: dict[str, Path] = {name: base / name for name in ("images", "fonts", "attachments")}
    for folder in folders.values():
        folder.mkdir(parents=True, exist_ok=True)
    ranges = [(part[0], part[-1] + 1) for part in chunked(range(total), jobs * 2)]
    image_xrefs: set[int] = set()
    font_xrefs: set[int] = set()
    for images, fonts in pool.map(scan_resources, [(str(pdf), start, end) for start, end in ranges]):
        image_xrefs.update(images)
        font_xrefs.update(fonts)
    image_jobs = [(str(pdf), part, str(folders["images"])) for part in chunked(sorted(image_xrefs), jobs)]
    font_jobs = [(str(pdf), part, str(folders["fonts"])) for part in chunked(sorted(font_xrefs), jobs)]
    annot_jobs = [(str(pdf), start, end, str(folders["attachments"])) for start, end in ranges]
    counts: dict[str, int] = {
        "images": sum(pool.map(extract_images, image_jobs)),
        "fonts": sum(pool.map(extract_fonts, font_jobs)),
        "attachments": extract_embedded_files(pdf, folders["attachments"])
        + sum(pool.map(extract_annotation_files, annot_jobs)),
    }
    for folder in folders.values():
        if not any(folder.iterdir()):
            folder.rmdir()
    if not any(base.iterdir()):
        base.rmdir()
    return counts


def merge_pdfs(pdfs: Sequence[Path], target: Path) -> int:

    import pymupdf

    target.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as merged:
        for pdf in pdfs:
            with pymupdf.open(pdf) as source:
                merged.insert_pdf(source)
        merged.save(target, garbage=3, deflate=True)
        return len(merged)


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:

    parser = argparse.ArgumentParser(
        prog="pdftools",
        description="PDF utilities built on PyMuPDF: text extraction, split, merge and object extraction.",
    )
    parser.add_argument("inputs", nargs="+", type=Path, metavar="PDF", help="one or more input PDF files")
    parser.add_argument(
        "-p",
        "--per-page",
        action="store_true",
        help="extract the text of every page into separate .txt files in a folder named after the input stem",
    )
    parser.add_argument(
        "-s",
        "--split",
        action="store_true",
        help="split every input into one PDF per page, in a folder named after the input stem",
    )
    parser.add_argument(
        "-m", "--merge", action="store_true", help=f"merge all inputs, in the order given, into {MERGED_NAME}"
    )
    parser.add_argument(
        "-x",
        "--extract",
        action="store_true",
        help="extract embedded images, fonts and attached files into <stem>/images, fonts and attachments",
    )
    parser.add_argument("-o", "--output-dir", type=Path, default=Path(), help="base output directory")
    args = parser.parse_args(argv)
    if not (args.per_page or args.split or args.merge or args.extract):
        parser.error("choose at least one of -p, -s, -m, -x")
    if MAX_WORKERS < 1:
        parser.error("--jobs must be at least 1")
    return args


def main(argv: Sequence[str] | None = None) -> int:

    args = parse_args(argv)
    failed = False
    pdfs: list[Path] = []
    for path in args.inputs:
        if path.is_file() and is_readable(path):
            pdfs.append(path)
        else:
            print(f"skipped (missing, unreadable, empty or encrypted): {path}", file=sys.stderr)
            failed = True
    if not pdfs:
        return 1
    out_root: Path = args.output_dir
    out_root.mkdir(parents=True, exist_ok=True)
    jobs: int = MAX_WORKERS
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for pdf in pdfs:
            try:
                if args.per_page:
                    pages = run_per_page(pdf, out_root, pool, jobs)
                    print(f"{pdf.name}: text of {pages} pages -> {out_root / pdf.stem}")
                if args.split:
                    pages = run_split(pdf, out_root, pool, jobs)
                    print(f"{pdf.name}: split into {pages} pdf files -> {out_root / pdf.stem}")
                if args.extract:
                    counts = run_extract(pdf, out_root, pool, jobs)
                    summary = ", ".join(f"{name}={count}" for name, count in counts.items())
                    print(f"{pdf.name}: extracted {summary} -> {out_root / pdf.stem}")
            except Exception as error:
                print(f"{pdf.name}: failed: {error}", file=sys.stderr)
                failed = True
    if args.merge:
        try:
            target = out_root / MERGED_NAME
            pages = merge_pdfs(pdfs, target)
            print(f"merged {len(pdfs)} files ({pages} pages) -> {target}")
        except Exception as error:
            print(f"merge failed: {error}", file=sys.stderr)
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
