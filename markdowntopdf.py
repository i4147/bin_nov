#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Markdown-to-PDF batch converter built on python-markdown and WeasyPrint with a thread pool, extension extras, JSON extension configuration, and xz-compressed CSS support.

## Interface
Constants:
- MARKDOWN_BASE_EXT: ["markdown.extensions.tables", "pymdownx.magiclink", "pymdownx.betterem", "pymdownx.superfences"].
- DEFAULT_CSS: Path("/sdcard/_static/css/markdown.css.xz").
- ValidationError(Exception).

Functions:
- md2pdf(pdf, raw=None, md=None, css=None, base_url=None, extras=None, extras_config=None) -> None.
- parse_config(config: str): a json.loads wrapper returning the parsed value.
- _convert_one(md_path: Path, pdf_path: Path, css=None, extras=None, extras_config=None) -> None: calls md2pdf with md set to the path, base_url Path.cwd(), and extras normalized.
- convert_batch(workers: int, md_files: Sequence[Path], pdf=None, css=None, extras=None, extras_config=None) -> None.
- main() -> None.

CLI: prog "md2pdf", usage "python md2pdf.py readme.md"; positionals md (nargs "*", Markdown input files); -o/--output (PDF output file, only with a single input); -c/--css (CSS file, .xz supported); -e/--extras (nargs "*", extra markdown extensions); -C/--config (JSON configuration for extensions).

## Behavior & Invariants
- md2pdf: when md is given, its text is read and used as raw; empty content raises ValidationError("No markdown content to process (empty file or raw string)"). The HTML is rendered with markdown(raw, extensions=MARKDOWN_BASE_EXT plus the extra names, extension_configs=extras_config or {}); falsy or empty extras become an empty list. base_url defaults to Path.cwd(). CSS handling: a path with suffix .xz is decompressed with lzma in text mode UTF-8 and passed as CSS(string=..., base_url=<css parent dir>); anything else becomes CSS(filename=...). Finally write_pdf(pdf, stylesheets=styles).
- parse_config: a JSONDecodeError is re-raised as ValidationError("Invalid input configuration string (should be valid JSON)"), chained from the original.
- convert_batch: a ThreadPoolExecutor with the given worker count; each md file gets a sibling .pdf when pdf is None, otherwise the single given pdf path; all futures are awaited via result() so worker exceptions surface; it prints "🚀 Output files generated in <elapsed seconds, 3 decimals>s".
- main: no inputs prints "🤷‍♂️ No markdown input file. See --help" and exits 2; -o together with more than one input prints "❌ PDF output option --output/-o cannot be used with multiple input." and exits 2. CSS: the -c value, else DEFAULT_CSS when it exists, else none; prints "💅 CSS file: <path>" when set. Extras print as "🔧 Extras: <list>" when given; -C is parsed with parse_config and printed as "🔧 Configuration: <parsed>". Then convert_batch(dh.MAX_WORKERS, files, ...) runs.
- loguru, markdown, and weasyprint (CSS and HTML classes) are imported lazily inside md2pdf; ThreadPoolExecutor lazily inside convert_batch.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: argparse, json, lzma, pathlib, sys, time, typing; concurrent.futures imported lazily. Third-party: markdown, weasyprint, the pymdownx extension package (referenced by extension name), loguru. External: dh.MAX_WORKERS (an int thread count).
"""

from __future__ import annotations
import argparse
import json
import lzma
from pathlib import Path
import sys
from time import time
from typing import TYPE_CHECKING, Any, Sequence

from dh import MAX_WORKERS


MARKDOWN_BASE_EXT: list[str] = [
    "markdown.extensions.tables",
    "pymdownx.magiclink",
    "pymdownx.betterem",
    "pymdownx.superfences",
]
DEFAULT_CSS: Path = Path("/sdcard/_static/css/markdown.css.xz")


class ValidationError(Exception):
    pass


def md2pdf(
    pdf: Any,
    raw: str | None = None,
    md: str | Path | None = None,
    css: str | Path | None = None,
    base_url: str | Path | None = None,
    extras: Sequence[Any] | None = None,
    extras_config: Any = None,
) -> None:

    from loguru import logger
    from markdown import markdown
    from weasyprint import CSS, HTML

    extras_config = extras_config or {}
    extras = extras if extras and len(extras) else []
    if md:
        md_path_obj = Path(md)
        logger.debug("Reading markdown content from file {}", md_path_obj)
        raw = md_path_obj.read_text()
    if raw is None or not len(raw):
        msg = "No markdown content to process (empty file or raw string)"
        raise ValidationError(msg)
    extensions = MARKDOWN_BASE_EXT + list(extras)
    raw_html = markdown(raw, extensions=extensions, extension_configs=extras_config)
    if base_url is None:
        base_url = Path.cwd()
    html = HTML(string=raw_html, base_url=str(base_url))
    styles = []
    if css:
        css_path = Path(css)
        if css_path.suffix == ".xz":
            with lzma.open(css_path, "rt", encoding="utf-8") as f:
                css_text = f.read()
            styles.append(CSS(string=css_text, base_url=str(css_path.parent)))
        else:
            styles.append(CSS(filename=str(css_path)))
    html.write_pdf(pdf, stylesheets=styles)


def parse_config(config: str):

    try:
        parsed = json.loads(config)
    except json.decoder.JSONDecodeError as err:
        msg = "Invalid input configuration string (should be valid JSON)"
        raise ValidationError(msg) from err
    return parsed


def _convert_one(md_path: Path, pdf_path: Path, css: Any = None, extras: Any = None, extras_config: Any = None) -> None:
    md2pdf(pdf_path, md=str(md_path), css=css, base_url=Path.cwd(), extras=extras or None, extras_config=extras_config)


def convert_batch(
    workers: int,
    md_files: Sequence[Path],
    pdf: Any = None,
    css: Any = None,
    extras: Any = None,
    extras_config: Any = None,
) -> None:

    from concurrent.futures import ThreadPoolExecutor

    started_at = time()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = []
        for md_path in md_files:
            pdf_path = md_path.with_suffix(".pdf") if pdf is None else pdf
            futures.append(pool.submit(_convert_one, md_path, pdf_path, css, extras, extras_config))
        for f in futures:
            f.result()
    print(f"🚀 Output files generated in {(time() - started_at):.3f}s")


def main() -> None:

    parser = argparse.ArgumentParser(prog="md2pdf", usage="python md2pdf.py readme.md")
    parser.add_argument("md", nargs="*", help="Markdown input file(s)")
    parser.add_argument("-o", "--output", help="PDF output file (only with single input)")
    parser.add_argument("-c", "--css", help="CSS file to style the PDF (supports .xz)")
    parser.add_argument("-e", "--extras", nargs="*", help="Extra markdown extensions")
    parser.add_argument("-C", "--config", help="JSON configuration for extensions")
    args = parser.parse_args()
    if not args.md:
        print("🤷‍♂️ No markdown input file. See `--help`")
        sys.exit(2)
    md_files = [Path(f) for f in args.md]
    pdf = Path(args.output) if args.output else None
    if pdf is not None and len(md_files) > 1:
        print("❌ PDF output option `--output/-o` cannot be used with multiple input.")
        sys.exit(2)
    if args.css:
        css = Path(args.css)
    else:
        css = DEFAULT_CSS if DEFAULT_CSS.exists() else None
    if css:
        print(f"💅 CSS file: {css}")
    extras = args.extras or None
    if extras:
        print(f"🔧 Extras: {extras}")
    extras_config = None
    if args.config:
        extras_config = parse_config(args.config)
        print(f"🔧 Configuration: {extras_config}")
    convert_batch(MAX_WORKERS, md_files, pdf, css, extras, extras_config)


if __name__ == "__main__":
    raise SystemExit(main())
