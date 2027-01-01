#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux HTML validator/repair CLI that scans the current directory tree for .html/.htm files, checks tag balance with a stdlib stack parser, optionally re-serializes them through a selectable backend parser, and rewrites files in place when the backend output differs.

## Goal
Find unbalanced HTML tags across a directory tree and repair files. Each file passes through two stages: a stdlib html.parser-based balance check (report-only), and a pluggable backend that returns (repaired text, backend issues); if the backend output differs from the input the file is rewritten atomically. Backends: html.parser (default, also repairs), lxml, html5lib, bs4 (BeautifulSoup), tidy (pytidylib). All third-party imports are lazy (inside the function that uses them) so the default backend needs nothing beyond the stdlib plus dh.

## Interface
Constants (part of the contract):
- VOID_ELEMENTS: set of void HTML elements: area, base, br, col, embed, hr, img, input, link, meta, param, source, track, wbr.
- BACKENDS: dict mapping backend name to function: "html.parser" -> backend_html_parser, "lxml" -> backend_lxml, "html5lib" -> backend_html5lib, "bs4" -> backend_beautifulsoup, "tidy" -> backend_tidy. Each backend takes the raw text and returns (fixed_text, list_of_error_strings).

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walker; skips symlinks and heavy dirs (.git, caches, venvs, node_modules, site-packages, dist, build, target, IDE dirs, .gradle); slash patterns delegate to Path.rglob; unreadable dirs skipped.
- check_tags(raw: str) -> list[str]: run the _TagChecker balance check over raw; on any parser exception return a single-item list "tokenizer error: {e}".
- backend_html_parser(raw: str) -> tuple[str, list[str]], backend_lxml(raw: str), backend_html5lib(raw: str), backend_beautifulsoup(raw: str), backend_tidy(raw: str), process_file(path: Path, backend_fn: Callable[..., Any]) -> str (one of "ok", "fixed", "error"), main() -> None.

Internal parser classes (subclass html.parser.HTMLParser):
- _TagChecker: created with convert_charrefs=True; tracks a stack of (tag, position) ignoring void elements and self-closing startend tags; a closing tag matching something deeper in the stack reports each skipped element as "unclosed <t> opened at {pos}" and pops through it; a closing tag matching nothing reports "{pos}: stray closing tag </{tag}>"; closing a void element reports "{pos}: closing tag </{tag}> for void element"; finish() closes the parser and reports every element still on the stack as unclosed. Positions are "line {line}, col {col}".
- _StackParser: created with convert_charrefs=False; a repairing re-serializer. It rebuilds the document into an output buffer: start tags rendered as <tag{attrs}> (attributes rendered as " {k}" when value is None, else ' {k}="{html-escaped value}"'), self-closing as <tag{attrs}/>, entity and character references preserved verbatim, comments, doctype declarations and processing instructions preserved; void elements never push the stack; an end tag for a void element is dropped with error "{pos}: closing </{tag}> for void element; removed"; an unmatched end tag is dropped with "{pos}: unexpected </{tag}>; removed"; an end tag matching deeper in the stack inserts implied closing tags for the skipped elements (error "{pos}: unclosed <{t}> at {p}; inserted </{t}>") before the matching one; at EOF all remaining open elements get inserted closing tags with "EOF: unclosed <{t}> at {p}; inserted </{t}>". finish() returns (joined output, errors).

CLI: argparse, prog default, only flag -b/--backend with choices sorted(BACKENDS) and default "html.parser". No positionals; scan root is the current directory.

External contracts: dh.atomic_write(path, text, encoding=...) writes atomically (temp file then rename). lxml.html.fromstring + lxml.etree.tostring(method="html", encoding="unicode"); html5lib.parse(raw, treebuilder="etree", namespaceHTMLElements=False) + xml.etree.ElementTree.tostring(encoding="unicode", method="html") after register_namespace("", ""); bs4.BeautifulSoup(raw, "html.parser") and str(soup); tidylib.tidy_document(raw, options=dict with output-xhtml 0, output-html 1, show-warnings 1, show-errors 0, quiet 1, indent 0, wrap 0, char-encoding utf8) returning (document, messages string). loguru logger for all output.

## Behavior and Invariants
- File set: sorted union of rglob(cwd, "*.html") and rglob(cwd, "*.htm") (deduplicated). With no files log "No HTML files under {cwd}" and return; otherwise log "Found {n} HTML file(s)" and process each in order.
- Per file (process_file): read UTF-8; on UnicodeDecodeError retry latin-1 (log debug "{path}: latin-1 fallback"); if that fails or any other read error occurs, log "{path}: cannot decode: {e}" / "{path}: cannot read: {e}" and return "error". Run check_tags: any balance errors are logged as warnings ("{path}: {n} unbalanced tag(s) detected in source", then one "{path}: [balance] {err}" each); a clean file logs debug "{path}: opening/closing tags balanced". Run the backend: an exception there logs "{path}: backend exception: {e}" and returns "error". Backend issues already identical to a balance error are not repeated; the rest are logged as "{path}: [backend] {err}" warnings.
- Rewrite rule: only when backend output differs from raw. Then atomic_write the fixed text back as UTF-8; on write failure log "{path}: cannot write: {e}" and return "error"; success logs "{path}: repaired" and returns "fixed". If output is identical, log info "{path}: issues detected but output unchanged" when there were issues, or debug "{path}: OK"; return "ok" when there were no balance errors, else "error" (balance problems alone make a file count as an error even without repair).
- With the default html.parser backend the repair output is the _StackParser re-serialization (normalized tag names/attributes, implied closes inserted, stray closes removed), so the default run actively rewrites malformed files; other backends rewrite only when their re-serialization differs (lxml and html5lib compare stripped text, bs4 compares exact).
- Backend failures degrade to the original text plus a prefixed error message ("lxml: {e}", "html5lib: {e}", "bs4: {e}", "tidy: {e}"); tidy additionally turns every non-blank line of its message string into one "tidy: {msg}" error.
- Finish with log info "Summary -> OK: {ok}, Fixed: {fixed}, Errors: {error}". A file processed as "error" is counted and the loop continues; one bad file never stops the scan.
- Entry raises SystemExit(main()); main returns None.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python. Include from __future__ import annotations.
- Stdlib: argparse, fnmatch, html, html.parser, os, pathlib, typing, xml.etree (lazy). Pinned third parties, all imported lazily inside their consuming functions: lxml, html5lib, bs4, tidylib, loguru; plus dh (atomic_write) imported at module top.
- Keep the two-stage design (stdlib balance check independent of backend), the lazy backend imports, the VOID_ELEMENTS table, and atomic in-place rewrites. Processing is sequential (no pool).

## Spec Gaps
- The docstring advertises a "valhtml [-b ...] [files ...]" positional form; the implemented CLI takes no positionals and always scans the current directory. Implement the no-positional CLI as described above.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
from html import escape
from html.parser import HTMLParser
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Iterable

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


VOID_ELEMENTS: set[str] = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}


class _TagChecker(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.errors = []

    def _pos(self) -> str:
        line, col = self.getpos()
        return f"line {line}, col {col}"

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in VOID_ELEMENTS:
            return
        self.stack.append((tag, self._pos()))

    def handle_startendtag(self, tag: str, attrs: Any) -> None:
        return

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID_ELEMENTS:
            self.errors.append(f"{self._pos()}: closing tag </{tag}> for void element")
            return
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                while len(self.stack) - 1 > i:
                    t, p = self.stack.pop()
                    self.errors.append(f"unclosed <{t}> opened at {p}")
                self.stack.pop()
                return
        self.errors.append(f"{self._pos()}: stray closing tag </{tag}>")

    def finish(self):
        super().close()
        for tag, pos in self.stack:
            self.errors.append(f"unclosed <{tag}> opened at {pos}")
        return self.errors


def check_tags(raw: str):
    checker = _TagChecker()
    try:
        checker.feed(raw)
        return checker.finish()
    except Exception as e:
        return [f"tokenizer error: {e}"]


class _StackParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.stack = []
        self.errors = []
        self.output = []

    def _pos(self) -> str:
        line, col = self.getpos()
        return f"line {line}, col {col}"

    @staticmethod
    def _attrs(attrs: Iterable[Any]) -> str:

        out = []
        for k, v in attrs:
            out.append(f" {k}" if v is None else f' {k}="{escape(v, quote=True)}"')
        return "".join(out)

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        self.output.append(f"<{tag}{self._attrs(attrs)}>")
        if tag not in VOID_ELEMENTS:
            self.stack.append((tag, self._pos()))

    def handle_startendtag(self, tag: str, attrs: Any) -> None:
        self.output.append(f"<{tag}{self._attrs(attrs)}/>")

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID_ELEMENTS:
            self.errors.append(f"{self._pos()}: closing </{tag}> for void element; removed")
            return
        match = None
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                match = i
                break
        if match is None:
            self.errors.append(f"{self._pos()}: unexpected </{tag}>; removed")
            return
        while len(self.stack) - 1 > match:
            t, p = self.stack.pop()
            self.errors.append(f"{self._pos()}: unclosed <{t}> at {p}; inserted </{t}>")
            self.output.append(f"</{t}>")
        self.stack.pop()
        self.output.append(f"</{tag}>")

    def handle_data(self, data: Any) -> None:
        self.output.append(data)

    def handle_entityref(self, name: str) -> None:
        self.output.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        self.output.append(f"&#{name};")

    def handle_comment(self, data: str) -> None:
        self.output.append(f"<!--{data}-->")

    def handle_decl(self, decl: str) -> None:
        self.output.append(f"<!{decl}>")

    def handle_pi(self, data: str) -> None:
        self.output.append(f"<?{data}>")

    def finish(self) -> tuple[str, list[str]]:
        super().close()
        while self.stack:
            tag, pos = self.stack.pop()
            self.errors.append(f"EOF: unclosed <{tag}> at {pos}; inserted </{tag}>")
            self.output.append(f"</{tag}>")
        return "".join(self.output), self.errors


def backend_html_parser(raw: str) -> tuple[str, list[str]]:
    p = _StackParser()
    p.feed(raw)
    return p.finish()


def backend_lxml(raw: str):

    from lxml import (
        etree,
        html as lxml_html,
    )

    errors = []
    try:
        doc = lxml_html.fromstring(raw)
    except Exception as e:
        return raw, [f"lxml: {e}"]
    fixed = etree.tostring(doc, method="html", encoding="unicode")
    if fixed.strip() != raw.strip():
        errors.append("lxml: document was re-serialized (structure changed)")
    return fixed, errors


def backend_html5lib(raw: str):

    from xml.etree import ElementTree as ET
    import html5lib

    errors = []
    try:
        tree = html5lib.parse(raw, treebuilder="etree", namespaceHTMLElements=False)
    except Exception as e:
        return raw, [f"html5lib: {e}"]
    ET.register_namespace("", "")
    fixed = ET.tostring(tree.getroot(), encoding="unicode", method="html")
    if fixed.strip() != raw.strip():
        errors.append("html5lib: browser-equivalent tree differs from source")
    return fixed, errors


def backend_beautifulsoup(raw: str):

    from bs4 import BeautifulSoup

    errors = []
    try:
        soup = BeautifulSoup(raw, "html.parser")
    except Exception as e:
        return raw, [f"bs4: {e}"]
    fixed = str(soup)
    if fixed != raw:
        errors.append("bs4: re-serialized output differs from source")
    return fixed, errors


def backend_tidy(raw: str):

    from tidylib import tidy_document

    options = {
        "output-xhtml": 0,
        "output-html": 1,
        "show-warnings": 1,
        "show-errors": 0,
        "quiet": 1,
        "indent": 0,
        "wrap": 0,
        "char-encoding": "utf8",
    }
    try:
        fixed, msgs = tidy_document(raw, options=options)
    except Exception as e:
        return raw, [f"tidy: {e}"]
    errors = [f"tidy: {m.strip()}" for m in msgs.splitlines() if m.strip()]
    return fixed, errors


BACKENDS: dict[str, Any] = {
    "html.parser": backend_html_parser,
    "lxml": backend_lxml,
    "html5lib": backend_html5lib,
    "bs4": backend_beautifulsoup,
    "tidy": backend_tidy,
}


def process_file(path: Path, backend_fn: Callable[..., Any]) -> str:

    from loguru import logger

    try:
        raw = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        try:
            raw = path.read_text(encoding="latin-1")
            logger.debug(f"{path}: latin-1 fallback")
        except Exception as e:
            logger.error(f"{path}: cannot decode: {e}")
            return "error"
    except Exception as e:
        logger.error(f"{path}: cannot read: {e}")
        return "error"
    balance_errors = check_tags(raw)
    if balance_errors:
        logger.warning(f"{path}: {len(balance_errors)} unbalanced tag(s) detected in source")
        for err in balance_errors:
            logger.warning(f"{path}: [balance] {err}")
    else:
        logger.debug(f"{path}: opening/closing tags balanced")
    try:
        fixed, errors = backend_fn(raw)
    except Exception as e:
        logger.error(f"{path}: backend exception: {e}")
        return "error"
    backend_errors = [e for e in errors if e not in balance_errors]
    for err in backend_errors:
        logger.warning(f"{path}: [backend] {err}")
    if fixed == raw:
        if balance_errors or backend_errors:
            logger.info(f"{path}: issues detected but output unchanged")
        else:
            logger.debug(f"{path}: OK")
        return "ok" if not balance_errors else "error"
    try:
        atomic_write(path, fixed, encoding="utf-8")
    except Exception as e:
        logger.error(f"{path}: cannot write: {e}")
        return "error"
    logger.success(f"{path}: repaired")
    return "fixed"


def main() -> None:

    from loguru import logger

    ap = argparse.ArgumentParser()
    ap.add_argument("-b", "--backend", choices=sorted(BACKENDS), default="html.parser")
    args = ap.parse_args()
    backend_fn = BACKENDS[args.backend]
    logger.info(f"Using backend: {args.backend}")
    cwd = Path.cwd()
    files = sorted(set(rglob(cwd, "*.html")) | set(rglob(cwd, "*.htm")))
    if not files:
        logger.info(f"No HTML files under {cwd}")
        return
    logger.info(f"Found {len(files)} HTML file(s)")
    counts = {"ok": 0, "fixed": 0, "error": 0}
    for f in files:
        counts[process_file(f, backend_fn)] += 1
    logger.info(f"Summary -> OK: {counts['ok']}, Fixed: {counts['fixed']}, Errors: {counts['error']}")


if __name__ == "__main__":
    raise SystemExit(main())
