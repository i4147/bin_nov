#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations

import lzma
import sys
from pathlib import Path

CSS_XZ_PATH: Path = Path("/sdcard/_static/css/markdown.css.xz")
INPUT_ARG_INDEX: int = 11


def load_compressed_css(css_xz: Path) -> str:
    """Decompress an .xz stylesheet and return its text."""

    from loguru import logger

    logger.debug("Decompressing stylesheet: {}", css_xz)
    with lzma.open(css_xz, mode="rt", encoding="utf-8") as fh:
        return fh.read()


def html_to_pdf(html_path: Path, css_xz: Path = CSS_XZ_PATH) -> Path:
    """Render html_path to a PDF beside it, styled by the custom markdown CSS."""
    from loguru import logger
    from weasyprint import CSS, HTML

    if not html_path.is_file():
        msg = f"Input HTML not found: {html_path}"
        raise FileNotFoundError(msg)
    if not css_xz.is_file():
        msg = f"Stylesheet not found: {css_xz}"
        raise FileNotFoundError(msg)

    pdf_path = html_path.with_suffix(".pdf")
    css = CSS(string=load_compressed_css(css_xz), base_url=str(css_xz.parent))

    logger.info("Rendering {} -> {}", html_path, pdf_path)
    HTML(filename=str(html_path), base_url=str(html_path.parent)).write_pdf(
        target=str(pdf_path),
        stylesheets=[css],
    )
    logger.success("PDF written: {}", pdf_path)
    return pdf_path


def main() -> int:
    from loguru import logger

    if len(sys.argv) <= INPUT_ARG_INDEX:
        logger.error("Usage: {} [args 1-10 ...] <input.html> (sys.argv[{}])", sys.argv[0], INPUT_ARG_INDEX)
        return 1

    input_path = Path(sys.argv[INPUT_ARG_INDEX]).expanduser().resolve()
    try:
        html_to_pdf(input_path)
    except Exception:
        logger.exception("Conversion failed for {}", input_path)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
