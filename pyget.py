#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement dl (module pyget.py), a pip-style download manager with three interchangeable HTTP backends, resumable .part downloads, skip-if-present behavior, parallel URL downloads, and a self-drawn multi-bar terminal progress display.

## Goal
Download one or more HTTP URLs from the command line or URL list files, concurrently (default 4 jobs), to the current directory, resuming interrupted transfers through per-URL hidden .part files and HTTP Range requests, with a live pip-flavoured progress view that collapses to final one-line summaries.

## Interface
Version and tuning constants: __version__ "2.0.0"; CHUNK_SMALL 65536, CHUNK_MEDIUM 262144, CHUNK_LARGE 1048576; BIG_FILE_THRESHOLD 10485760, HUGE_FILE_THRESHOLD 104857600; USER_AGENT "dl/2.0.0 (pip-style download manager)"; bar glyphs FULL (heavy horizontal line), HEAD (right three-eighths block), EMPTY (space); STOP, a module-global threading.Event used to stop all downloads.

Formatting helpers: fmt_size(n) -> str ("?" for None; MB above one million with one decimal, kB forms, else bytes); fmt_pair(done, total) -> str (bytes under one thousand, kB under one million, else MB); fmt_time(seconds) -> str ("--:--:--" for None, negative, or NaN; else H:MM:SS); fmt_bar(fraction, width, spin=0) -> str (width <= 0 empty; None fraction renders a moving block spinner driven by spin; otherwise a clamped fraction renders full blocks, one head block, then empties); shorten(url, n=42) -> str (URL path basename, truncated with an ellipsis character). pick_chunk_size(total) -> int — None gives medium, at least the huge threshold gives large, at least the big threshold gives medium, else small.

Classes:
- Bar(label, total=None): done, speed, spin, finished, failed, skipped, error, monotonic start; elapsed property (floor 1e-6); _tick exponential moving average speed (weights 0.6 old / 0.4 instant, at most every 0.15 s); _eta; render(width) returning, by state: "label  already downloaded (size)" when skipped, "label: error: msg" when failed, "label  size in time (rate/s)" when finished, else a progress line pairing fmt_pair, speed per second, and eta, with the bar filling leftover width and the label dropped when it does not fit.
- Progress(stream=None, enabled=None, final=True): context manager; enabled defaults to stream isatty; a daemon thread repaints every 0.1 s under an RLock, bumping each bar's spin; repaint moves the cursor up by the number of previously drawn lines (ANSI cursor-up) and rewrites each line prefixed with the ANSI clear-line sequence; width from shutil.get_terminal_size columns minus 1, minimum 24; close() stops the thread, erases the drawn lines, and when final prints each bar's rendered line once.
- StreamInfo dataclass: status: int, total_length: Optional[int], content_disposition: Optional[str].
- Backend(ABC) with abstract open(url, offset, timeout) as a context manager yielding (StreamInfo, chunk-iterator). PurePythonBackend (name "python") uses urllib.request with the User-Agent header and Accept-Encoding identity, adds a Range header when offset is positive, derives status (default 200), Content-Length and Content-Disposition from the response, chooses the chunk size from total length, honors STOP, and closes the response in a finally. RequestsBackend (name "requests") lazily imports requests, GETs with stream=True, allow_redirects=True, raise_for_status, and iterates iter_content. PycurlBackend (name "pycurl") lazily imports pycurl and performs the transfer on a daemon thread with write and header callbacks feeding a queue: the header callback resets state on each HTTP status line, records lowercased headers, and signals headers-ready after the blank line of a non-3xx response; open waits headers-ready up to timeout plus 5 seconds, raises the captured error or "no response received" when no status arrived, and its chunk iterator re-raises transfer errors and terminates on a None sentinel; a stop flag makes the write callback abort the transfer.
get_backend(name) -> Backend — "python" always; "requests"/"pycurl" exit via SystemExit with a pip-install hint on ImportError; unknown names exit with "unknown backend: X".

Filename helpers: _sanitize(name) — strip directory components (backslashes treated as separators), quotes, and NUL bytes; reject empty, ".", "..". parse_content_disposition(cd) -> Optional[str] — try, in order, an RFC 5987 filename-star form (charset and language stripped, URL-unquoted), a quoted filename form, and a bare filename form, all case-insensitive. guess_from_url(url) -> str — URL path basename or "index.html". filename_from_info(info, url) — disposition name or URL guess. unique_path(path) -> Path — "stem (i)suffix" numbering. part_path(outdir, url) -> Path — outdir / ".dl-" + first 12 hex chars of the sha1 of the URL + ".part".

download_one(progress, backend, url, dest_hint, outdir, resume, timeout) -> tuple[Path, bool] — see below. collect_urls(args, parser) -> list[str]. build_parser() -> argparse.ArgumentParser. main(argv: Optional[list[str]] = None) -> int.

CLI (prog "dl", RawDescriptionHelpFormatter, examples epilog): positional urls (nargs "*"); -f/--file action append (URL list file: one URL per line, blank and hash-prefixed lines ignored; missing file is a parser error); -b/--backend choices python/requests/pycurl default python; -o/--output PATH (single URL only); -j/--jobs int default 4; --no-resume; --timeout float 30.0; -q/--quiet; -V/--version action version printing "dl 2.0.0". Exit codes: 0 success, 1 any download failed, 130 interrupted; parser.error (exit 2) for no URLs, -o with multiple URLs, jobs below 1, or a nonexistent output directory.

## Behavior and Invariants
main validates via parser.error, uses the current working directory as outdir, and passes dest_hint only to the first URL. Downloads run in a ThreadPoolExecutor with min(jobs, len(urls)) workers; each future wraps download_one: compute the part path and resume offset (part size when resuming and the part exists); open the backend; non-2xx status raises "HTTP N"; when a Range was sent but status is not 206, reset the offset and delete the stale part; resolve the final name from dest_hint (absolute, or relative to outdir) or from Content-Disposition/URL; when the final file already exists with non-zero size, mark the bar skipped, drop the stale part, and return (final, True); otherwise stream chunks into the part file (append and seek when resuming, else write), update bar.done per chunk, abort with KeyboardInterrupt when STOP is set, flush and fsync, and fail with "truncated download (done/total bytes)" when the received total falls short of the advertised length; on success atomically replace the part with the final path (finished, return (final, False)); any exception marks the bar failed with a type-and-message string and re-raises. KeyboardInterrupt while collecting futures sets interrupted and STOP and cancels pending futures; finally, STOP is set and the pool shuts down waiting with cancelled futures. With -q no per-file failure lines and no summary print; otherwise failures print "dl: url: exception" to stderr, "interrupted" appears when interrupted, and a summary line lists downloaded/skipped/failed counts with total new bytes and elapsed time.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations". Stdlib: abc, argparse, contextlib, dataclasses, hashlib, os, pathlib, queue, re, shutil, sys, threading, time, typing, urllib (error, parse, request), concurrent.futures (imported in main). Third-party requests and pycurl are imported lazily inside their backend constructors only; the default backend uses only urllib. __main__ wraps main with a KeyboardInterrupt handler exiting 130.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
import argparse
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import queue
import re
import shutil
import sys
import threading
import time
from typing import Any, Iterator
import urllib.error
import urllib.parse
import urllib.request


__version__ = "2.0.0"

CHUNK_SMALL: int = 64 * 1024
CHUNK_MEDIUM: int = 256 * 1024
CHUNK_LARGE: int = 1024 * 1024
BIG_FILE_THRESHOLD: int = 10 * 1024 * 1024
HUGE_FILE_THRESHOLD: int = 100 * 1024 * 1024

USER_AGENT: str = f"dl/{__version__} (pip-style download manager)"

FULL, HEAD, EMPTY = "━", "╸", " "

STOP = threading.Event()


def fmt_size(n: float | None) -> str:
    if n is None:
        return "?"
    if n > 1000 * 1000:
        return f"{n / 1e6:.1f} MB"
    if n > 10 * 1000:
        return f"{n / 1000:.0f} kB"
    if n > 1000:
        return f"{n / 1000:.1f} kB"
    return f"{n:.0f} bytes"


def fmt_pair(done: float, total: float) -> str:
    if total < 1000:
        return f"{done:.0f}/{total:.0f} bytes"
    if total < 1000 * 1000:
        return f"{done / 1e3:.1f}/{total / 1e3:.1f} kB"
    return f"{done / 1e6:.1f}/{total / 1e6:.1f} MB"


def fmt_time(seconds: float | None) -> str:
    if seconds is None or seconds < 0 or seconds != seconds:
        return "--:--:--"
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}"


def fmt_bar(fraction: float | None, width: int, spin: int = 0) -> str:
    if width <= 0:
        return ""
    if fraction is None:
        block = max(1, width // 5)
        pos = spin % (width + block) - block
        return "".join(FULL if pos <= i < pos + block else EMPTY for i in range(width))
    frac = min(max(fraction, 0.0), 1.0)
    filled = int(frac * width)
    if filled >= width:
        return FULL * width
    return FULL * filled + HEAD + EMPTY * (width - filled - 1)


def shorten(url: str, n: int = 42) -> str:
    path = urllib.parse.urlparse(url).path
    name = Path(path).name or url
    return name if len(name) <= n else name[: n - 1] + "…"


def pick_chunk_size(total: int | None) -> int:
    if total is None:
        return CHUNK_MEDIUM
    if total >= HUGE_FILE_THRESHOLD:
        return CHUNK_LARGE
    if total >= BIG_FILE_THRESHOLD:
        return CHUNK_MEDIUM
    return CHUNK_SMALL


class Bar:
    def __init__(self, label: str, total: int | None = None) -> None:
        self.label: str = label
        self.total: int | None = total
        self.done: int = 0
        self.speed: float = 0.0
        self.spin: int = 0
        self.finished: bool = False
        self.failed: bool = False
        self.skipped: bool = False
        self.error: str | None = None
        self.start: float = time.monotonic()
        self._last_t: float = self.start
        self._last_d: int = 0

    @property
    def elapsed(self) -> float:
        return max(time.monotonic() - self.start, 1e-6)

    def _tick(self) -> None:
        now = time.monotonic()
        dt = now - self._last_t
        if dt < 0.15:
            return
        inst = (self.done - self._last_d) / dt
        self.speed = inst if self.speed <= 0 else 0.6 * self.speed + 0.4 * inst
        self._last_t, self._last_d = now, self.done

    def _eta(self) -> float | None:
        if not self.total or self.speed <= 0:
            return None
        return max(self.total - self.done, 0) / self.speed

    def render(self, width: int) -> str:
        if self.skipped:
            return f"{self.label}  already downloaded ({fmt_size(self.done)})"
        if self.failed:
            return f"{self.label}: error: {self.error}"
        if self.finished:
            el = self.elapsed
            rate = self.done / el if el > 0 else 0.0
            return f"{self.label}  {fmt_size(self.done)} in {fmt_time(el)} ({fmt_size(rate)}/s)"

        self._tick()

        if self.total:
            frac: float | None = self.done / self.total
            parts = [fmt_pair(self.done, self.total), f"{fmt_size(self.speed)}/s", f"eta {fmt_time(self._eta())}"]
        else:
            frac = None
            parts = [fmt_size(self.done), f"{fmt_size(self.speed)}/s"]

        tail = "  ".join(parts)
        room = width - len(tail) - 1
        prefix = ""
        if len(self.label) + 12 <= room:
            prefix = self.label + " "
            room -= len(prefix)
        if room < 5:
            return tail
        return prefix + fmt_bar(frac, room, self.spin) + " " + tail


class Progress:
    def __init__(self, stream: Any | None = None, enabled: bool | None = None, final: bool = True) -> None:
        self.stream = stream if stream is not None else sys.stdout
        if enabled is None:
            enabled = bool(getattr(self.stream, "isatty", lambda: False)())
        self.enabled = enabled
        self.final = final
        self.bars: list[Bar] = []
        self.lock = threading.RLock()
        self._drawn: int = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def add(self, bar: Bar) -> None:
        with self.lock:
            self.bars.append(bar)

    def __enter__(self) -> "Progress":
        if self.enabled:
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *exc: Any) -> bool:
        self.close()
        return False

    def _loop(self) -> None:
        while not self._stop.wait(0.1):
            self.refresh()

    def refresh(self) -> None:
        with self.lock:
            for b in self.bars:
                b.spin += 1
            self._paint()

    def _width(self) -> int:
        return max(shutil.get_terminal_size((80, 24)).columns - 1, 24)

    def _paint(self) -> None:
        if not self.bars:
            return
        width = self._width()
        lines = [b.render(width) for b in self.bars]
        out: list[str] = []
        if self._drawn:
            out.append(f"\x1b[{self._drawn}A")
        for ln in lines:
            out.append("\x1b[2K" + ln + "\n")
        self.stream.write("".join(out))
        self.stream.flush()
        self._drawn = len(lines)

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None

        with self.lock:
            if self.enabled and self._drawn:
                out = [f"\x1b[{self._drawn}A"]
                out.extend(["\x1b[2K\n"] * self._drawn)
                out.append(f"\x1b[{self._drawn}A")
                self.stream.write("".join(out))
                self._drawn = 0

            if self.final:
                width = self._width()
                for b in self.bars:
                    self.stream.write(b.render(width) + "\n")
            self.stream.flush()


@dataclass
class StreamInfo:
    status: int
    total_length: int | None
    content_disposition: str | None


class Backend(ABC):
    name: str = "?"

    @abstractmethod
    def open(self, url: str, offset: int, timeout: float) -> Iterator[tuple[StreamInfo, Iterator[bytes]]]:
        raise NotImplementedError


class PurePythonBackend(Backend):
    name = "python"

    @contextmanager
    def open(self, url: str, offset: int, timeout: float) -> Iterator[tuple[StreamInfo, Iterator[bytes]]]:
        headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
        if offset:
            headers["Range"] = f"bytes={offset}-"

        req = urllib.request.Request(url, headers=headers)
        resp = urllib.request.urlopen(req, timeout=timeout)

        try:
            status = getattr(resp, "status", 200)
            length_hdr = resp.headers.get("Content-Length")
            total = int(length_hdr) if length_hdr is not None else None

            info = StreamInfo(
                status=status, total_length=total, content_disposition=resp.headers.get("Content-Disposition")
            )
            csize = pick_chunk_size(total)

            def gen() -> Iterator[bytes]:
                while True:
                    if STOP.is_set():
                        return
                    data = resp.read(csize)
                    if not data:
                        return
                    yield data

            yield info, gen()
        finally:
            try:
                resp.close()
            except Exception:  # noqa: BLE001
                pass


class RequestsBackend(Backend):
    name = "requests"

    def __init__(self) -> None:

        import requests

        self._requests = requests

    @contextmanager
    def open(self, url: str, offset: int, timeout: float) -> Iterator[tuple[StreamInfo, Iterator[bytes]]]:
        headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
        if offset:
            headers["Range"] = f"bytes={offset}-"

        r = self._requests.get(url, headers=headers, stream=True, timeout=timeout, allow_redirects=True)
        try:
            r.raise_for_status()
            length_hdr = r.headers.get("Content-Length")
            total = int(length_hdr) if length_hdr is not None else None
            info = StreamInfo(
                status=r.status_code, total_length=total, content_disposition=r.headers.get("Content-Disposition")
            )
            csize = pick_chunk_size(total)

            def gen() -> Iterator[bytes]:
                for chunk in r.iter_content(chunk_size=csize):
                    if STOP.is_set():
                        return
                    if chunk:
                        yield chunk

            yield info, gen()
        finally:
            r.close()


class PycurlBackend(Backend):
    name = "pycurl"

    def __init__(self) -> None:

        import pycurl

        self._pc = pycurl

    @contextmanager
    def open(self, url: str, offset: int, timeout: float) -> Iterator[tuple[StreamInfo, Iterator[bytes]]]:
        pc = self._pc
        q: "queue.Queue[bytes | None]" = queue.Queue()
        headers_ready = threading.Event()
        stop_flag = threading.Event()

        state: dict[str, Any] = {"status": None, "headers": {}, "error": None}

        def write_cb(data: bytes) -> int:
            if stop_flag.is_set():
                return 0
            q.put(bytes(data))
            return len(data)

        def header_cb(data: bytes) -> int:
            line = data.decode("latin-1").rstrip("\r\n")
            if line.startswith("HTTP/"):
                state["headers"] = {}
                state["status"] = None
                try:
                    state["status"] = int(line.split()[1])
                except (IndexError, ValueError):
                    pass
            elif line == "":
                st = state["status"]
                if st is not None and not (300 <= st < 400):
                    headers_ready.set()
            elif ":" in line:
                k, v = line.split(":", 1)
                state["headers"][k.strip().lower()] = v.strip()
            return len(data)

        def run() -> None:
            try:
                curl = pc.Curl()
                try:
                    curl.setopt(pc.URL, url)
                    curl.setopt(pc.WRITEFUNCTION, write_cb)
                    curl.setopt(pc.HEADERFUNCTION, header_cb)
                    curl.setopt(pc.TIMEOUT, max(int(timeout), 1))
                    curl.setopt(pc.CONNECTTIMEOUT, max(int(timeout), 1))
                    curl.setopt(pc.FOLLOWLOCATION, True)
                    curl.setopt(pc.USERAGENT, USER_AGENT)
                    curl.setopt(pc.ACCEPT_ENCODING, "")
                    if offset:
                        curl.setopt(pc.HTTPHEADER, [f"Range: bytes={offset}-"])
                    curl.perform()
                finally:
                    curl.close()
            except Exception as exc:  # noqa: BLE001
                state["error"] = exc
            finally:
                headers_ready.set()
                q.put(None)

        t = threading.Thread(target=run, daemon=True)
        t.start()
        headers_ready.wait(timeout=timeout + 5)

        if state["error"] is not None and state["status"] is None:
            stop_flag.set()
            raise state["error"]
        if state["status"] is None:
            stop_flag.set()
            raise RuntimeError("no response received")

        hdrs = state["headers"]
        length_hdr = hdrs.get("content-length")
        total = int(length_hdr) if length_hdr is not None else None

        info = StreamInfo(
            status=state["status"], total_length=total, content_disposition=hdrs.get("content-disposition")
        )

        def gen() -> Iterator[bytes]:
            while True:
                item = q.get()
                if item is None:
                    if state["error"] is not None and not stop_flag.is_set():
                        raise state["error"]
                    return
                yield item

        try:
            yield info, gen()
        finally:
            stop_flag.set()


def get_backend(name: str) -> Backend:
    if name == "python":
        return PurePythonBackend()
    if name == "requests":
        try:
            return RequestsBackend()
        except ImportError as exc:
            raise SystemExit("backend 'requests' requires the requests package: pip install requests") from exc
    if name == "pycurl":
        try:
            return PycurlBackend()
        except ImportError as exc:
            raise SystemExit("backend 'pycurl' requires the pycurl package: pip install pycurl") from exc
    raise SystemExit(f"unknown backend: {name}")


_CD_STAR = re.compile(r"filename\*\s*=\s*[^']*''([^;]+)", re.I)
_CD_QUOTED = re.compile(r'filename\s*=\s*"([^"]*)"', re.I)
_CD_BARE = re.compile(r"filename\s*=\s*([^;]+)", re.I)


def _sanitize(name: str) -> str:
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = name.strip().strip('"').strip("'").replace("\x00", "")
    return "" if name in ("", ".", "..") else name


def parse_content_disposition(cd: str | None) -> str | None:
    if not cd:
        return None
    for pattern in (_CD_STAR, _CD_QUOTED, _CD_BARE):
        m = pattern.search(cd)
        if m:
            name = _sanitize(urllib.parse.unquote(m.group(1)))
            if name:
                return name
    return None


def guess_from_url(url: str) -> str:
    path = urllib.parse.urlparse(url).path
    name = _sanitize(urllib.parse.unquote(Path(path).name))
    return name or "index.html"


def filename_from_info(info: StreamInfo, url: str) -> str:
    return parse_content_disposition(info.content_disposition) or guess_from_url(url)


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    parent = path.parent
    i = 1
    while True:
        candidate = parent / f"{stem} ({i}){suffix}"
        if not candidate.exists():
            return candidate
        i += 1


def part_path(outdir: Path, url: str) -> Path:
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]
    return outdir / f".dl-{digest}.part"


def download_one(
    progress: Progress, backend: Backend, url: str, dest_hint: Path | None, outdir: Path, resume: bool, timeout: float
) -> tuple[Path, bool]:
    bar = Bar(shorten(url))
    progress.add(bar)

    try:
        part = part_path(outdir, url)
        offset = part.stat().st_size if (resume and part.exists()) else 0

        with backend.open(url, offset, timeout) as response:
            info, chunks = response

            if not (200 <= info.status < 300):
                raise RuntimeError(f"HTTP {info.status}")

            if offset > 0 and info.status != 206:
                offset = 0
                try:
                    part.unlink()
                except FileNotFoundError:
                    pass

            if dest_hint is not None:
                final = dest_hint if dest_hint.is_absolute() else outdir / dest_hint
            else:
                final = outdir / filename_from_info(info, url)

            if final.exists() and final.stat().st_size > 0:
                bar.done = final.stat().st_size
                bar.total = bar.done
                bar.skipped = True

                if part.exists() and offset > 0:
                    try:
                        part.unlink()
                    except FileNotFoundError:
                        pass
                return final, True

            bar.label = final.name
            total = info.total_length
            if total is not None:
                total += offset
            bar.total = total
            bar.done = offset

            mode = "r+b" if offset > 0 else "wb"
            with part.open(mode) as fh:
                if offset > 0:
                    fh.seek(offset)
                for chunk in chunks:
                    if STOP.is_set():
                        raise KeyboardInterrupt
                    if not chunk:
                        continue
                    fh.write(chunk)
                    bar.done += len(chunk)
                fh.flush()
                os.fsync(fh.fileno())

            if total is not None and bar.done < total:
                raise IOError(f"truncated download ({bar.done}/{total} bytes)")

        part.replace(final)
        bar.finished = True
        return final, False

    except BaseException as exc:  # noqa: BLE001 - re-raised to the caller
        bar.failed = True
        bar.error = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
        raise


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="dl",
        description="pip-style download manager",
        epilog=(
            "examples:\n"
            "  dl https://example.com/a.iso\n"
            "  dl -b requests -j 4 url1 url2 url3\n"
            "  dl -f urls.txt -b pycurl\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("urls", nargs="*", metavar="URL", help="URL(s) to download")
    p.add_argument(
        "-f",
        "--file",
        action="append",
        default=[],
        metavar="FILE",
        help="read URLs from FILE (one per line, '#' comments allowed); may be given multiple times",
    )
    p.add_argument(
        "-b",
        "--backend",
        default="python",
        choices=["python", "requests", "pycurl"],
        help="HTTP backend to use (default: python)",
    )
    p.add_argument(
        "-o", "--output", metavar="PATH", help="output filename (single URL only); relative paths use the CWD"
    )
    p.add_argument("-j", "--jobs", type=int, default=4, metavar="N", help="number of parallel downloads (default: 4)")
    p.add_argument("--no-resume", action="store_true", help="ignore partial files and restart from scratch")
    p.add_argument(
        "--timeout", type=float, default=30.0, metavar="SECS", help="socket timeout in seconds (default: 30)"
    )
    p.add_argument("-q", "--quiet", action="store_true", help="suppress the progress display")
    p.add_argument("-V", "--version", action="version", version=f"dl {__version__}")
    return p


def collect_urls(args: argparse.Namespace, parser: argparse.ArgumentParser) -> list[str]:
    urls: list[str] = list(args.urls)
    for path_str in args.file:
        fpath = Path(path_str)
        if not fpath.is_file():
            parser.error(f"file not found: {path_str}")
        for line in fpath.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            urls.append(line)
    return urls


def main(argv: list[str] | None = None) -> int:
    from concurrent.futures import ThreadPoolExecutor, as_completed

    parser = build_parser()
    args = parser.parse_args(argv)

    urls = collect_urls(args, parser)
    if not urls:
        parser.error("no URLs provided (give them positionally or with -f)")
    if args.output and len(urls) > 1:
        parser.error("-o/--output can only be used with a single URL")
    if args.jobs < 1:
        parser.error("-j/--jobs must be >= 1")

    outdir = Path.cwd()

    dest_hint: Path | None = None
    if args.output:
        dest_hint = Path(args.output)
        if dest_hint.is_absolute():
            if not dest_hint.parent.is_dir():
                parser.error(f"output directory does not exist: {dest_hint.parent}")
        elif dest_hint.parent != Path(".") and not (outdir / dest_hint.parent).is_dir():
            parser.error(f"output directory does not exist: {dest_hint.parent}")

    backend = get_backend(args.backend)
    resume = not args.no_resume

    stream = sys.stdout
    progress = Progress(
        stream, enabled=(not args.quiet) and bool(getattr(stream, "isatty", lambda: False)()), final=not args.quiet
    )

    results: list[tuple[str, Path | None, bool, BaseException | None]] = []
    interrupted = False
    t0 = time.monotonic()

    pool = ThreadPoolExecutor(max_workers=min(args.jobs, len(urls)))
    try:
        with progress:
            futures = {
                pool.submit(
                    download_one, progress, backend, url, dest_hint if i == 0 else None, outdir, resume, args.timeout
                ): url
                for i, url in enumerate(urls)
            }
            try:
                for fut in as_completed(futures):
                    url = futures[fut]
                    try:
                        path, skipped = fut.result()
                        results.append((url, path, skipped, None))
                    except BaseException as exc:  # noqa: BLE001
                        results.append((url, None, False, exc))
            except KeyboardInterrupt:
                interrupted = True
                STOP.set()
                for f in futures:
                    f.cancel()
    finally:
        STOP.set()
        pool.shutdown(wait=True, cancel_futures=True)

    elapsed = time.monotonic() - t0

    if not args.quiet:
        downloaded = skipped = failed = 0
        total_bytes = 0
        for url, path, was_skipped, exc in results:
            if exc is not None:
                failed += 1
                print(f"dl: {url}: {exc}", file=sys.stderr)
                continue
            if was_skipped:
                skipped += 1
                continue
            downloaded += 1
            if path is not None:
                try:
                    total_bytes += path.stat().st_size
                except OSError:
                    pass

        if interrupted:
            print("interrupted", file=sys.stderr)

        parts: list[str] = []
        if downloaded:
            parts.append(f"downloaded {downloaded}")
        if skipped:
            parts.append(f"skipped {skipped}")
        if failed:
            parts.append(f"failed {failed}")
        if parts:
            print(f"{', '.join(parts)} ({fmt_size(total_bytes)} new) in {fmt_time(elapsed)}")

    if interrupted:
        return 130
    if any(exc is not None for _, _, _, exc in results):
        return 1
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        sys.exit(130)
