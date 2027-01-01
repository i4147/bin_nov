#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an HTML-to-text converter that replaces an HTML file in place with its extracted visible text, parallelized over tag-safe byte slices of the file.

## Goal
strip_html_tags.py FILE [workers] extracts readable text (dropping tags, comments and the content of script, style, noscript, template and head) from an HTML file and atomically rewrites the file with the extracted text. Large files are split at tag boundaries and parsed in a process pool.

## Interface
- SKIP_CONTENT_TAGS = {script, style, noscript, template, head}; BLOCK_TAGS: the standard block-level set (address, article, aside, blockquote, br, dd, div, dl, dt, fieldset, figcaption, figure, footer, form, h1 through h6, header, hr, li, main, nav, ol, p, pre, section, table, tbody, td, tfoot, th, thead, tr, ul); RAWTEXT_TAGS = {script, style, textarea, title}.
- _find_safe_splits(path: Path, n: int) -> list[int]: returns n-1 byte offsets near the equal partitions of the file, each guaranteed to sit outside any tag and outside any rawtext element; a streaming scan over 1 MiB chunks tracks tag state and, inside a rawtext element, waits for the matching lowercase closing-tag prefix; targets not placed before end of file fall back to the file size; returns [] when n <= 1 or the file is empty.
- class _TextExtractor(HTMLParser): constructed with convert_charrefs=True; tracks a skip depth for SKIP_CONTENT_TAGS (their content is suppressed) and a pending-space flag set by BLOCK_TAGS on start, end and self-closing tags; handle_data appends the data, preceded by one space when flagged; get_text() returns the whitespace-normalized join (split then single-space join).
- _parse_slice(args: tuple[str, int, int]) -> str: seek to start, feed 64 KiB chunks decoded UTF-8 with errors replaced, close the parser, return get_text().
- process_file(path: Path, workers: int | None = None) -> bool; main() -> None; the main guard raises SystemExit(main()).

## Behavior & Invariants
- process_file: workers default to min(4, cpu count); an empty file returns True untouched; slices are [0, splits, size] mapped over (path, start, end) tuples; a fork start method is preferred with a fallback to the default when unavailable; pieces are joined with single spaces; the output is written to a NamedTemporaryFile in the same directory (prefix: the file name plus a dot, suffix .tmp, delete disabled) and moved onto the target with os.replace, so readers never see partial content; any exception prints "error: {e}" to stderr and returns False.
- main: fewer than two argv entries prints "usage: {argv0} FILE [workers]" to stderr and exits 2; the optional second argument is the worker count parsed with int(); exit 0 when process_file succeeded, else 1.

## Constraints
Shebang line: #!/data/data/com.termux/files/usr/bin/env python. Must include from __future__ import annotations. Stdlib only: html.parser, os, pathlib, sys, tempfile; multiprocessing imported inside process_file.
"""

from __future__ import annotations
from html.parser import HTMLParser
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile


SKIP_CONTENT_TAGS = {"script", "style", "noscript", "template", "head"}
BLOCK_TAGS = {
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
    "tbody",
    "td",
    "tfoot",
    "th",
    "thead",
    "tr",
    "ul",
}
RAWTEXT_TAGS = {"script", "style", "textarea", "title"}


def _find_safe_splits(path: Path, n: int) -> list[int]:
    size = path.stat().st_size
    if n <= 1 or size == 0:
        return []

    targets = [size * i // n for i in range(1, n)]
    splits: list[int] = []

    in_tag = False
    raw_until_close: bytes | None = None
    pos = 0
    ti = 0

    CHUNK = 1 << 20
    with path.open("rb") as f:
        buf = b""
        buf_start = 0
        while ti < len(targets):
            if pos >= buf_start + len(buf):
                buf_start = pos
                buf = f.read(CHUNK)
                if not buf:
                    break
            b = buf[pos - buf_start]
            pos += 1

            if raw_until_close is not None:
                if b == ord("<"):
                    # peek
                    end = buf_start + len(buf)
                    window = buf[pos - 1 - buf_start : pos - 1 - buf_start + 16]
                    if window.lower().startswith(raw_until_close):
                        raw_until_close = None
                        in_tag = True
                continue

            if in_tag:
                if b == ord(">"):
                    in_tag = False
                continue

            if b == ord("<"):
                end = buf_start + len(buf)
                window = buf[pos - 1 - buf_start : pos - 1 - buf_start + 16]
                if window.startswith(b"</"):
                    j = 2
                    name = bytearray()
                    while j < len(window) and window[j : j + 1].isalpha():
                        name += window[j : j + 1]
                        j += 1

                    in_tag = True
                else:
                    j = 1
                    name = bytearray()
                    while j < len(window) and window[j : j + 1].isalpha():
                        name += window[j : j + 1]
                        j += 1
                    tagname = bytes(name).lower()
                    if tagname in RAWTEXT_TAGS:
                        raw_until_close = b"</" + tagname
                    in_tag = True
                continue

            while ti < len(targets) and pos >= targets[ti]:
                splits.append(pos)
                ti += 1

    while len(splits) < n - 1:
        splits.append(size)
    return splits


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._chunks: list[str] = []
        self._pending_space = False

    def handle_starttag(self, tag, attrs):
        if tag in SKIP_CONTENT_TAGS:
            self._skip_depth += 1
        elif tag in BLOCK_TAGS:
            self._pending_space = True

    def handle_startendtag(self, tag, attrs):
        if tag in BLOCK_TAGS:
            self._pending_space = True

    def handle_endtag(self, tag):
        if tag in SKIP_CONTENT_TAGS and self._skip_depth:
            self._skip_depth -= 1
        elif tag in BLOCK_TAGS:
            self._pending_space = True

    def handle_data(self, data):
        if self._skip_depth:
            return
        if self._pending_space:
            self._chunks.append(" ")
            self._pending_space = False
        self._chunks.append(data)

    def get_text(self) -> str:
        return " ".join("".join(self._chunks).split())


def _parse_slice(args: tuple[str, int, int]) -> str:
    path_str, start, end = args
    parser = _TextExtractor()
    CHUNK = 1 << 16
    with open(path_str, "rb") as f:
        f.seek(start)
        remaining = end - start
        while remaining > 0:
            data = f.read(min(CHUNK, remaining))
            if not data:
                break
            remaining -= len(data)
            parser.feed(data.decode("utf-8", errors="replace"))
    parser.close()
    return parser.get_text()


def process_file(path: Path, workers: int | None = None) -> bool:
    import multiprocessing as mp

    if workers is None:
        workers = min(4, os.cpu_count() or 1)

    size = path.stat().st_size
    if size == 0:
        return True

    splits = _find_safe_splits(path, workers)
    bounds = [0, *splits, size]
    ranges = [(str(path), bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)]

    try:
        try:
            ctx = mp.get_context("fork")
        except ValueError:
            ctx = mp.get_context()

        with ctx.Pool(processes=workers) as pool:
            pieces = pool.map(_parse_slice, ranges)

        text = " ".join(p for p in pieces if p)

        with NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, delete=False, prefix=path.name + ".", suffix=".tmp"
        ) as tmp:
            tmp_path = Path(tmp.name)
            tmp.write(text)
        os.replace(tmp_path, path)
        return True
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return False


def main() -> None:
    if len(sys.argv) < 2:
        print(f"usage: {sys.argv[0]} FILE [workers]", file=sys.stderr)
        raise SystemExit(2)
    path = Path(sys.argv[1])
    workers = int(sys.argv[2]) if len(sys.argv) > 2 else None
    raise SystemExit(0 if process_file(path, workers) else 1)


if __name__ == "__main__":
    raise SystemExit(main())
