#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement tpv, a terminal PDF viewer for Termux that rasterizes pages by shelling out to native renderers (gs, pdftoppm, or mutool), parses their P6 PPM output with pure Python, and paints pages with 24-bit-color half-block characters under a raw-mode key loop.

## Goal
A terminal PDF viewer needing no Python PDF bindings. Pages are rasterized by invoking one of the native tools Termux ships (gs from ghostscript, pdftoppm from poppler, mutool from mupdf-tools), each able to emit binary PPM (P6) images; the viewer parses the PPM itself (no Pillow or numpy) and renders each page into the terminal using half-block characters U+2580 where the cell foreground color paints the upper pixel and the background color the lower pixel, doubling vertical resolution. Interactive keys: q, Esc, or Ctrl-C quit; j or Down scroll down 2 pixels, k or Up up 2, h or Left left 4, l or Right right 4; Space, PgDn, f, or J next screen (next page at the bottom); b, PgUp, or K previous screen (previous page at the top); n next page, N or p previous page; g or Home top of page; G or End bottom; + or = zoom in 1.25x, - or _ zoom out, 0 resets zoom and scroll. Exit code 0 on any normal exit including quit.

## Interface
`from __future__ import annotations` required. Module-level API:
- Escape/state constants: RESET, HOME, CLEAR, HIDE_CURSOR, SHOW_CURSOR, ENTER_ALT (alternate screen on), LEAVE_ALT, REVERSE (reverse video), HALF_BLOCK (U+2580), DEVNULL (subprocess.DEVNULL), WHITESPACE (bytes space, tab, CR, LF, vertical tab, form feed), PAGES_RE (compiled bytes regex matching "Pages:" followed by whitespace and digits at line start), NUMBER_RE (decimal number regex used to scrape PostScript output).
- parse_ppm(data: bytes) -> tuple[int, int, bytes]: rejects data not starting with the P6 magic; parses exactly three whitespace-separated integer header fields (width, height, maxval), skipping comment lines introduced by the hash byte inside the header; truncated or non-numeric headers, a maxval other than 255, or a raster shorter than width times height times 3 raise RuntimeError with a descriptive message; returns width, height, and exactly width times height times 3 RGB bytes.
- class RenderError(RuntimeError).
- class Renderer with class attributes CACHE_LIMIT = 6, BACKENDS = ("gs", "pdftoppm", "mutool"), INSTALL_HINT mapping each tool to its Termux package (gs -> ghostscript, pdftoppm -> poppler, mutool -> mupdf-tools). Methods: __init__(self, path: str, backend: str | None = None) -> None; _detect_tool(cls, backend: str | None) -> str (classmethod); close(self) -> None; page_count(self) -> int; _ps_string(s: str) -> str (staticmethod); _gs_page_points(self, index: int) -> tuple[float, float]; _wipe_tmp(self) -> None; _run_gs(self, index: int, width: int) -> bytes; _run_pdftoppm(self, index: int, width: int) -> bytes; _run_mutool(self, index: int, width: int) -> bytes; page(self, index: int, width: int) -> tuple[int, int, bytes].
- read_key(fd: int, timeout: float | None = None) -> str | None.
- class Viewer with class attributes MIN_ZOOM = 0.25, MAX_ZOOM = 8.0, ZOOM_STEP = 1.25, MAX_RENDER_WIDTH = 4000. Methods: __init__(self, path: str, page: int = 1, zoom: float = 1.0, backend: str | None = None) -> None; term_size(self) -> tuple[int, int]; view_rows(self) -> int; render_width(self) -> int; page_px_size(self) -> tuple[int, int]; _paint_row(data: bytes, w: int, h: int, top: int, x0: int, cols: int) -> str (staticmethod); _status(self, cols: int, note: str = "") -> str; draw(self) -> None; goto_page(self, index: int) -> None; screen_down(self) -> None; screen_up(self) -> None; set_zoom(self, value: float) -> None; handle(self, key: str) -> None; run(self, fd: int) -> None.
- main(argv: list[str] | None = None) -> int.
CLI contract: prog "tpv", description "View a PDF file in the terminal."; positional file (path to the PDF); -p/--page (int, default 1, 1-based first page); -z/--zoom (float, default 1.0); -b/--backend (choices from Renderer.BACKENDS, default None meaning first renderer found on PATH). Entry: raise SystemExit(main()).

## Behavior and Invariants
Backend selection: an explicit backend must be one of BACKENDS (otherwise exit via sys.exit with a message listing the choices) and present on PATH (otherwise exit with a "pkg install" hint); with no backend given the first tool found on PATH wins; if none exists, exit with a multi-line message listing all three Termux packages. Backend detection happens before any file work and terminates the process with a message on failure.
Page count (page_count): cached; tried in order with pdfinfo (parse the Pages line, 60 second timeout), then a gs PostScript one-liner using runpdfbegin and pdfpagecount, then mutool info; all failures are swallowed and absence of all results raises RenderError. Path is embedded in PostScript via _ps_string, which escapes parentheses and backslashes into a PostScript string literal.
Page geometry for gs (_gs_page_points): a PostScript query prints the CropBox (falling back to MediaBox) and the page Rotate value; numbers are scraped with NUMBER_RE, requiring at least four coordinates plus a rotation; width and height are absolute coordinate differences, swapped when rotation is 90 or 270; nonpositive dimensions raise RenderError; results are cached per zero-based page index and the cache is cleared on terminal resize.
Rendering: page(index, width) consults a cache keyed by (index, width); on miss it runs the backend (gs computes dpi as max(4.0, width times 72 divided by page width) with the ppmraw device, crop box, text and graphics alpha 4, single page range, output to a temp file; pdftoppm uses -scale-to-x width -scale-to-y -1 -singlefile into the temp dir, first wiping it, and falls back to any leftover file when the expected name is missing; mutool draw with -F ppm -o and -w width). Every subprocess runs with a 300 second timeout; TimeoutExpired becomes RenderError naming the tool; nonzero exit raises RenderError carrying the tool's stderr (or a fallback message); missing output files raise RenderError. The PPM is validated by parse_ppm. When the cache reaches CACHE_LIMIT entries it is cleared entirely before inserting. Temp files live in a per-instance mkdtemp directory removed by close().
Key input (read_key): select with the timeout returns None when nothing is ready; end of stream maps to "q"; a lone non-escape byte decodes as UTF-8 with replacement; an escape prefix collects up to 8 bytes with 30 millisecond gaps, stopping once the last byte is alphabetic or a tilde, and returns the sequence decoded as latin-1. Recognized sequences include arrow keys, PgUp and PgDn, Home/End variants, and application-mode Home/End.
Display (Viewer): page_index and zoom are clamped at construction (page to [1, count], zoom to [MIN_ZOOM, MAX_ZOOM]; a zero page count raises RenderError "document contains no pages"). view_rows is terminal lines minus one (the status line), minimum 1. render_width is the terminal columns times zoom rounded, clamped to [1, MAX_RENDER_WIDTH]. draw() renders the current page at the current width; render failures degrade to a one-pixel black raster with the error text shown in the status line (RenderError shows its message, other exceptions show "Type: message"); on success the scroll position is clamped to the rendered page. Each visible row is produced by _paint_row: two raster rows per terminal row via the half block, foreground from the upper pixel and background from the lower, black outside the raster vertically, plain spaces beyond the raster horizontally (emitting a single reset before the blank run), 24-bit SGR sequences emitted only when the color changes, and a trailing reset. The status bar is reverse video, padded or truncated to the width: normally " filename  page/count  percent  zoomx [tool] " with a right-aligned key hint when both fit, or the error note instead; percent is the vertical scroll fraction (100 when the page fits without scrolling).
Navigation: goto_page only accepts in-range indexes and resets scroll. screen_down advances a full screen (twice the view rows in pixels) and rolls into the next page at the bottom; screen_up rolls into the previous page positioned at its bottom. set_zoom clamps and no-ops when unchanged, preserving the relative vertical position across the resize. Any key press (including unrecognized ones) marks the view dirty and triggers a redraw; a terminal size change clears all renderer caches first.
Session handling in main: the file must exist and stdin and stdout must be ttys (parser.error otherwise, exit 2); Viewer construction failures exit with "tpv: could not open '<file>': <error>". The terminal is switched to raw mode after saving termios state; the alternate screen is entered, the cursor hidden, and the screen cleared; on any exit (including KeyboardInterrupt, which is swallowed) the saved terminal state is restored with TCSADRAIN, cursor and screen are restored, and the renderer temp directory is removed.

## Constraints
Stdlib only: argparse, os, re, select, shutil, subprocess, sys, tempfile, termios, tty. No third-party dependencies at all (deliberately no Pillow or numpy). Required shebang `#!/data/data/com.termux/files/usr/bin/env python` and `from __future__ import annotations`. External tools by contract: gs, pdftoppm, mutool (any one) and optionally pdfinfo, invoked with the argument shapes above and generous timeouts. Keep the PPM parsing hand-written, the half-block renderer with per-color-change SGR emission, the bounded page cache, and the raw-mode select-based key loop with a 250 millisecond poll.
"""

from __future__ import annotations
import argparse
import os
import re
import select
import shutil
import subprocess
import sys
import tempfile
import termios
import tty


RESET = "\x1b[0m"
HOME = "\x1b[H"
CLEAR = "\x1b[2J"
HIDE_CURSOR = "\x1b[?25l"
SHOW_CURSOR = "\x1b[?25h"
ENTER_ALT = "\x1b[?1049h"
LEAVE_ALT = "\x1b[?1049l"
REVERSE = "\x1b[7m"

HALF_BLOCK = "\u2580"

DEVNULL = subprocess.DEVNULL
WHITESPACE = b" \t\r\n\v\f"
PAGES_RE = re.compile(rb"^Pages:\s*(\d+)", re.MULTILINE)
NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")


def parse_ppm(data: bytes) -> tuple[int, int, bytes]:
    if len(data) < 2 or data[:2] != b"P6":
        raise RuntimeError("renderer did not produce a P6 PPM image")

    pos = 2
    n = len(data)
    fields: list[int] = []

    while len(fields) < 3:
        while pos < n and data[pos] in WHITESPACE:
            pos += 1
        if pos >= n:
            raise RuntimeError("truncated PPM header")
        if data[pos] == 0x23:
            while pos < n and data[pos] != 0x0A:
                pos += 1
            continue
        start = pos
        while pos < n and data[pos] not in WHITESPACE:
            pos += 1
        try:
            fields.append(int(data[start:pos]))
        except ValueError:
            raise RuntimeError("malformed PPM header") from None

    pos += 1
    w, h, maxval = fields
    if maxval != 255:
        raise RuntimeError(f"unsupported PPM maxval {maxval}")

    need = w * h * 3
    raster = data[pos : pos + need]
    if len(raster) != need:
        raise RuntimeError("truncated PPM raster")
    return w, h, raster


class RenderError(RuntimeError):
    pass


class Renderer:
    CACHE_LIMIT = 6
    BACKENDS = ("gs", "pdftoppm", "mutool")

    INSTALL_HINT = {"gs": "ghostscript", "pdftoppm": "poppler", "mutool": "mupdf-tools"}

    def __init__(self, path: str, backend: str | None = None) -> None:
        self.path = path
        self.tool = self._detect_tool(backend)
        self._tmp = tempfile.mkdtemp(prefix="tpv-")

        self._cache: dict[tuple[int, int], tuple[int, int, bytes]] = {}

        self._pt_cache: dict[int, tuple[float, float]] = {}
        self._count: int | None = None

    @classmethod
    def _detect_tool(cls, backend: str | None) -> str:
        if backend:
            if backend not in cls.BACKENDS:
                sys.exit(f"tpv: unknown backend {backend!r} (choose from {', '.join(cls.BACKENDS)})")
            if not shutil.which(backend):
                sys.exit(f"tpv: backend {backend!r} not found on PATH.\n    pkg install {cls.INSTALL_HINT[backend]}")
            return backend

        for name in cls.BACKENDS:
            if shutil.which(name):
                return name

        sys.exit(
            "tpv: no PDF rasteriser found.\n"
            "Install one of these Termux packages and retry:\n"
            "    pkg install ghostscript    (provides gs)\n"
            "    pkg install poppler        (provides pdftoppm + pdfinfo)\n"
            "    pkg install mupdf-tools    (provides mutool)"
        )

    def close(self) -> None:
        shutil.rmtree(self._tmp, ignore_errors=True)

    def page_count(self) -> int:
        if self._count is not None:
            return self._count

        if shutil.which("pdfinfo"):
            try:
                res = subprocess.run(["pdfinfo", self.path], stdout=subprocess.PIPE, stderr=DEVNULL, timeout=60)
                m = PAGES_RE.search(res.stdout)
                if res.returncode == 0 and m:
                    self._count = int(m.group(1))
                    return self._count
            except (OSError, subprocess.SubprocessError):
                pass

        if shutil.which("gs"):
            script = f"{self._ps_string(self.path)} (r) file runpdfbegin pdfpagecount == quit"
            argv = ["gs", "-q", "-dNODISPLAY", "-dBATCH", "-dNOPAUSE", f"--permit-file-read={self.path}", "-c", script]
            try:
                res = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
                if res.returncode == 0:
                    self._count = int(res.stdout.strip() or b"0")
                    if self._count:
                        return self._count
            except (OSError, subprocess.SubprocessError, ValueError):
                pass

        if shutil.which("mutool"):
            try:
                res = subprocess.run(["mutool", "info", self.path], stdout=subprocess.PIPE, stderr=DEVNULL, timeout=60)
                m = PAGES_RE.search(res.stdout)
                if res.returncode == 0 and m:
                    self._count = int(m.group(1))
                    return self._count
            except (OSError, subprocess.SubprocessError):
                pass

        raise RenderError("could not determine the page count")

    @staticmethod
    def _ps_string(s: str) -> str:
        return "(" + "".join("\\" + c if c in "()\\" else c for c in s) + ")"

    def _gs_page_points(self, index: int) -> tuple[float, float]:
        hit = self._pt_cache.get(index)
        if hit is not None:
            return hit

        p = index + 1
        pdf = self._ps_string(self.path)

        script = (
            f"{pdf} (r) file runpdfbegin "
            f"{p} pdfgetpage "
            f"dup /CropBox known {{ /CropBox get }} {{ pop /MediaBox get }} ifelse "
            f"{{ == == == == }} stopped pop "
            f"{p} pdfgetpage /Rotate known "
            f"{{ {p} pdfgetpage /Rotate get }} {{ 0 }} ifelse == "
            f"quit"
        )
        argv = ["gs", "-q", "-dNODISPLAY", "-dBATCH", "-dNOPAUSE", f"--permit-file-read={self.path}", "-c", script]
        try:
            res = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
        except (OSError, subprocess.SubprocessError) as exc:
            raise RenderError(f"gs page query failed: {exc}") from None
        if res.returncode != 0:
            msg = res.stderr.decode("utf-8", "replace").strip()
            raise RenderError(msg or "gs page query failed")

        lines = [ln.strip() for ln in res.stdout.decode("latin-1").splitlines() if ln.strip()]

        nums = [float(v) for v in NUMBER_RE.findall(" ".join(lines))]
        if len(nums) < 5:
            raise RenderError("gs page query returned unexpected output")

        llx, lly, urx, ury = nums[:4]
        rotate = int(nums[-1])

        w = abs(urx - llx)
        h = abs(ury - lly)
        if rotate % 180 == 90:
            w, h = h, w
        if w <= 0 or h <= 0:
            raise RenderError("gs reported an empty page")

        self._pt_cache[index] = (w, h)
        return w, h

    def _wipe_tmp(self) -> None:
        for name in os.listdir(self._tmp):
            try:
                os.unlink(os.path.join(self._tmp, name))
            except OSError:
                pass

    def _run_gs(self, index: int, width: int) -> bytes:
        pw, _ph = self._gs_page_points(index)
        dpi = max(4.0, width * 72.0 / pw)

        out = os.path.join(self._tmp, "page.ppm")
        argv = [
            "gs",
            "-q",
            "-dBATCH",
            "-dNOPAUSE",
            "-sDEVICE=ppmraw",
            "-dUseCropBox",
            "-dTextAlphaBits=4",
            "-dGraphicsAlphaBits=4",
            f"-r{dpi:.3f}",
            f"-dFirstPage={index + 1}",
            f"-dLastPage={index + 1}",
            f"-sOutputFile={out}",
            self.path,
        ]
        res = subprocess.run(argv, stdout=DEVNULL, stderr=subprocess.PIPE, timeout=300)
        if res.returncode != 0:
            raise RenderError(res.stderr.decode("utf-8", "replace").strip() or "gs failed")
        try:
            with open(out, "rb") as fh:
                return fh.read()
        except OSError:
            raise RenderError("gs produced no output") from None

    def _run_pdftoppm(self, index: int, width: int) -> bytes:
        self._wipe_tmp()
        root = os.path.join(self._tmp, "page")
        argv = [
            "pdftoppm",
            "-f",
            str(index + 1),
            "-l",
            str(index + 1),
            "-scale-to-x",
            str(width),
            "-scale-to-y",
            "-1",
            "-singlefile",
            self.path,
            root,
        ]
        res = subprocess.run(argv, stdout=DEVNULL, stderr=subprocess.PIPE, timeout=300)
        if res.returncode != 0:
            raise RenderError(res.stderr.decode("utf-8", "replace").strip() or "pdftoppm failed")

        out = root + ".ppm"
        if not os.path.exists(out):
            leftovers = [os.path.join(self._tmp, f) for f in sorted(os.listdir(self._tmp))]
            if not leftovers:
                raise RenderError("pdftoppm produced no output")
            out = leftovers[0]

        with open(out, "rb") as fh:
            return fh.read()

    def _run_mutool(self, index: int, width: int) -> bytes:
        out = os.path.join(self._tmp, "page.ppm")
        argv = ["mutool", "draw", "-F", "ppm", "-o", out, "-w", str(width), self.path, str(index + 1)]
        res = subprocess.run(argv, stdout=DEVNULL, stderr=subprocess.PIPE, timeout=300)
        if res.returncode != 0:
            raise RenderError(res.stderr.decode("utf-8", "replace").strip() or "mutool draw failed")
        try:
            with open(out, "rb") as fh:
                return fh.read()
        except OSError:
            raise RenderError("mutool draw produced no output") from None

    def page(self, index: int, width: int) -> tuple[int, int, bytes]:
        key = (index, width)
        hit = self._cache.get(key)
        if hit is not None:
            return hit

        runner = {"gs": self._run_gs, "pdftoppm": self._run_pdftoppm, "mutool": self._run_mutool}[self.tool]
        try:
            raw = runner(index, width)
        except subprocess.TimeoutExpired:
            raise RenderError(f"{self.tool} timed out") from None

        result = parse_ppm(raw)

        if len(self._cache) >= self.CACHE_LIMIT:
            self._cache.clear()
        self._cache[key] = result
        return result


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
    MAX_RENDER_WIDTH = 4000

    def __init__(self, path: str, page: int = 1, zoom: float = 1.0, backend: str | None = None) -> None:
        self.path = path
        self.renderer = Renderer(path, backend)
        self.page_count = self.renderer.page_count()
        if self.page_count == 0:
            raise RenderError("document contains no pages")

        self.page_index = max(0, min(page - 1, self.page_count - 1))
        self.zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, zoom))
        self.x = 0
        self.y = 0
        self.running = True

    def term_size(self) -> tuple[int, int]:
        size = shutil.get_terminal_size((80, 24))
        return size.columns, size.lines

    def view_rows(self) -> int:
        _, lines = self.term_size()
        return max(1, lines - 1)

    def render_width(self) -> int:
        cols, _ = self.term_size()
        return max(1, min(self.MAX_RENDER_WIDTH, int(round(cols * self.zoom))))

    def page_px_size(self) -> tuple[int, int]:
        w, h, _ = self.renderer.page(self.page_index, self.render_width())
        return w, h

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

    def _status(self, cols: int, note: str = "") -> str:
        name = os.path.basename(self.path)
        if note:
            line = f" {note} "
        else:
            try:
                _, h = self.page_px_size()
            except RenderError:
                h = 0
            max_y = max(0, h - self.view_rows() * 2)
            pct = 100 if max_y == 0 else int(round(100 * self.y / max_y))
            line = (
                f" {name}  {self.page_index + 1}/{self.page_count}  {pct:3d}%  {self.zoom:.2f}x [{self.renderer.tool}] "
            )
        hint = " q quit  n/p page  j/k scroll  +/- zoom "
        if len(line) + len(hint) <= cols:
            line = line + " " * (cols - len(line) - len(hint)) + hint
        return REVERSE + line[:cols].ljust(cols) + RESET

    def draw(self) -> None:
        cols, _ = self.term_size()
        rows = self.view_rows()
        width = self.render_width()

        error: str | None = None
        try:
            w, h, data = self.renderer.page(self.page_index, width)
        except RenderError as exc:
            error = str(exc)
            w = h = 1
            data = b"\x00\x00\x00"
        except Exception as exc:  # noqa: BLE001
            error = f"{type(exc).__name__}: {exc}"
            w = h = 1
            data = b"\x00\x00\x00"

        if error is None:
            max_y = max(0, h - rows * 2)
            self.y = max(0, min(self.y, max_y))
            max_x = max(0, w - cols)
            self.x = max(0, min(self.x, max_x))

        buf = [HOME]
        if error:
            buf.append(RESET)
            buf.append(f" {error} ".ljust(cols)[:cols])
            for _ in range(rows - 1):
                buf.append("\r\n")
        else:
            for row in range(rows):
                buf.append(self._paint_row(data, w, h, self.y + row * 2, self.x, cols))

                buf.append("\r\n")

        buf.append(RESET)
        buf.append(self._status(cols, error or ""))
        sys.stdout.write("".join(buf))
        sys.stdout.flush()

    def goto_page(self, index: int) -> None:
        if 0 <= index < self.page_count:
            self.page_index = index
            self.x = self.y = 0

    def screen_down(self) -> None:
        step = self.view_rows() * 2
        _, h = self.page_px_size()
        max_y = max(0, h - step)
        if self.y >= max_y:
            if self.page_index + 1 < self.page_count:
                self.page_index += 1
                self.x = self.y = 0
        else:
            self.y = min(self.y + step, max_y)

    def screen_up(self) -> None:
        step = self.view_rows() * 2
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
        old_w = self.render_width()
        _, old_h = self.page_px_size()
        frac = self.y / old_h if old_h else 0.0
        self.zoom = value
        new_w = self.render_width()

        new_h = max(1, round(old_h * new_w / old_w))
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

                self.renderer._cache.clear()
                self.renderer._pt_cache.clear()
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
    parser.add_argument(
        "-b",
        "--backend",
        choices=Renderer.BACKENDS,
        default=None,
        help="PDF rasteriser to use (default: first one found on PATH)",
    )
    args = parser.parse_args(argv)

    if not os.path.isfile(args.file):
        parser.error(f"no such file: {args.file}")
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error("must be run from an interactive terminal")

    try:
        viewer = Viewer(args.file, args.page, args.zoom, args.backend)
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
        viewer.renderer.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
