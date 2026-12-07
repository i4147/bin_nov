#!/data/data/com.termux/files/usr/bin/env python
# rewrite this code to use pdfminer.six as one and only backend for extracting text

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING


if TYPE_CHECKING:
    from typing import Iterator, Optional


def _extract_pages_pdfminer(pdf_path: Path) -> Iterator[str]:
    from pdfminer.high_level import extract_pages as pdfminer_extract_pages
    from pdfminer.layout import LTTextContainer

    for page_layout in pdfminer_extract_pages(str(pdf_path)):
        text = "".join(
            element.get_text()
            for element in page_layout
            if isinstance(element, LTTextContainer)
        )
        yield text


def extract_pages(pdf_path: Path) -> Iterator[str]:
    yield from _extract_pages_pdfminer(pdf_path)


def write_text(path: Path, text: str, encoding: str) -> None:
    from dh import atomic_write

    atomic_write(path, text, encoding=encoding)


def default_concat_output(pdf_path: Path) -> Path:

    return Path(str(pdf_path).replace(".pdf", ".txt"))


def default_split_output_dir(pdf_path: Path) -> Path:

    return Path(pdf_path.stem)


def concat_text(
    pdf_path: Path,
    output: Optional[Path],
    encoding: str,
    quiet: bool,
) -> int:
    if output is None:
        output = default_concat_output(pdf_path)
    text = "".join(extract_pages(pdf_path))
    write_text(output, text, encoding)
    if not quiet:
        print(f"Text extracted and saved to {output}")
    return 0


def split_text(
    pdf_path: Path,
    output_dir: Optional[Path],
    encoding: str,
    pad_width: int,
    parents: bool,
    quiet: bool,
) -> int:
    if pad_width < 1:
        msg = "--pad-width must be at least 1"
        raise ValueError(msg)
    if output_dir is None:
        output_dir = default_split_output_dir(pdf_path)
    output_dir.mkdir(parents=parents, exist_ok=True)
    for page_number, text in enumerate(
        extract_pages(pdf_path),
        start=1,
    ):
        page_str = f"{page_number:0{pad_width}d}"
        out_path = output_dir / f"{pdf_path.stem}{page_str}.txt"
        write_text(out_path, text, encoding)
        if not quiet:
            print(f"{out_path} created")
    return 0


def run_concat(args: argparse.Namespace) -> int:
    return concat_text(
        pdf_path=args.pdf,
        output=args.output,
        encoding=args.encoding,
        quiet=args.quiet,
    )


def run_split(args: argparse.Namespace) -> int:
    return split_text(
        pdf_path=args.pdf,
        output_dir=args.output_dir,
        encoding=args.encoding,
        pad_width=args.pad_width,
        parents=args.parents,
        quiet=args.quiet,
    )


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(
        prog="pdf_text_extractor.py",
        description="Extract text from PDF files using pdfminer.six.",
    )
    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
        help="Extraction mode",
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "pdf",
        type=Path,
        help="Path to the input PDF file.",
    )
    common.add_argument(
        "--encoding",
        default="utf-8",
        help="Text encoding used when writing output files. Default: utf-8",
    )
    common.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress progress messages.",
    )
    concat = subparsers.add_parser(
        "concat",
        parents=[common],
        help="Extract all pages into a single text file.",
    )
    concat.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help=("Output .txt file. Default: input path with .pdf replaced by .txt."),
    )
    concat.set_defaults(func=run_concat)
    split = subparsers.add_parser(
        "split",
        parents=[common],
        help="Extract each page into its own text file.",
    )
    split.add_argument(
        "-d",
        "--output-dir",
        type=Path,
        default=None,
        help=("Directory for per-page text files. Default: directory named after the PDF stem."),
    )
    split.add_argument(
        "--pad-width",
        type=int,
        default=3,
        help="Minimum page-number width. Default: 3 (001, 002, ...).",
    )
    split.add_argument(
        "--parents",
        action="store_true",
        help="Create parent directories for --output-dir if needed.",
    )
    split.set_defaults(func=run_split)
    return parser


def main(argv: Optional[list[str]] = None) -> int:

    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.pdf.is_file():
        parser.error(f"PDF file not found: {args.pdf}")
    try:
        return args.func(args)
    except ImportError as exc:
        print(
            f"Missing dependency: {exc}. Install with: pip install pdfminer.six",
            file=sys.stderr,
        )
        return 1
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
