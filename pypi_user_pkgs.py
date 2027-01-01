#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a command-line tool that lists every package published by a PyPI user or organisation profile and can download the latest release files of each listed package.

## Goal
Given a PyPI user/org name or a full profile URL, the tool scrapes the public profile pages on https://pypi.org, collects the package names (deduplicated, in discovery order), and always saves them to <username>.txt in the current working directory, one per line, UTF-8, with a trailing newline. With downloads enabled it queries https://pypi.org/pypi/<pkg>/json for each package and fetches the files of the latest release into <output-dir>/<package>/<filename>, skipping files above a size limit. Typical use is a Termux/Android CLI. Exit codes: 0 on full success, 1 when the profile cannot be fetched, no packages were found, or any download failed; 130 on Ctrl-C.

## Interface
Constants (part of the contract): PYPI_BASE = "https://pypi.org"; USER_AGENT = "pypi-user-packages/1.3"; DEFAULT_MAX_MIB = 10.0; CHUNK_SIZE = 65536; ARIA2C_BIN = "aria2c"; DEFAULT_BACKEND = "httpx"; DEFAULT_JOBS = 8.
Exception: FileTooLarge(Exception).
Functions (signatures exact):
- check_backend(backend: str) -> None: for "aria2c" require the binary on PATH via shutil.which, else sys.exit with a message naming the backend and install hints; for "requests", "pycurl" and "httpx" verify the library is importable, else sys.exit with "backend 'X' selected but 'X' is not installed (pip install X)"; "urllib" needs no check.
- fetch_bytes(url: str, backend: str = DEFAULT_BACKEND, timeout: float = 30.0) -> tuple[bytes, str]: returns (body, final URL after redirects). "aria2c" is treated as "urllib" here (the binary is only used for downloads). Dispatches to private _fetch_urllib / _fetch_requests / _fetch_httpx / _fetch_pycurl; every backend sends USER_AGENT and follows redirects; the pycurl backend raises urllib.error.HTTPError(url, status, "HTTP <status>", None, None) for status >= 400.
- download_file(url: str, dest: Path, backend: str, max_bytes: int, timeout: float = 60.0) -> int: creates dest.parent, downloads into a sibling temp file named dest.name + ".part", renames it onto dest on success, unlinks the temp on any failure before re-raising; returns bytes written.
- download_all(tasks: list[tuple[str, Path]], backend: str, max_bytes: int, timeout: float, on_event) -> None: with backend "httpx" run all tasks through asyncio (DEFAULT_JOBS concurrent transfers guarded by a semaphore, streaming CHUNK_SIZE chunks with the same Content-Length and running-total guards, same temp-then-rename atomicity, exceptions captured per task, results delivered via asyncio.as_completed); every other backend runs tasks sequentially through download_file. Each finished task triggers on_event("done", dest, written_or_None, exception_or_None).
- resolve_profile_url(target: str) -> str: unchanged when it contains "://", else PYPI_BASE + "/user/" + target.strip("/") + "/".
- extract_username(target: str) -> str: strip, drop trailing slashes, take the last path segment of a URL, replace every character outside A-Za-z0-9._- with "_", return "pypi_user" when nothing remains.
- save_package_list(names: list[str], username: str) -> Path: writes the list to Path.cwd() / (username + ".txt") and returns that path.
- collect_packages(start_url: str, backend: str, timeout: float, quiet: bool = False) -> tuple[list[str], str]: paginated scraper described below; returns (names, final URL).
- fetch_package_files(name: str, backend: str, timeout: float) -> tuple[str, list]: the JSON "info.version" and "urls" list.
- _mib(n: int) -> str: two-decimal MiB rendering, e.g. "1.50 MiB".
- build_parser() -> argparse.ArgumentParser and main(argv=None) -> int.
Internal parser class _ProfileParser(html.parser.HTMLParser) collects hrefs matching ^/project/([^/?#]+)/?$ (preferring anchors whose class contains "package-snippet", falling back to all project hrefs) and every ?page=N or &page=N number; project_names() returns unique names in document order.

## CLI contract
prog "pypi_user_packages.py", RawDescriptionHelpFormatter. Positional: user (PyPI user/org name or full profile URL). Flags: -d/--download store_true (download latest releases); -b/--backend choices ("httpx", "urllib", "requests", "pycurl", "aria2c"), default httpx; -o/--output type Path default Path("pypi-packages"); -m/--max-size type float default 10.0, metavar MIB; -t/--timeout type float default 30.0 (per-request seconds); -q/--quiet store_true (suppress stderr progress).

## Behavior and invariants
- Pagination: fetch a page, parse it, extend the name list with unseen names. Continue to page current+1 (rebuilt from the final URL with ?page=N) only while the last page yielded new names, the parser saw a page number greater than the current one, and the next page was not visited before; otherwise stop. "  ... fetching page N" goes to stderr unless quiet.
- Size guard per download backend, two layers: reject early when the Content-Length header exceeds max_bytes, and raise FileTooLarge mid-stream as soon as the running total exceeds it. The pycurl backend implements the abort with a write callback returning 0 past the limit and translates the resulting libcurl error into FileTooLarge. The aria2c backend runs the binary with fixed flags (no config file, quiet, error-level console log, no file allocation, no resume, no auto-renaming, overwrite allowed, certificate check on, tool user agent, integer timeout, max-tries 3, --max-filesize, --out and --dir pointing at the temp path) under a subprocess timeout of timeout + 60 seconds; a nonzero exit or missing output raises FileTooLarge when the stderr mentions the size limit, otherwise RuntimeError with the stderr; a still-too-large completed file is deleted and raises FileTooLarge; leftover .aria2 control files are removed.
- main flow: resolve URL and username; stderr "Fetching <url> ..." unless quiet; fetch failure prints "error: could not fetch the profile page: <exc>" and returns 1; a redirect prints "  resolved to <final>" to stderr; an empty list prints "No packages found on that profile page." and returns 1; then stdout prints "<n> package(s) -> <path>" followed by one two-space-indented name per line. Without -d return 0 here. Download phase: mkdir the output dir; header line names backend, limit and (httpx only) jobs; per package, metadata errors go to stderr as "<prefix>: metadata error: <exc>" and skip the package; print "<prefix> <version>"; oversize files print a "skip" line; existing destination files print "have" and are counted; the rest queue for download. The on_event callback prints "got  <file> (<MiB>)", "skip <file> (<reason>)" for FileTooLarge, or "fail <file>: <exc>" to stderr counting a failure. Downloads use timeout = max(args.timeout, 60.0). The final stdout line reports downloaded, already-present and failed counts plus the resolved output dir; return 0 only when failures == 0.
- KeyboardInterrupt at top level exits with code 130.

## Constraints
 and from __future__ import annotations. Stdlib plus the backend libraries httpx, requests and pycurl, each imported lazily inside its backend function so only the selected backend's dependency is needed at runtime (httpx additionally powers the default parallel downloader). Contracts as used: httpx.get and httpx.AsyncClient(headers, timeout, follow_redirects=True, limits with unlimited connections), client.stream("GET", url) with resp.aiter_bytes; requests.get(stream=True) with resp.iter_content; pycurl Curl with URL/FOLLOWLOCATION/MAXREDIRS/TIMEOUT/USERAGENT/WRITEFUNCTION options and RESPONSE_CODE/EFFECTIVE_URL info. Keep the chunked streaming design and the temp-file-plus-rename atomicity for every download.

## Known Issues
The shipped check_backend wraps empty try/pass bodies in except ImportError, so missing requests/pycurl/httpx are never detected. The required behavior is a real import probe as specified in the Interface section; keep the same exit messages.
"""

from __future__ import annotations
import argparse
import asyncio
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.error import HTTPError


PYPI_BASE = "https://pypi.org"
USER_AGENT = "pypi-user-packages/1.3"
DEFAULT_MAX_MIB = 10.0
CHUNK_SIZE = 64 * 1024
ARIA2C_BIN = "aria2c"
DEFAULT_BACKEND = "httpx"
DEFAULT_JOBS = 8

_PROJECT_RE = re.compile(r"^/project/([^/?#]+)/?$")
_PAGE_RE = re.compile(r"[?&]page=(\d+)")


class _ProfileParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._snippet_hrefs: list[str] = []
        self._all_project_hrefs: list[str] = []
        self.page_numbers: set[int] = set()

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        attrs = dict(attrs)
        href = attrs.get("href") or ""

        m = _PAGE_RE.search(href)
        if m:
            self.page_numbers.add(int(m.group(1)))

        if _PROJECT_RE.match(href):
            self._all_project_hrefs.append(href)
            classes = (attrs.get("class") or "").split()
            if "package-snippet" in classes:
                self._snippet_hrefs.append(href)

    def project_names(self) -> list[str]:
        hrefs = self._snippet_hrefs or self._all_project_hrefs
        names: list[str] = []
        seen: set[str] = set()
        for href in hrefs:
            match = _PROJECT_RE.match(href)
            if not match:
                continue
            name = match.group(1)
            if name not in seen:
                seen.add(name)
                names.append(name)
        return names


def _page_of(url: str) -> int:
    m = re.search(r"[?&]page=(\d+)", url)
    return int(m.group(1)) if m else 1


def _with_page(url: str, page: int) -> str:
    return f"{url.split('?', 1)[0]}?page={page}"


def check_backend(backend: str) -> None:
    if backend == "requests":
        try:
            pass
        except ImportError:
            sys.exit("backend 'requests' selected but 'requests' is not installed (pip install requests)")
    elif backend == "pycurl":
        try:
            pass
        except ImportError:
            sys.exit("backend 'pycurl' selected but 'pycurl' is not installed (pip install pycurl)")
    elif backend == "aria2c":
        if shutil.which(ARIA2C_BIN) is None:
            sys.exit(
                f"backend 'aria2c' selected but '{ARIA2C_BIN}' was not found "
                "on PATH (install aria2, e.g. 'apt install aria2' or "
                "'brew install aria2')"
            )
    elif backend == "httpx":
        try:
            pass
        except ImportError:
            sys.exit("backend 'httpx' selected but 'httpx' is not installed (pip install httpx)")


def fetch_bytes(url: str, backend: str = DEFAULT_BACKEND, timeout: float = 30.0):
    if backend == "aria2c":
        backend = "urllib"

    if backend == "pycurl":
        return _fetch_pycurl(url, timeout)
    if backend == "requests":
        return _fetch_requests(url, timeout)
    if backend == "httpx":
        return _fetch_httpx(url, timeout)
    return _fetch_urllib(url, timeout)


def _fetch_urllib(url: str, timeout: float):
    from urllib.request import Request, urlopen

    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=timeout) as resp:
        return resp.read(), resp.geturl()


def _fetch_requests(url: str, timeout: float):

    import requests

    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()
    return resp.content, resp.url


def _fetch_httpx(url: str, timeout: float):

    import httpx

    resp = httpx.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout, follow_redirects=True)
    resp.raise_for_status()
    return resp.content, str(resp.url)


def _fetch_pycurl(url: str, timeout: float):

    import pycurl

    buf = io.BytesIO()
    curl = pycurl.Curl()
    try:
        curl.setopt(pycurl.URL, url)
        curl.setopt(pycurl.FOLLOWLOCATION, True)
        curl.setopt(pycurl.MAXREDIRS, 10)
        curl.setopt(pycurl.TIMEOUT, int(timeout))
        curl.setopt(pycurl.USERAGENT, USER_AGENT)
        curl.setopt(pycurl.WRITEFUNCTION, buf.write)
        curl.perform()
        status = curl.getinfo(pycurl.RESPONSE_CODE)
        effective = curl.getinfo(pycurl.EFFECTIVE_URL)
    finally:
        curl.close()
    if status >= 400:
        raise HTTPError(url, status, f"HTTP {status}", None, None)
    return buf.getvalue(), effective


class FileTooLarge(Exception):
    pass


def download_file(url: str, dest: Path, backend: str, max_bytes: int, timeout: float = 60.0) -> int:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.parent / (dest.name + ".part")

    try:
        if backend == "pycurl":
            written = _download_pycurl(url, tmp, max_bytes, timeout)
        elif backend == "requests":
            written = _download_requests(url, tmp, max_bytes, timeout)
        elif backend == "aria2c":
            written = _download_aria2c(url, tmp, max_bytes, timeout)
        else:
            written = _download_urllib(url, tmp, max_bytes, timeout)
        tmp.replace(dest)
        return written
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _download_urllib(url: str, tmp: Path, max_bytes: int, timeout: float) -> int:
    from urllib.request import Request, urlopen

    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=timeout) as resp:
        declared = resp.headers.get("Content-Length")
        if declared and int(declared) > max_bytes:
            raise FileTooLarge(f"Content-Length {declared} > {max_bytes}")
        written = 0
        with open(tmp, "wb") as fh:
            while True:
                chunk = resp.read(CHUNK_SIZE)
                if not chunk:
                    break
                written += len(chunk)
                if written > max_bytes:
                    raise FileTooLarge(f"exceeded {max_bytes} bytes")
                fh.write(chunk)
    return written


def _download_requests(url: str, tmp: Path, max_bytes: int, timeout: float) -> int:

    import requests

    written = 0
    with requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout, stream=True) as resp:
        resp.raise_for_status()
        declared = resp.headers.get("Content-Length")
        if declared and int(declared) > max_bytes:
            raise FileTooLarge(f"Content-Length {declared} > {max_bytes}")
        with open(tmp, "wb") as fh:
            for chunk in resp.iter_content(chunk_size=CHUNK_SIZE):
                if not chunk:
                    continue
                written += len(chunk)
                if written > max_bytes:
                    raise FileTooLarge(f"exceeded {max_bytes} bytes")
                fh.write(chunk)
    return written


def _download_pycurl(url: str, tmp: Path, max_bytes: int, timeout: float) -> int:

    import pycurl

    written = 0
    aborted = False
    fh = open(tmp, "wb")
    curl = pycurl.Curl()

    def _write(data: bytes) -> int:
        nonlocal written, aborted
        written += len(data)
        if written > max_bytes:
            aborted = True
            return 0
        return fh.write(data)

    try:
        curl.setopt(pycurl.URL, url)
        curl.setopt(pycurl.FOLLOWLOCATION, True)
        curl.setopt(pycurl.MAXREDIRS, 10)
        curl.setopt(pycurl.TIMEOUT, int(timeout))
        curl.setopt(pycurl.USERAGENT, USER_AGENT)
        curl.setopt(pycurl.WRITEFUNCTION, _write)
        curl.perform()
        status = curl.getinfo(pycurl.RESPONSE_CODE)
    except pycurl.error as exc:
        if aborted:
            raise FileTooLarge(f"exceeded {max_bytes} bytes") from exc
        raise
    finally:
        curl.close()
        fh.close()

    if status >= 400:
        raise HTTPError(url, status, f"HTTP {status}", None, None)
    return written


def _download_aria2c(url: str, tmp: Path, max_bytes: int, timeout: float) -> int:
    cmd = [
        ARIA2C_BIN,
        "--no-conf=true",
        "--quiet=true",
        "--console-log-level=error",
        "--file-allocation=none",
        "--continue=false",
        "--auto-file-renaming=false",
        "--allow-overwrite=true",
        "--check-certificate=true",
        f"--user-agent={USER_AGENT}",
        f"--timeout={int(timeout)}",
        "--max-tries=3",
        f"--max-filesize={max_bytes}",
        f"--out={tmp.name}",
        f"--dir={tmp.parent}",
        url,
    ]

    try:
        result = subprocess.run(cmd, capture_output=True, timeout=timeout + 60, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("aria2c timed out") from exc

    stderr_text = result.stderr.decode("utf-8", "replace").strip()

    if result.returncode != 0 or not tmp.exists():
        low = stderr_text.lower()
        if "max-filesize" in low or "too large" in low or "exceeds" in low:
            raise FileTooLarge(stderr_text or f"exceeded {max_bytes} bytes")
        raise RuntimeError(f"aria2c failed (exit {result.returncode}): {stderr_text or '<no stderr>'}")

    size = tmp.stat().st_size
    if size > max_bytes:
        tmp.unlink(missing_ok=True)
        raise FileTooLarge(f"downloaded {size} bytes > {max_bytes}")

    tmp.with_name(tmp.name + ".aria2").unlink(missing_ok=True)
    return size


async def _download_one_async(
    client, url: str, dest: Path, max_bytes: int, sem: asyncio.Semaphore
) -> tuple[Path, int | None, Exception | None]:
    async with sem:
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.parent / (dest.name + ".part")
        written = 0

        try:
            async with client.stream("GET", url) as resp:
                resp.raise_for_status()

                declared = resp.headers.get("Content-Length")
                if declared and int(declared) > max_bytes:
                    raise FileTooLarge(f"Content-Length {declared} > {max_bytes}")

                with open(tmp, "wb") as fh:
                    async for chunk in resp.aiter_bytes(CHUNK_SIZE):
                        if not chunk:
                            continue
                        written += len(chunk)
                        if written > max_bytes:
                            raise FileTooLarge(f"exceeded {max_bytes} bytes")
                        fh.write(chunk)

            tmp.replace(dest)
            return dest, written, None
        except BaseException as exc:  # noqa: BLE001
            tmp.unlink(missing_ok=True)
            return dest, None, exc


async def _download_all_async(
    tasks: list[tuple[str, Path]], max_bytes: int, timeout: float, jobs: int, on_event
) -> None:

    import httpx

    sem = asyncio.Semaphore(jobs)

    limits = httpx.Limits(max_connections=None, max_keepalive_connections=None)

    async with httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT}, timeout=timeout, follow_redirects=True, limits=limits
    ) as client:
        coros = [_download_one_async(client, url, dest, max_bytes, sem) for url, dest in tasks]
        for coro in asyncio.as_completed(coros):
            dest, written, exc = await coro
            on_event("done", dest, written, exc)


def download_all(tasks: list[tuple[str, Path]], backend: str, max_bytes: int, timeout: float, on_event) -> None:
    if backend == "httpx" and tasks:
        asyncio.run(_download_all_async(tasks, max_bytes, timeout, DEFAULT_JOBS, on_event))
        return

    for url, dest in tasks:
        try:
            written = download_file(url, dest, backend, max_bytes, timeout=timeout)
        except BaseException as exc:  # noqa: BLE001
            on_event("done", dest, None, exc)
        else:
            on_event("done", dest, written, None)


def resolve_profile_url(target: str) -> str:
    target = target.strip()
    if "://" in target:
        return target
    return f"{PYPI_BASE}/user/{target.strip('/')}/"


def extract_username(target: str) -> str:
    target = target.strip().rstrip("/")
    if "://" in target:
        target = target.rsplit("/", 1)[-1]

    safe = re.sub(r"[^A-Za-z0-9._-]", "_", target)
    return safe or "pypi_user"


def save_package_list(names: list[str], username: str) -> Path:
    out_path = Path.cwd() / f"{username}.txt"
    out_path.write_text("\n".join(names) + "\n", encoding="utf-8")
    return out_path


def collect_packages(start_url: str, backend: str, timeout: float, quiet: bool = False):
    names: list[str] = []
    seen: set[str] = set()
    visited_pages: set[int] = set()
    page_url: str | None = start_url
    final_url = start_url

    while page_url:
        body, final_url = fetch_bytes(page_url, backend, timeout)
        parser = _ProfileParser()
        parser.feed(body.decode("utf-8", "replace"))

        new = [n for n in parser.project_names() if n not in seen]
        seen.update(new)
        names.extend(new)

        current = _page_of(page_url)
        visited_pages.add(current)
        highest = max(parser.page_numbers) if parser.page_numbers else current

        if new and highest > current and (current + 1) not in visited_pages:
            page_url = _with_page(final_url, current + 1)
            if not quiet:
                print(f"  ... fetching page {current + 1}", file=sys.stderr)
        else:
            page_url = None

    return names, final_url


def fetch_package_files(name: str, backend: str, timeout: float):
    body, _ = fetch_bytes(f"{PYPI_BASE}/pypi/{name}/json", backend, timeout)
    meta = json.loads(body)
    return meta["info"]["version"], meta.get("urls", [])


def _mib(n: int) -> str:
    return f"{n / (1024 * 1024):.2f} MiB"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pypi_user_packages.py",
        description=(
            "List the packages published by a PyPI user/org "
            "and optionally download them. The package list is always "
            "saved to <user>.txt in the current directory."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("user", help="PyPI user/org name (e.g. micropython-lib) or a full profile URL")
    p.add_argument("-d", "--download", action="store_true", help="download the packages (latest release of each)")
    p.add_argument(
        "-b",
        "--backend",
        choices=("httpx", "urllib", "requests", "pycurl", "aria2c"),
        default=DEFAULT_BACKEND,
        help=f"HTTP backend to use (default: {DEFAULT_BACKEND}). 'httpx' runs "
        f"parallel async downloads with {DEFAULT_JOBS} concurrent jobs; "
        "'aria2c' shells out to the aria2c binary.",
    )
    p.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("pypi-packages"),
        help="directory for downloads (default: ./pypi-packages)",
    )
    p.add_argument(
        "-m",
        "--max-size",
        type=float,
        default=DEFAULT_MAX_MIB,
        metavar="MIB",
        help=f"skip files larger than this, in MiB (default: {DEFAULT_MAX_MIB:g})",
    )
    p.add_argument("-t", "--timeout", type=float, default=30.0, help="per-request timeout in seconds (default: 30)")
    p.add_argument("-q", "--quiet", action="store_true", help="suppress progress messages on stderr")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    check_backend(args.backend)

    max_bytes = int(args.max_size * 1024 * 1024)
    profile_url = resolve_profile_url(args.user)
    username = extract_username(args.user)

    if not args.quiet:
        print(f"Fetching {profile_url} ...", file=sys.stderr)

    try:
        names, final_url = collect_packages(profile_url, args.backend, args.timeout, args.quiet)
    except Exception as exc:  # noqa: BLE001
        print(f"error: could not fetch the profile page: {exc}", file=sys.stderr)
        return 1

    if final_url.rstrip("/") != profile_url.rstrip("/") and not args.quiet:
        print(f"  resolved to {final_url}", file=sys.stderr)

    if not names:
        print("No packages found on that profile page.", file=sys.stderr)
        return 1

    list_path = save_package_list(names, username)
    print(f"{len(names)} package(s) -> {list_path}")
    for name in names:
        print(f"  {name}")

    if not args.download:
        return 0

    outdir: Path = args.output
    outdir.mkdir(parents=True, exist_ok=True)
    parallel = args.backend == "httpx"
    print(
        f"\nDownloading into {outdir.resolve()} "
        f"(backend={args.backend}, limit={args.max_size:g} MiB" + (f", jobs={DEFAULT_JOBS}" if parallel else "") + ")"
    )

    tasks: list[tuple[str, Path]] = []
    have_count = 0

    for index, name in enumerate(names, 1):
        prefix = f"[{index}/{len(names)}] {name}"
        try:
            version, files = fetch_package_files(name, args.backend, args.timeout)
        except Exception as exc:  # noqa: BLE001
            print(f"{prefix}: metadata error: {exc}", file=sys.stderr)
            continue

        if not files:
            print(f"{prefix}: no downloadable files for {version}")
            continue

        print(f"{prefix} {version}")
        for entry in files:
            filename = entry["filename"]
            size = int(entry.get("size") or 0)
            url = entry["url"]

            if size and size > max_bytes:
                print(f"    skip {filename} ({_mib(size)} > limit)")
                continue

            dest = outdir / name / filename
            if dest.exists():
                print(f"    have {filename}")
                have_count += 1
                continue

            tasks.append((url, dest))

    total_files = 0
    failures = 0

    def on_event(kind: str, dest: Path, written, exc) -> None:
        nonlocal total_files, failures
        if exc is None:
            total_files += 1
            print(f"    got  {dest.name} ({_mib(written)})")
        elif isinstance(exc, FileTooLarge):
            print(f"    skip {dest.name} ({exc})")
        else:
            failures += 1
            print(f"    fail {dest.name}: {exc}", file=sys.stderr)

    download_all(tasks, args.backend, max_bytes, timeout=max(args.timeout, 60.0), on_event=on_event)

    print(
        f"\nDone. {total_files} file(s) downloaded"
        f"{f', {have_count} already present' if have_count else ''}"
        f"{f', {failures} failed' if failures else ''}"
        f" -> {outdir.resolve()}"
    )
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        sys.exit(130)
