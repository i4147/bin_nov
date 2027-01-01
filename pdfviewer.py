#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement tpv, a Termux terminal PDF viewer that rasterizes pages with PyMuPDF and paints them with 24-bit-color half-block characters, with keyboard scrolling, paging, and zooming in raw terminal mode.

## Goal
Open a PDF in the terminal, render the current page to the terminal width scaled by a zoom factor, and let the user scroll line-wise and screen-wise, jump between pages, and zoom, all inside the alternate screen buffer with a reverse-video status bar. Two vertical device pixels are packed into each character cell using the upper-half-block character U+2580, colored with truecolor SGR sequences (foreground from the top pixel, background from the pixel below).

## Interface
ANSI constants (part of the contract): RESET (attribute reset), HOME (cursor home), CLEAR (erase screen), HIDE_CURSOR and SHOW_CURSOR, ENTER_ALT and LEAVE_ALT (alternate screen buffer), REVERSE (reverse video), and HALF_BLOCK (the character U+2580). All are ESC-introduced control sequences; exact standard sequences are expected.

- read_key(fd: int, timeout: float | None = None) -> str | None: select-based single-key reader. No input within timeout (None blocks forever) returns None; a read of zero bytes (EOF) returns "q" (treat EOF as quit); a byte other than the ESC character is returned decoded as UTF-8 with errors replaced; an ESC starts escape-sequence accumulation: keep reading one byte at a time with a 0.03 second inter-byte timeout, stopping after at most 8 bytes or when the last byte is an ASCII letter or a tilde, and return the sequence decoded as latin-1 (so arrow keys, PgUp/PgDn, Home/End arrive as distinguishable escape strings).
- class Viewer with class constants MIN_ZOOM = 0.25, MAX_ZOOM = 8.0, ZOOM_STEP = 1.25, CACHE_LIMIT = 6:
  - __init__(path: str, page: int = 1, zoom: float = 1.0) -> None: opens the document with fitz.open; a zero-page document raises ValueError("document contains no pages"); page index is page-1 clamped into [0, page_count-1]; zoom clamped to [MIN_ZOOM, MAX_ZOOM]; scroll offsets x/y start at 0; running flag True; an in-memory pixmap cache keyed by (page index, render width).
  - term_size() -> (columns, lines) via shutil.get_terminal_size with fallback (80, 24); view_rows() is lines minus 1 (status bar), minimum 1; render_width() is round(columns times zoom), minimum 1.
  - page_px_size(index: int | None = None) -> (width, height) in pixels: width is render_width, height is the page aspect-scaled height rounded up, minimum 1.
  - pixmap(index: int, width: int) -> (w, h, sample bytes): renders with fitz.Matrix(scale, scale), RGB colorspace, no alpha, through the cache; when the cache reaches CACHE_LIMIT entries it is cleared wholesale before inserting (simple full-flush policy).
  - _paint_row(data, w, h, top, x0, cols) -> str (staticmethod): builds one terminal row from pixel rows top and top+1; missing rows render black; columns beyond the image width emit plain spaces (with one attribute reset on transition); color SGR sequences are emitted only when fg or bg changes; the row ends with RESET.
  - _status(cols) -> str: reverse-video status line; left part " {basename}  {page+1}/{total}  {pct:3d}%  {zoom:.2f}x " where pct is vertical scroll progress; right part " q quit  n/p page  j/k scroll  +/- zoom "; if both fit they are space-padded to exactly cols, otherwise only the left part; result is truncated/padded to cols.
  - draw() -> None: fetch the page pixmap, clamp y to [0, height minus 2 times view_rows] and x to [0, width minus columns], then write HOME, one painted row per view row separated by CRLF, RESET, and the status bar; flush stdout.
  - goto_page(index: int) -> None: only in-range pages change; scroll resets to origin. screen_down()/screen_up(): scroll by a full screen (2 pixels per view row); crossing the bottom advances to the next page (reset scroll) and crossing the top retreats to the previous page positioned at its bottom (x reset to 0 only when moving up a page). set_zoom(value: float) -> None: clamps to the zoom bounds and preserves the vertical position as a fraction of page height. handle(key: str) -> None implements the key table; run(fd: int) -> None is the event loop.
  - Key table: q, Q, Ctrl-C (the ETX control character) and ESC quit; j, Down arrow, LF, CR scroll down 2 pixels; k or Up arrow scroll up 2; h or Left arrow left 4; l or Right arrow right 4; space, PgDn, f, J screen down; b, PgUp, K screen up; n next page; N or p previous page; g, Home-sequence variants move to top of page; G, End-sequence variants jump to bottom (a huge y value, clamped on draw); + or = zoom in by ZOOM_STEP; - or _ zoom out by ZOOM_STEP; 0 resets zoom to 1.0 and scroll to origin.
  - run loop: tracks terminal size and clears the pixmap cache on any resize (forcing re-render); redraws only when dirty; polls keys with a 0.25 second timeout so resize is noticed promptly; any received key marks the next frame dirty.
- main(argv: list[str] | None = None) -> int. CLI: argparse prog "tpv", description "View a PDF file in the terminal."; positional file ("path to the PDF file"); -p/--page int default 1 (1-based first page); -z/--zoom float default 1.0. A missing file is a parser.error "no such file: {file}"; non-tty stdin or stdout is a parser.error "must be run from an interactive terminal"; a Viewer construction failure exits with "tpv: could not open {file!r}: {exc}".

## Behavior and Invariants
- Startup: switch stdin to raw mode with tty.setraw after saving termios attributes; enter the alternate screen, hide the cursor, clear and home; on exit (including Ctrl+C, which is swallowed) always restore the saved terminal attributes with TCSADRAIN, show the cursor, and leave the alternate screen. Return code 0.
- Rendering is bounded: at most one page pixmap per (page, width) pair, cache capped at CACHE_LIMIT entries with a full flush; clamping guarantees scroll offsets stay within the rendered page; the status row is never overwritten by page content (view_rows is one less than terminal lines).
- Key handling never crashes on unknown keys (they are ignored) and never draws more than one frame per key.
- Import strategy: try importing fitz, fall back to importing pymupdf as fitz; if both fail, exit with the message "PyMuPDF is required:  pip install pymupdf".

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python. Include from __future__ import annotations.
- Stdlib: argparse, math, os, select, shutil, sys, termios, tty. Third-party: PyMuPDF (imported as fitz, with pymupdf as the fallback name). Nothing else.
- Keep: the half-block two-pixels-per-cell rendering, the (page, width) pixmap cache, the dirty-flag redraw loop, and raw-mode terminal handling with guaranteed restoration in a finally block.
"""

from __future__ import annotations
import argparse
import math
import os
import select
import shutil
import sys
import termios
import tty


try:
    import fitz
except ImportError:
    try:
        import pymupdf as fitz
    except ImportError:  # pragma: no cover
        sys.exit("PyMuPDF is required:  pip install pymupdf")

RESET = "\x1b[0m"
HOME = "\x1b[H"
CLEAR = "\x1b[2J"
HIDE_CURSOR = "\x1b[?25l"
SHOW_CURSOR = "\x1b[?25h"
ENTER_ALT = "\x1b[?1049h"
LEAVE_ALT = "\x1b[?1049l"
REVERSE = "\x1b[7m"

HALF_BLOCK = "\u2580"


def read_key(fd: int, timeout: float | None = None) -> str | None:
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


class Viewer:
    MIN_ZOOM = 0.25
    MAX_ZOOM = 8.0
    ZOOM_STEP = 1.25
    CACHE_LIMIT = 6

    def __init__(self, path: str, page: int = 1, zoom: float = 1.0) -> None:
        self.path = path
        self.doc = fitz.open(path)
        if self.doc.page_count == 0:
            raise ValueError("document contains no pages")

        self.page_index = max(0, min(page - 1, self.doc.page_count - 1))
        self.zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, zoom))
        self.x = 0
        self.y = 0
        self.running = True
        self._cache: dict[tuple[int, int], tuple[int, int, bytes]] = {}

    def term_size(self) -> tuple[int, int]:
        size = shutil.get_terminal_size((80, 24))
        return size.columns, size.lines

    def view_rows(self) -> int:
        _, lines = self.term_size()
        return max(1, lines - 1)

    def render_width(self) -> int:
        cols, _ = self.term_size()
        return max(1, int(round(cols * self.zoom)))

    def page_px_size(self, index: int | None = None) -> tuple[int, int]:
        index = self.page_index if index is None else index
        width = self.render_width()
        rect = self.doc[index].rect
        scale = width / rect.width if rect.width else 1.0
        return width, max(1, int(math.ceil(rect.height * scale)))

    def pixmap(self, index: int, width: int) -> tuple[int, int, bytes]:
        key = (index, width)
        hit = self._cache.get(key)
        if hit is not None:
            return hit

        page = self.doc[index]
        scale = width / page.rect.width if page.rect.width else 1.0
        pm = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB, alpha=False)
        data = (pm.width, pm.height, pm.samples)

        if len(self._cache) >= self.CACHE_LIMIT:
            self._cache.clear()
        self._cache[key] = data
        return data

    @staticmethod
    def _paint_row(data: bytes, w: int, h: int, top: int, x0: int, cols: int) -> str:
        bottom = top + 1
        have_top = 0 <= top < h
        have_bot = 0 <= bottom < h
        base_t = top * w * 3
        base_b = bottom * w * 3

        out: list[str] = []
        last_fg: tuple[int, int, int] | None = None
        last_bg: tuple[int, int, int] | None = None
        blank = False

        for i in range(cols):
            x = x0 + i
            if x >= w:
                if not blank:
                    out.append(RESET)
                    last_fg = last_bg = None
                    blank = True
                out.append(" ")
                continue

            blank = False
            if have_top:
                p = base_t + x * 3
                fg = (data[p], data[p + 1], data[p + 2])
            else:
                fg = (0, 0, 0)

            if have_bot:
                p = base_b + x * 3
                bg = (data[p], data[p + 1], data[p + 2])
            else:
                bg = (0, 0, 0)

            if fg != last_fg:
                out.append(f"\x1b[38;2;{fg[0]};{fg[1]};{fg[2]}m")
                last_fg = fg
            if bg != last_bg:
                out.append(f"\x1b[48;2;{bg[0]};{bg[1]};{bg[2]}m")
                last_bg = bg
            out.append(HALF_BLOCK)

        out.append(RESET)
        return "".join(out)

    def _status(self, cols: int) -> str:
        name = os.path.basename(self.path)
        total = self.doc.page_count
        _, h = self.page_px_size()
        max_y = max(0, h - self.view_rows() * 2)
        pct = 100 if max_y == 0 else int(round(100 * self.y / max_y))

        left = f" {name}  {self.page_index + 1}/{total}  {pct:3d}%  {self.zoom:.2f}x "
        right = " q quit  n/p page  j/k scroll  +/- zoom "
        if len(left) + len(right) <= cols:
            line = left + " " * (cols - len(left) - len(right)) + right
        else:
            line = left
        return REVERSE + line[:cols].ljust(cols) + RESET

    def draw(self) -> None:
        cols, _ = self.term_size()
        rows = self.view_rows()
        width = self.render_width()

        w, h, data = self.pixmap(self.page_index, width)

        max_y = max(0, h - rows * 2)
        self.y = max(0, min(self.y, max_y))
        max_x = max(0, w - cols)
        self.x = max(0, min(self.x, max_x))

        buf = [HOME]
        for row in range(rows):
            top = self.y + row * 2
            buf.append(self._paint_row(data, w, h, top, self.x, cols))
            if row != rows - 1:
                buf.append("\r\n")
        buf.append(RESET)
        buf.append(self._status(cols))

        sys.stdout.write("".join(buf))
        sys.stdout.flush()

    def goto_page(self, index: int) -> None:
        if 0 <= index < self.doc.page_count:
            self.page_index = index
            self.x = self.y = 0

    def screen_down(self) -> None:
        rows = self.view_rows()
        step = rows * 2
        _, h = self.page_px_size()
        max_y = max(0, h - step)
        if self.y >= max_y:
            if self.page_index + 1 < self.doc.page_count:
                self.page_index += 1
                self.x = self.y = 0
        else:
            self.y = min(self.y + step, max_y)

    def screen_up(self) -> None:
        rows = self.view_rows()
        step = rows * 2
        if self.y <= 0:
            if self.page_index > 0:
                self.page_index -= 1
                self.x = 0
                _, h = self.page_px_size()
                self.y = max(0, h - step)
        else:
            self.y = max(0, self.y - step)

    def set_zoom(self, value: float) -> None:
        value = max(self.MIN_ZOOM, min(self.MAX_ZOOM, value))
        if value == self.zoom:
            return
        _, old_h = self.page_px_size()
        frac = self.y / old_h if old_h else 0.0
        self.zoom = value
        _, new_h = self.page_px_size()
        self.y = int(frac * new_h)

    def handle(self, key: str) -> None:
        if key in ("q", "Q", "\x03") or key == "\x1b":
            self.running = False

        elif key in ("j", "\x1b[B", "\n", "\r"):
            self.y += 2
        elif key in ("k", "\x1b[A"):
            self.y -= 2
        elif key in ("h", "\x1b[D"):
            self.x -= 4
        elif key in ("l", "\x1b[C"):
            self.x += 4

        elif key in (" ", "\x1b[6~", "f", "J"):
            self.screen_down()
        elif key in ("b", "\x1b[5~", "K"):
            self.screen_up()

        elif key == "n":
            self.goto_page(self.page_index + 1)
        elif key in ("N", "p"):
            self.goto_page(self.page_index - 1)

        elif key in ("g", "\x1b[H", "\x1b[1~", "\x1b[7~", "\x1bOH"):
            self.x = self.y = 0
        elif key in ("G", "\x1b[F", "\x1b[4~", "\x1b[8~", "\x1bOF"):
            self.y = 1 << 30

        elif key in ("+", "="):
            self.set_zoom(self.zoom * self.ZOOM_STEP)
        elif key in ("-", "_"):
            self.set_zoom(self.zoom / self.ZOOM_STEP)
        elif key == "0":
            self.zoom = 1.0
            self.x = self.y = 0

    def run(self, fd: int) -> None:
        dirty = True
        last_size = (0, 0)

        while self.running:
            size = self.term_size()
            if size != last_size:
                last_size = size
                self._cache.clear()
                dirty = True

            if dirty:
                self.draw()
                dirty = False

            key = read_key(fd, 0.25)
            if key is None:
                continue
            self.handle(key)
            dirty = True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tpv", description="View a PDF file in the terminal.")
    parser.add_argument("file", help="path to the PDF file")
    parser.add_argument("-p", "--page", type=int, default=1, help="page to open first (1-based, default 1)")
    parser.add_argument("-z", "--zoom", type=float, default=1.0, help="initial zoom factor (default 1.0)")
    args = parser.parse_args(argv)

    if not os.path.isfile(args.file):
        parser.error(f"no such file: {args.file}")
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error("must be run from an interactive terminal")

    try:
        viewer = Viewer(args.file, args.page, args.zoom)
    except Exception as exc:  # noqa: BLE001
        sys.exit(f"tpv: could not open {args.file!r}: {exc}")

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

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
