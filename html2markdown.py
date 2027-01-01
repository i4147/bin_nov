#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI that converts HTML files to Markdown or plain text (batch, parallel, in place) and fetches a URL as text, optionally rendering JavaScript with a headless browser.

## Goal

Three subcommands: `to-md` batch-converts HTML files to sibling .md files using the best available conversion engine; `to-text` strips tags to plain .txt files with the stdlib parser only; `fetch` downloads a URL and emits its text (with optional JS rendering and PNG screenshot). Designed for Android/Termux; heavy third-party converters are optional and imported lazily so the stdlib-only paths work without them.

## Interface

Constants: `HTML_SUFFIXES` frozenset {.html, .htm, .xhtml, .xhtm}; `SKIP_TAGS` frozenset {script, style, noscript, template, head}; `BLOCK_TAGS` frozenset of common block-level tags (address, article, aside, blockquote, br, dd, div, dl, dt, fieldset, figcaption, figure, footer, form, h1-h6, header, hr, li, main, nav, ol, p, pre, section, table, td, th, tr, ul); a compiled pattern collapsing runs of three or more newlines to exactly two; `_RGLIB_SKIP_DIRS` heavy-directory skip set.

Class `TextExtractor(html.parser.HTMLParser)` with `__init__(self, markdown: bool = False)` (convert_charrefs=True) and `get_text() -> str`; it tracks a skip depth for SKIP_TAGS, emits markdown headings (two newlines then # repeated for h1-h6), a "- " bullet for li, a newline for BLOCK_TAGS start/end and self-closing, and only non-blank data. `get_text` collapses per-line whitespace, collapses blank-line runs, strips, and appends exactly one trailing newline (empty string if nothing).

Functions: `html_to_text(source: str, markdown: bool = False) -> str` (feed+close+get_text); `clean_with_soup(source: str, keep_forms: bool) -> str` (BeautifulSoup html.parser; decompose script, style, nav, footer, aside, iframe, noscript, plus form unless keep_forms); `main_content(source: str) -> str` (readability Document summary html); `convert_engine(source, engine, keep_forms, only_main, command, source_path) -> str`; `pick_engine(requested: str) -> str` (auto: first installed of trafilatura, html_to_markdown, html2text, markdownify via importlib.util.find_spec, else "text"); `convert_one(job: tuple[Path, str, bool, bool, str, bool]) -> tuple[Path, bool, str]`; `find_html(inputs: Sequence[Path], recursive: bool) -> list[Path]` (default root cwd; files pass through; dirs scanned with rglob or iterdir; suffix-match lowercase; deduplicated, sorted); `run_batch(files, engine, args) -> int`; `cmd_to_md`, `cmd_to_text`, `fetch_plain(url) -> str`, `cmd_fetch`, `write_fetch(args, text) -> None`, `build_parser() -> argparse.ArgumentParser`, `main(argv: Sequence[str] | None = None) -> int`.

## Behavior and Invariants

CLI (subcommands required, dispatch via `args.handler`, module guard raises SystemExit): `to-md`: paths nargs "*" type Path; `-e/--engine` choices auto/trafilatura/html_to_markdown/html2text/markdownify/command/text default auto; `-c/--command` default "rhtml2md"; `-m/--main-content` (readability pre-extract); `-k/--keep-forms`; `-r/--remove-original` (delete HTML only after a successful write); `-n` sets recursive False (default True). `to-text`: paths; `-o/--out-dir` Path default None (default destination beside source); `-r`; `-N` non-recursive. `fetch`: positional url; `-o/--output` Path default None (default: print to stdout); `-R/--render` (pyppeteer); `-s/--screenshot` Path (PNG saved only with --render).

Engine semantics: trafilatura extract with markdown output, links/images/tables on, fallback off, falling back to the markdownify engine on empty result; html_to_markdown after soup-cleaning with Options(extract_headers/links/images True, structured data False, github_flavored True); html2text with links/images/tables kept and body_width 0; markdownify plain; command runs `[command, source_path]` with captured output and check=True (a nonzero exit surfaces as a failure); text uses the markdown-mode stdlib extractor. Unknown engine raises AssertionError.

to-md pipeline: convert_one returns (path, success, note); skips when the .md target exists (note "skipped (md exists)", counted as success); reads source utf-8 errors-ignore; failures catch ImportError, subprocess.CalledProcessError, OSError and report "TypeName: message"; empty markdown fails ("no content extracted"); writes via `dh.atomic_write(dest, text, encoding="utf-8")` guaranteeing a trailing newline, then optionally unlinks the source. run_batch uses a ProcessPoolExecutor with max(1, dh.MAX_WORKERS) and pool.map (order preserved), prints "OK/FAIL <name> <note>" per file, then "Conversion complete: ok/total (engine=...)" and returns 0 only if all succeeded, else 1. "No HTML files found." returns 0.

to-text: sequential, reads utf-8 errors-replace, skips empty results, destination is out_dir/stem.txt or sibling .txt, creates parent dirs, atomic write, optional original removal, prints "<name> -> <dest>" lines and a final count; always exit 0.

fetch: plain mode uses urllib.request with User-Agent "html-to-markdown-tool", 30 second timeout, utf-8 replace decode, then stdlib text extraction; output written or printed with a "Wrote <path> (N chars)" note. Render mode launches pyppeteer with --no-sandbox, navigates, optionally screenshots to the given path, extracts document.body.textContent (force expression), closes the browser, and writes that raw text (no tag stripping). If pyppeteer is not installed, warn on stderr and fall back to plain fetch.

## Constraints

Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`. Stdlib: argparse, asyncio, html.parser, importlib.util, fnmatch, os, pathlib, re, subprocess, sys, urllib.request, concurrent.futures. Third-party (all optional, imported inside functions, never at module import time): bs4.BeautifulSoup, readability.Document, trafilatura.extract, html2text.HTML2Text, html_to_markdown.{Options, convert}, markdownify.markdownify, pyppeteer.launch. Device helpers: `dh.MAX_WORKERS` (int) and `dh.atomic_write(path, text, encoding="utf-8")`. Keep the scandir-based rglob, lazy imports, and picklable module-level convert_one.

## Known Issues

The original wrapped a no-op statement in try/except ImportError for pyppeteer, so a missing pyppeteer crashed at function entry instead of falling back. Correct behavior: probe pyppeteer availability (try the import, catch ImportError), warn on stderr ("--render needs pyppeteer... Falling back to plain fetch") and use fetch_plain when unavailable.
"""

from __future__ import annotations
import argparse
import asyncio
from collections.abc import Sequence
from fnmatch import fnmatchcase
import html.parser
import importlib.util
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import TYPE_CHECKING

from dh import MAX_WORKERS, atomic_write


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


HTML_SUFFIXES: frozenset[str] = frozenset({".html", ".htm", ".xhtml", ".xhtm"})
SKIP_TAGS: frozenset[str] = frozenset({"script", "style", "noscript", "template", "head"})
BLOCK_TAGS: frozenset[str] = frozenset({
    "address",
    "article",
    "aside",
    "blockquote",
    "br",
    "dd",
    "div",
    "dl",
    "dt",
    "fieldset",
    "figcaption",
    "figure",
    "footer",
    "form",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "hr",
    "li",
    "main",
    "nav",
    "ol",
    "p",
    "pre",
    "section",
    "table",
    "td",
    "th",
    "tr",
    "ul",
})
BLANK_RUN: re.Pattern[str] = re.compile(r"\n{3,}")


class TextExtractor(html.parser.HTMLParser):
    def __init__(self, markdown: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self._markdown: bool = markdown
        self._skip_depth: int = 0
        self._heading: int = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if self._markdown and len(tag) == 2 and tag[0] == "h" and tag[1].isdigit():
            self._heading = int(tag[1])
            self._parts.append("\n\n" + "#" * self._heading + " ")
        elif self._markdown and tag == "li":
            self._parts.append("\n- ")
        elif tag in BLOCK_TAGS:
            self._parts.append("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in BLOCK_TAGS and not self._skip_depth:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if self._heading and tag == f"h{self._heading}":
            self._heading = 0
            self._parts.append("\n")
        elif tag in BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip_depth and data.strip():
            self._parts.append(data)

    def get_text(self) -> str:
        text: str = "".join(self._parts)
        lines: list[str] = [" ".join(line.split()) for line in text.splitlines()]
        joined: str = BLANK_RUN.sub("\n\n", "\n".join(lines)).strip()
        return joined + "\n" if joined else ""


def html_to_text(source: str, markdown: bool = False) -> str:
    parser = TextExtractor(markdown=markdown)
    parser.feed(source)
    parser.close()
    return parser.get_text()


def clean_with_soup(source: str, keep_forms: bool) -> str:

    from bs4 import BeautifulSoup

    soup = BeautifulSoup(source, "html.parser")
    doomed: list[str] = ["script", "style", "nav", "footer", "aside", "iframe", "noscript"]
    if not keep_forms:
        doomed.append("form")
    for tag in soup.find_all(doomed):
        tag.decompose()
    return str(soup)


def main_content(source: str) -> str:

    from readability import Document

    return str(Document(source).summary())


def convert_engine(source: str, engine: str, keep_forms: bool, only_main: bool, command: str, source_path: Path) -> str:

    import html2text
    from html_to_markdown import Options, convert
    from markdownify import markdownify
    import trafilatura

    body: str = main_content(source) if only_main else source
    if engine == "trafilatura":
        result: str | None = trafilatura.extract(
            body,
            output_format="markdown",
            include_links=True,
            include_images=True,
            include_tables=True,
            no_fallback=False,
        )
        return result or convert_engine(body, "markdownify", keep_forms, False, command, source_path)
    if engine == "html_to_markdown":
        cleaned: str = clean_with_soup(body, keep_forms)
        options = Options(
            extract_headers=True,
            extract_links=True,
            extract_images=True,
            extract_structured_data=False,
            github_flavored=True,
        )
        return BLANK_RUN.sub("\n\n", str(convert(cleaned, options=options)))
    if engine == "html2text":
        handler = html2text.HTML2Text()
        handler.ignore_links = False
        handler.ignore_images = False
        handler.ignore_tables = False
        handler.body_width = 0
        return handler.handle(body)
    if engine == "markdownify":
        return str(markdownify(body))
    if engine == "command":
        proc = subprocess.run([command, str(source_path)], capture_output=True, text=True, check=True)
        return proc.stdout
    if engine == "text":
        return html_to_text(body, markdown=True)
    msg = f"unhandled engine {engine}"
    raise AssertionError(msg)


def pick_engine(requested: str) -> str:

    if requested != "auto":
        return requested
    candidates: list[tuple[str, str]] = [
        ("trafilatura", "trafilatura"),
        ("html_to_markdown", "html_to_markdown"),
        ("html2text", "html2text"),
        ("markdownify", "markdownify"),
    ]

    for module, engine in candidates:
        if importlib.util.find_spec(module) is not None:
            return engine
    return "text"


def convert_one(job: tuple[Path, str, bool, bool, str, bool]) -> tuple[Path, bool, str]:

    path, engine, keep_forms, only_main, command, remove_original = job
    dest: Path = path.with_suffix(".md")
    if dest.exists():
        return path, True, "skipped (md exists)"
    try:
        markdown: str = convert_engine(
            path.read_text(encoding="utf-8", errors="ignore"), engine, keep_forms, only_main, command, path
        )
    except (ImportError, subprocess.CalledProcessError, OSError) as exc:
        return path, False, f"{type(exc).__name__}: {exc}"
    if not markdown.strip():
        return path, False, "no content extracted"
    atomic_write(dest, markdown if markdown.endswith("\n") else markdown + "\n", encoding="utf-8")
    if remove_original:
        path.unlink()
    return path, True, f"-> {dest.name}"


def find_html(inputs: Sequence[Path], recursive: bool) -> list[Path]:

    roots: list[Path] = list(inputs) or [Path.cwd()]
    found: set[Path] = set()
    for root in roots:
        if root.is_file():
            found.add(root)
        elif root.is_dir():
            candidates = rglob(root, "*") if recursive else root.iterdir()
            found.update(p for p in candidates if p.is_file() and p.suffix.lower() in HTML_SUFFIXES)
    return sorted(found)


def run_batch(files: list[Path], engine: str, args: argparse.Namespace) -> int:

    from concurrent.futures import ProcessPoolExecutor

    jobs: list[tuple[Path, str, bool, bool, str, bool]] = [
        (p, engine, args.keep_forms, args.main_content, args.command, args.remove_original) for p in files
    ]
    ok: int = 0
    with ProcessPoolExecutor(max_workers=max(1, MAX_WORKERS)) as pool:
        for path, success, note in pool.map(convert_one, jobs):
            ok += 1 if success else 0
            print(f"{'OK ' if success else 'FAIL'} {path.name} {note}")
    print(f"Conversion complete: {ok}/{len(files)} (engine={engine})")
    return 0 if ok == len(files) else 1


def cmd_to_md(args: argparse.Namespace) -> int:

    files: list[Path] = find_html(args.paths, args.recursive)
    if not files:
        print("No HTML files found.")
        return 0
    return run_batch(files, pick_engine(args.engine), args)


def cmd_to_text(args: argparse.Namespace) -> int:

    files: list[Path] = find_html(args.paths, args.recursive)
    count: int = 0
    for path in files:
        text: str = html_to_text(path.read_text(encoding="utf-8", errors="replace"))
        if not text:
            continue
        dest: Path = (args.out_dir / f"{path.stem}.txt") if args.out_dir else path.with_suffix(".txt")
        dest.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(dest, text, encoding="utf-8")
        print(f"{path.name} -> {dest}")
        count += 1
        if args.remove_original:
            path.unlink()
    print(f"Converted {count} file(s) to text.")
    return 0


def fetch_plain(url: str) -> str:

    import urllib.request

    request = urllib.request.Request(url, headers={"User-Agent": "html-to-markdown-tool"})
    with urllib.request.urlopen(request, timeout=30) as response:
        source: str = response.read().decode("utf-8", errors="replace")
    return html_to_text(source)


def cmd_fetch(args: argparse.Namespace) -> int:

    from pyppeteer import launch

    if args.render:
        try:
            pass
        except ImportError:
            print(
                "Error: --render needs pyppeteer (pip install pyppeteer). Falling back to plain fetch.", file=sys.stderr
            )
        else:

            async def render() -> str:
                browser = await launch(args=["--no-sandbox"])
                page = await browser.newPage()
                await page.goto(args.url)
                if args.screenshot is not None:
                    await page.screenshot({"path": str(args.screenshot)})
                text: str = str(await page.evaluate("document.body.textContent", force_expr=True))
                await browser.close()
                return text

            write_fetch(args, asyncio.run(render()))
            return 0
    write_fetch(args, fetch_plain(args.url))
    return 0


def write_fetch(args: argparse.Namespace, text: str) -> None:

    if args.output is not None:
        atomic_write(args.output, text, encoding="utf-8")
        print(f"Wrote {args.output} ({len(text)} chars)")
    else:
        print(text)


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(description="HTML -> Markdown/text conversion.")
    sub = parser.add_subparsers(dest="command", required=True)
    md = sub.add_parser("to-md", help="Convert HTML files to Markdown")
    md.add_argument("paths", nargs="*", type=Path, help="Files or dirs (default: .)")
    md.add_argument(
        "-e",
        "--engine",
        choices=("auto", "trafilatura", "html_to_markdown", "html2text", "markdownify", "command", "text"),
        default="auto",
    )
    md.add_argument("-c", "--command", default="rhtml2md", help="External converter (htm2md default)")
    md.add_argument(
        "-m", "--main-content", action="store_true", help="Readability-extract first (needs readability-lxml)"
    )
    md.add_argument("-k", "--keep-forms", action="store_true", help="Keep <form> (html_to_markdown engine)")
    md.add_argument("-r", "--remove-original", action="store_true", help="Delete HTML after success")
    md.add_argument("-n", "--no-recursive", dest="recursive", action="store_false")
    md.set_defaults(handler=cmd_to_md, recursive=True)
    tx = sub.add_parser("to-text", help="Strip HTML tags to plain text (stdlib)")
    tx.add_argument("paths", nargs="*", type=Path)
    tx.add_argument("-o", "--out-dir", type=Path, default=None, help="Output dir (default: beside source)")
    tx.add_argument("-r", "--remove-original", action="store_true")
    tx.add_argument("-N", "--no-recursive", dest="recursive", action="store_false")
    tx.set_defaults(handler=cmd_to_text, recursive=True)
    fe = sub.add_parser("fetch", help="Fetch a URL as text")
    fe.add_argument("url")
    fe.add_argument("-o", "--output", type=Path, default=None)
    fe.add_argument("-R", "--render", action="store_true", help="Render JS with pyppeteer")
    fe.add_argument("-s", "--screenshot", type=Path, default=None, help="With --render, save a PNG here")
    fe.set_defaults(handler=cmd_fetch)
    return parser


def main(argv: Sequence[str] | None = None) -> int:

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
