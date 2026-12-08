#!/data/data/com.termux/files/usr/bin/env python

"""ptv - a page-by-page PDF text viewer for the terminal.

Extracts a PDF's text with pdfminer.six and shows it one page at a time.
Page Up / Page Down scroll a long page first, then move to the previous /
next page.  When stdout is not a TTY the whole document is printed instead,
so the script also works as a plain text extractor.

Keys:
    PgDn / Space / f / J    scroll down, then next page
    PgUp / b / K            scroll up, then previous page
    j / Down / Enter        scroll one line down
    k / Up                  scroll one line up
    n / Right               next page
    p / N / Left            previous page
    g / Home                first page
    G / End                 last page
    0                       top of the current page
    q / Esc / Ctrl-C        quit

Usage:
    python ptv.py FILE.pdf [-p PAGE]
"""

from __future__ import annotations

import sys

try:
    from pdfminer.converter import TextConverter
    from pdfminer.layout import LAParams
    from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
    from pdfminer.pdfpage import PDFPage
except ImportError:  # pragma: no cover
    sys.exit("ptv: pdfminer.six is required.\n    pip install pdfminer.six")

# --- ANSI -----------------------------------------------------------------

RESET: str = "\x1b[0m"
HOME: str = "\x1b[H"
CLEAR: str = "\x1b[2J"
REVERSE: str = "\x1b[7m"
HIDE_CURSOR: str = "\x1b[?25l"
SHOW_CURSOR: str = "\x1b[?25h"
ENTER_ALT: str = "\x1b[?1049h"
LEAVE_ALT: str = "\x1b[?1049l"

# --- Text measuring / wrapping -------------------------------------------


def char_cells(ch: str) -> int:
    """Terminal cells occupied by one character (best effort)."""
    import unicodedata

    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def text_cells(s: str) -> int:
    return sum(char_cells(ch) for ch in s)


def fit_cells(s: str, width: int) -> str:
    """Truncate *s* to *width* terminal cells and pad the rest with spaces."""
    out: list[str] = []
    used = 0
    for ch in s:
        cw = char_cells(ch)
        if used + cw > width:
            break
        out.append(ch)
        used += cw
    if used < width:
        out.append(" " * (width - used))
    return "".join(out)


def wrap_line(line: str, width: int) -> list[str]:
    """Wrap one line to *width* cells, preferring word boundaries."""
    import re

    if width <= 0 or text_cells(line) <= width:
        return [line]

    indent = re.match(r"[ \t]*", line).group(0)
    if text_cells(indent) >= width:
        indent = ""
    avail = max(1, width - text_cells(indent))

    rest = line.lstrip()
    if not rest:
        return [line]

    out: list[str] = []
    while rest:
        used = 0
        cut = -1
        for i, ch in enumerate(rest):
            cw = char_cells(ch)
            if used + cw > avail:
                cut = i
                break
            used += cw
        if cut < 0:
            out.append(indent + rest)
            break
        if cut == 0:
            cut = 1  # always make progress, even with wide characters
        space = rest.rfind(" ", 0, cut)
        if space > 0:
            cut = space
        out.append((indent + rest[:cut]).rstrip())
        rest = rest[cut:].lstrip()
    return out


def wrap_page(text: str, width: int) -> list[str]:
    """Turn extracted page text into display lines."""
    lines: list[str] = []
    pending_blank = False
    for raw in text.splitlines():  # also splits on form feed
        raw = raw.expandtabs(8).rstrip()
        if not raw.strip():
            pending_blank = True
            continue
        if pending_blank and lines:
            lines.append("")
        pending_blank = False
        lines.extend(wrap_line(raw, width))
    return lines


# --- PDF text extraction --------------------------------------------------


class ExtractError(RuntimeError):
    pass


class _PageTextConverter(TextConverter):
    """TextConverter variant that keeps extracted text in memory."""

    def __init__(self, rsrcmgr: PDFResourceManager, laparams: LAParams) -> None:
        import io

        super().__init__(rsrcmgr, io.StringIO(), laparams=laparams)
        self._chunks: list[str] = []

    def write_text(self, text: str) -> None:  # type: ignore[override]
        if isinstance(text, bytes):  # very old pdfminer
            text = text.decode("utf-8", "replace")
        self._chunks.append(text)

    def drain(self) -> str:
        text = "".join(self._chunks)
        self._chunks.clear()
        return text


class Extractor:
    """Extract page text lazily with pdfminer.six, caching results."""

    def __init__(self, path: str) -> None:
        self.path = path
        try:
            self._fp = open(path, "rb")
        except OSError as exc:
            raise ExtractError(str(exc)) from None
        try:
            self._pages = list(PDFPage.get_pages(self._fp))
        except Exception as exc:  # malformed or password-protected PDF
            self._fp.close()
            raise ExtractError(str(exc) or type(exc).__name__) from None

        self._rmgr = PDFResourceManager()
        self._device = _PageTextConverter(self._rmgr, LAParams())
        self._interp = PDFPageInterpreter(self._rmgr, self._device)
        self._cache: dict[int, str] = {}

    @property
    def page_count(self) -> int:
        return len(self._pages)

    def page_text(self, index: int) -> str:
        cached = self._cache.get(index)
        if cached is not None:
            return cached

        self._device.drain()
        try:
            self._interp.process_page(self._pages[index])
            text = self._device.drain()
        except Exception as exc:
            self._device.drain()
            text = f"[could not extract text from page {index + 1}: {exc}]"
        self._cache[index] = text
        return text

    def close(self) -> None:
        try:
            self._fp.close()
        except OSError:
            pass


# --- Keyboard -------------------------------------------------------------


def read_key(fd: int, timeout: float | None = None) -> str | None:
    import os
    import select

    ready, _, _ = select.select([fd], [], [], timeout)
    if not ready:
        return None
    first = os.read(fd, 1)
    if not first:
        return "q"
    if first != b"\x1b":
        return first.decode("utf-8", "replace")
    seq = bytearray(first)
    while len(seq) < 8:
        ready, _, _ = select.select([fd], [], [], 0.03)
        if not ready:
            break
        seq += os.read(fd, 1)
        if seq[-1:].isalpha() or seq[-1:] == b"~":
            break
    return seq.decode("latin-1")


# --- Viewer ---------------------------------------------------------------


class Viewer:
    def __init__(self, path: str, page: int = 1) -> None:
        self.path = path
        self.extractor = Extractor(path)
        self.page_count = self.extractor.page_count
        if self.page_count == 0:
            self.extractor.close()
            raise ExtractError("document contains no pages")

        self.index = max(0, min(page - 1, self.page_count - 1))
        self.top = 0
        self.running = True
        self._wrapped: dict[tuple[int, int], list[str]] = {}

    # -- terminal helpers -------------------------------------------------

    @staticmethod
    def term_size() -> tuple[int, int]:
        import shutil

        size = shutil.get_terminal_size((80, 24))
        return max(1, size.columns), max(2, size.lines)

    @staticmethod
    def body_rows(rows: int) -> int:
        return max(1, rows - 1)

    @staticmethod
    def _write(text: str) -> None:
        sys.stdout.write(text)
        sys.stdout.flush()

    # -- page content -----------------------------------------------------

    def _lines(self, index: int, cols: int) -> list[str]:
        key = (index, cols)
        cached = self._wrapped.get(key)
        if cached is not None:
            return cached
        text = self.extractor.page_text(index)
        lines = wrap_page(text, cols)
        if not any(line.strip() for line in lines):
            lines = ["", "  (no extractable text on this page)"]
        self._wrapped[key] = lines
        return lines

    # -- drawing ----------------------------------------------------------

    def _status(self, cols: int, rows: int) -> str:
        from pathlib import Path

        name = Path(self.path).name
        total = len(self._lines(self.index, cols))
        body = self.body_rows(rows)
        max_top = max(0, total - body)
        pct = 100 if max_top == 0 else round(100 * self.top / max_top)

        line = f" {name}  page {self.index + 1}/{self.page_count}  {pct:3d}% "
        hint = " PgUp/PgDn scroll  n/p page  q quit "
        if text_cells(line) + text_cells(hint) <= cols:
            line += " " * (cols - text_cells(line) - text_cells(hint)) + hint
        return REVERSE + fit_cells(line, cols) + RESET

    def draw(self, cols: int, rows: int) -> None:
        body = self.body_rows(rows)
        lines = self._lines(self.index, cols)
        max_top = max(0, len(lines) - body)
        self.top = max(0, min(self.top, max_top))
        visible = lines[self.top : self.top + body]

        buf = [HOME]
        for i in range(body):
            line = visible[i] if i < len(visible) else ""
            buf.append(fit_cells(line, cols))
            buf.append("\r\n")
        buf.append(RESET)
        buf.append(self._status(cols, rows))
        self._write("".join(buf))

    # -- navigation -------------------------------------------------------

    def goto_page(self, index: int) -> None:
        if 0 <= index < self.page_count:
            self.index = index
            self.top = 0

    def scroll(self, delta: int, cols: int, rows: int) -> None:
        total = len(self._lines(self.index, cols))
        max_top = max(0, total - self.body_rows(rows))
        self.top = max(0, min(self.top + delta, max_top))

    def page_down(self, cols: int, rows: int) -> None:
        body = self.body_rows(rows)
        total = len(self._lines(self.index, cols))
        max_top = max(0, total - body)
        if self.top < max_top:
            self.top = min(self.top + body, max_top)
        elif self.index + 1 < self.page_count:
            self.index += 1
            self.top = 0

    def page_up(self, cols: int, rows: int) -> None:
        body = self.body_rows(rows)
        if self.top > 0:
            self.top = max(0, self.top - body)
        elif self.index > 0:
            self.index -= 1
            self.top = max(0, len(self._lines(self.index, cols)) - body)

    def handle(self, key: str, cols: int, rows: int) -> None:
        if key in ("q", "Q", "\x03", "\x1b"):
            self.running = False
        elif key in ("\x1b[6~", " ", "f", "J"):
            self.page_down(cols, rows)
        elif key in ("\x1b[5~", "b", "K"):
            self.page_up(cols, rows)
        elif key in ("j", "\x1b[B", "\n", "\r"):
            self.scroll(1, cols, rows)
        elif key in ("k", "\x1b[A"):
            self.scroll(-1, cols, rows)
        elif key in ("n", "\x1b[C"):
            self.goto_page(self.index + 1)
        elif key in ("p", "N", "\x1b[D"):
            self.goto_page(self.index - 1)
        elif key in ("g", "\x1b[H", "\x1b[1~", "\x1b[7~", "\x1bOH"):
            self.goto_page(0)
        elif key in ("G", "\x1b[F", "\x1b[4~", "\x1b[8~", "\x1bOF"):
            self.goto_page(self.page_count - 1)
        elif key == "0":
            self.top = 0

    # -- main loop --------------------------------------------------------

    def run(self, fd: int) -> None:
        dirty = True
        last_size: tuple[int, int] | None = None
        while self.running:
            cols, rows = self.term_size()
            if (cols, rows) != last_size:
                last_size = (cols, rows)
                self._wrapped.clear()  # re-wrap for the new width
                dirty = True
            if dirty:
                self.draw(cols, rows)
                dirty = False
            key = read_key(fd, 0.25)
            if key is None:
                continue
            self.handle(key, cols, rows)
            dirty = True


# --- Non-interactive mode -------------------------------------------------


def print_all(path: str, start_page: int = 1) -> int:
    extractor = Extractor(path)
    try:
        count = extractor.page_count
        if count == 0:
            raise ExtractError("document contains no pages")
        start = max(1, min(start_page, count))

        out = sys.stdout
        for index in range(start - 1, count):
            if index > start - 1:
                out.write("\n")
            out.write(f"===== page {index + 1}/{count} =====\n")
            text = extractor.page_text(index)
            out.write(text)
            if not text.endswith("\n"):
                out.write("\n")
        out.flush()
    finally:
        extractor.close()
    return 0


# --- Entry point ----------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(
        prog="ptv",
        description="Browse a PDF's text page by page in the terminal.",
    )
    parser.add_argument("file", help="path to the PDF file")
    parser.add_argument(
        "-p",
        "--page",
        type=int,
        default=1,
        help="page to open first (1-based, default 1)",
    )
    args = parser.parse_args(argv)

    path = Path(args.file)
    if not path.is_file():
        parser.error(f"no such file: {args.file}")

    # Make sure PDF text (often Unicode) can always be written out.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError, OSError):
        pass

    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        try:
            return print_all(str(path), args.page)
        except ExtractError as exc:
            sys.exit(f"ptv: {exc}")

    try:
        viewer = Viewer(str(path), args.page)
    except ExtractError as exc:
        sys.exit(f"ptv: could not open {args.file!r}: {exc}")

    import termios
    import tty

    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        sys.stdout.write(ENTER_ALT + HIDE_CURSOR + CLEAR + HOME)
        sys.stdout.flush()
        viewer.run(fd)
    except KeyboardInterrupt:
        pass
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        sys.stdout.write(RESET + SHOW_CURSOR + LEAVE_ALT)
        sys.stdout.flush()
        viewer.extractor.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
