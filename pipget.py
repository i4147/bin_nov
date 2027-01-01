#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an async Termux CLI downloader that fetches Python packages from a PyPI mirror's simple index, preferring source distributions then pure-Python wheels, skipping arch-specific binaries and oversized files, and validating every downloaded archive.

## Goal

pipget.py downloads one or more packages (by name, optionally pinned with ==version) from a selectable PyPI mirror into a directory (default: current directory). For each package it fetches the mirror's package page, picks the best published file, downloads it concurrently with other packages, verifies archive integrity, and prints per-package progress plus a categorized final summary. Designed for Android/Termux where binary wheels are usually unusable, so only portable artifacts (sdists and pure wheels) are accepted; anything else is reported as skipped rather than downloaded.

## Interface

CLI (prog "pipget.py"; description summarizes mirror preference for sdists/pure wheels, skipping of arch-specific and oversized files, and post-download validation; epilog documents spec syntax, mirror selection, and that -p/-c/-m are mutually exclusive):
- positional packages, nargs="*" — package specs, "name" or "name==version".
- -f / --file, dest "file", metavar FILE — read specs from a file (one per line, "#" comments and blank lines ignored).
- -d / --dir, dest "directory", metavar DIR — download directory (default: current directory).
- -j / --jobs, dest "jobs", type=int, default 4, metavar N — concurrent downloads.
- --max-size, dest "max_size", type=float, default None, metavar MiB — per-file size cap in MiB (default 1.0).
- Mutually exclusive mirror group: -p / --pypi (store_true, official PyPI), -c / --china (store_true, Tsinghua), -m / --mirror (choices from MIRRORS keys: runflare, pypi, tsinghua).
Exit codes: 0 success; 1 on failure (no specs given after help, failed downloads, missing directory or spec file); 2 is an internal "nothing to do" signal that main converts to help plus exit 1; 130 on Ctrl-C after printing "Interrupted by user.".

Module-level API:
- MIRRORS = {"runflare": "https://mirror-pypi.runflare.com", "pypi": "https://pypi.org/simple", "tsinghua": "https://pypi.tuna.tsinghua.edu.cn/simple"}; DEFAULT_MIRROR = "pypi".
- PAGE_TIMEOUT = 30.0; DOWNLOAD_TIMEOUT = 120.0; DOWNLOAD_DIR = Path.cwd(); MAX_RETRIES = 2; RETRY_DELAY = 2; DEFAULT_CONCURRENCY = 4; CHUNK_SIZE = 32768; MAX_FILE_SIZE = 1024 * 1024.
- SDIST_EXTENSIONS = (".tar.gz", ".zip", ".tar.bz2", ".tar.xz", ".tgz"); TAR_EXTENSIONS = (".tar.gz", ".tgz", ".tar.bz2", ".tar.xz", ".tbz2", ".tbz"); ZIP_EXTENSIONS = (".zip", ".whl").
- WHEEL_PLATFORM_RE — compiled, case-insensitive regex matching CPython/PyPy/Python interpreter tags followed by a platform tag (manylinux, musllinux, win, macosx, linux, darwin); ARCH_TAGS — list of platform, architecture, interpreter, and bitness substrings (win32, win_amd64, manylinux, linux_aarch64, macosx, darwin, x86_64, cp27 through cp313, pp27 through pp39, pypy, jython, 32, 64, and similar).
- USER_AGENT — a desktop Chrome User-Agent string.
- _PRINT_LOCK = asyncio.Lock().
- class FileTooLarge(Exception): __init__(self, size: int) stores size and message "file is <size> bytes (limit: <MAX_FILE_SIZE>)".
- _norm_sep(s: str) -> str; parse_package_spec(spec: str) -> tuple; is_windows_url(url: str) -> bool; has_arch_tag(url: str) -> bool; is_sdist(url: str) -> bool; is_pure_wheel(url: str) -> bool.
- _validate_tar(path: Path) -> tuple; _validate_zip(path: Path) -> tuple; validate_archive(path: Path, filename: str) -> tuple — (ok: bool, message: str).
- select_best_url(links: list, pkg_name: str, version=None) -> Optional[tuple] — (url, filename, "download" or "skip") or None.
- find_existing_package(pkg_name: str, version=None) -> bool.
- async fetch_package_page(client: httpx.AsyncClient, pkg_name: str, mirror_base: str, is_simple_index: bool) -> str.
- async download_file(client, url, filename, pkg_name="", referer="") -> bool; async download_file_with_retry(client, url, filename, pkg_name="", max_retries=MAX_RETRIES) -> bool.
- async process_package(client, spec, mirror_base, is_simple_index, semaphore: asyncio.Semaphore) -> tuple — (spec, status).
- load_packages_from_file(file_path: str) -> list.
- async run(args) -> int; main().

## Behavior and Invariants

Normalization and classification: _norm_sep applies PEP 503 normalization (runs of dashes, dots, underscores collapse to a single underscore, lowercased). parse_package_spec splits on "==" into (name, version or None), stripping whitespace; an empty version becomes None. is_sdist checks the lowercased URL against SDIST_EXTENSIONS; is_pure_wheel requires a .whl URL containing py3-none-any or py2.py3-none-any; is_windows_url matches win32, win_amd64, win_arm64, or "-win-"; has_arch_tag matches WHEEL_PLATFORM_RE or any ARCH_TAGS substring.

Candidate selection (select_best_url): iterate anchor tags; use the href stripped of any "#" fragment as the URL and the anchor text (fallback: last URL path segment) as the filename. When a version is pinned, only filenames whose normalized form starts with the normalized name and version prefix (joined by underscores, followed by "_" or an exact end) survive. Windows URLs are dropped entirely; arch-tagged URLs are parked in a skipped list; the rest split into sdists and pure wheels. Preference: the LAST sdist candidate, else the LAST pure wheel, both returned with status "download"; if only arch-specific files exist, the LAST one is returned with status "skip"; otherwise None.

Local-detection (find_existing_package): scans DOWNLOAD_DIR for nonempty files whose normalized filename matches a pattern — pinned: name_version followed by "_" or end; unpinned: name followed by "_", optional "v", and a digit.

Page fetch (fetch_package_page): URL is mirror base joined with the package name plus a trailing slash for simple-index mirrors (pypi, tsinghua) and none otherwise. Network errors and non-200 statuses print "[name]  Network error: ..." or "[name]  HTTP <code>" (with friendly text for 402 Payment Required, 403 Forbidden, 404 Package not found, 429 Rate limited) and return an empty string.

Download (download_file): ensure DOWNLOAD_DIR exists; a pre-existing nonempty file short-circuits to success. Stream with GET under the download timeout, sending Accept/Accept-Language headers and an optional Referer. Non-200 prints the status message and fails. A Content-Length over MAX_FILE_SIZE raises FileTooLarge before writing; bytes beyond the cap mid-stream raise FileTooLarge. Progress is printed through dh.cprint under _PRINT_LOCK at 25 percent milestones as "[name]  Progress: N% (x/y bytes)". After writing, validation runs in a thread (asyncio.to_thread): tar-family files are opened with tarfile r:* errorlevel=2 and every regular member's payload is drained (verifies gzip/bz2/xz checksums); zip/whl files go through zipfile testzip (CRC check); other extensions pass unvalidated. A failed validation prints "Integrity check failed: <msg>", deletes the partial file, and fails. FileTooLarge deletes the partial file and re-raises; network and unexpected errors delete the partial file, print, and fail. download_file_with_retry makes up to max_retries attempts (MAX_RETRIES default means two attempts), sleeping RETRY_DELAY multiplied by the attempt number before each retry.

Per-package orchestration (process_package, wrapped in the concurrency semaphore): check find_existing_package first → status "exists" with "[label]  Already exists, skipping"; fetch the page (empty → "failed"); parse anchors with BeautifulSoup html.parser (parse errors → "failed"); no candidate prints "Version not found on mirror" (pinned) or "No suitable file found on mirror" → "failed"; status "skip" prints "[label]  Skipped (arch-specific only): <filename>" → "skipped"; otherwise print "[label]  URL: <url>", download with retry; a FileTooLarge prints "[label]  Skipped (size X.XX MiB > Y.YY MiB limit)" → "too_large"; success → "ok", exhaustion → "failed"; any other exception → "Error: ..." and "failed".

Spec file loading (load_packages_from_file): a missing file exits 1 with a stderr message; lines are stripped of "#" comments; each line's first regex match of a name (letters, digits, underscore, dot, dash) optionally followed by "==" plus version characters is accepted with internal whitespace removed.

run: picks the mirror by precedence -p, then -c, then -m, else the default; a --dir that does not exist returns 1 (it sets the global DOWNLOAD_DIR to the resolved expanded path); --max-size overrides the global MAX_FILE_SIZE. Package list = CLI specs plus file specs, deduplicated case-insensitively in order; an empty list returns 2. Prints a configuration block (Mirror, Download dir, Concurrency, Size limit in MiB, "Integrity: enabled (tar + zip/wheel)", "Processing N package(s)..."). Creates one httpx.AsyncClient with connect/pool timeout PAGE_TIMEOUT and read/write DOWNLOAD_TIMEOUT, redirects followed, the Chrome User-Agent, connection limits max_connections = concurrency + 2 and keepalive = concurrency, and an asyncio.Semaphore of max(1, jobs); gathers all process_package tasks. Results are bucketed into ok, exists, skipped, too_large, failed and reported in sections with check, bullet, warning, and cross markers, followed by "Done in <secs>s — X downloaded, Y already present, Z skipped (arch), W skipped (size), V failed". Return 1 only when failures exist, else 0.

main: with neither packages nor -f, print the help and exit 1. Run the asyncio event loop; convert KeyboardInterrupt to exit 130; convert the "nothing to do" code 2 to help plus exit 1; otherwise exit with run's code.

## Constraints

- First line exactly: #!/data/data/com.termux/files/usr/bin/env python
- No __future__ import. Stdlib: argparse, asyncio, pathlib, re, sys, time (tarfile and zipfile imported locally inside the validators).
- Third parties as used: httpx (AsyncClient with Timeout, Limits, follow_redirects, streaming GET via client.stream and aiter_bytes); bs4 (BeautifulSoup with html.parser, find_all of href-bearing anchors); dh (cprint for colored progress lines).
- Keep these design decisions: module constants for mirrors, timeouts, retries, chunk size, and size cap; globals DOWNLOAD_DIR and MAX_FILE_SIZE mutated by run; async concurrency bounded by a semaphore with one shared pooled client; file selection via simple substring/regex classification instead of full PEP 427 tag parsing; post-download validation on a worker thread; a module-level asyncio.Lock guarding interleaved progress output. Guard the entry point with if __name__ == "__main__" and raise SystemExit(main()).

## Spec Gaps

- Exact wording of minor log lines beyond those quoted above may vary; keep the "[label]  ..." prefix convention (label, two spaces, message) for every per-package message.
"""

import argparse
import asyncio
from pathlib import Path
import re
import sys
import time

from dh import cprint
import httpx


MIRRORS = {
    "runflare": "https://mirror-pypi.runflare.com",
    "pypi": "https://pypi.org/simple",
    "tsinghua": "https://pypi.tuna.tsinghua.edu.cn/simple",
}

DEFAULT_MIRROR = "pypi"

PAGE_TIMEOUT = 30.0
DOWNLOAD_TIMEOUT = 120.0

DOWNLOAD_DIR = Path.cwd()
MAX_RETRIES = 2
RETRY_DELAY = 2
DEFAULT_CONCURRENCY = 4
CHUNK_SIZE = 32768

MAX_FILE_SIZE = 1024 * 1024

SDIST_EXTENSIONS = (".tar.gz", ".zip", ".tar.bz2", ".tar.xz", ".tgz")

TAR_EXTENSIONS = (".tar.gz", ".tgz", ".tar.bz2", ".tar.xz", ".tbz2", ".tbz")
ZIP_EXTENSIONS = (".zip", ".whl")

WHEEL_PLATFORM_RE = re.compile(
    r"-(cp\d+|pp\d+|py\d+)" r"(-(cp\d+|pp\d+|py\d+))?" r"-(manylinux|musllinux|win|macosx|linux|darwin)", re.IGNORECASE
)

ARCH_TAGS = [
    "win32",
    "win_amd64",
    "win_arm64",
    "windows",
    "manylinux",
    "musllinux",
    "linux_i686",
    "linux_x86_64",
    "linux_armv7l",
    "linux_aarch64",
    "linux_armv6l",
    "linux_armv8l",
    "macosx",
    "darwin",
    "x86_64",
    "amd64",
    "i686",
    "i386",
    "aarch64",
    "armv7l",
    "armv6l",
    "armv8l",
    "ppc64",
    "ppc64le",
    "s390x",
    "riscv64",
    "cp27",
    "cp35",
    "cp36",
    "cp37",
    "cp38",
    "cp39",
    "cp310",
    "cp311",
    "cp312",
    "cp313",
    "pp27",
    "pp36",
    "pp37",
    "pp38",
    "pp39",
    "pypy",
    "jython",
    "32",
    "64",
]

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

_PRINT_LOCK = asyncio.Lock()


class FileTooLarge(Exception):
    def __init__(self, size: int):
        super().__init__(f"file is {size} bytes (limit: {MAX_FILE_SIZE})")
        self.size = size


def _norm_sep(s: str) -> str:
    return re.sub(r"[-_.]+", "_", s).lower()


def parse_package_spec(spec: str) -> tuple:
    spec = spec.strip()
    if "==" in spec:
        name, _, version = spec.partition("==")
        name, version = name.strip(), version.strip()
        return name, (version or None)
    return spec, None


def is_windows_url(url: str) -> bool:
    lower = url.lower()
    return "win32" in lower or "win_amd64" in lower or "win_arm64" in lower or "-win-" in lower


def has_arch_tag(url: str) -> bool:
    lower = url.lower()
    if WHEEL_PLATFORM_RE.search(lower):
        return True
    for tag in ARCH_TAGS:
        if tag in lower:
            return True
    return False


def is_sdist(url: str) -> bool:
    return url.lower().endswith(SDIST_EXTENSIONS)


def is_pure_wheel(url: str) -> bool:
    lower = url.lower()
    if not lower.endswith(".whl"):
        return False
    return "py3-none-any" in lower or "py2.py3-none-any" in lower


def _validate_tar(path: Path) -> tuple:
    import tarfile

    try:
        with tarfile.open(path, "r:*", errorlevel=2) as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                f = tf.extractfile(member)
                if f is None:
                    continue

                while True:
                    chunk = f.read(CHUNK_SIZE)
                    if not chunk:
                        break
        return True, ""
    except (tarfile.TarError, EOFError, OSError) as e:
        return False, f"{type(e).__name__}: {e}"


def _validate_zip(path: Path) -> tuple:
    import zipfile

    try:
        with zipfile.ZipFile(path, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                return False, f"corrupt member: {bad}"
        return True, ""
    except (zipfile.BadZipFile, EOFError, OSError) as e:
        return False, f"{type(e).__name__}: {e}"


def validate_archive(path: Path, filename: str) -> tuple:
    lower = filename.lower()
    if lower.endswith(TAR_EXTENSIONS):
        return _validate_tar(path)
    if lower.endswith(ZIP_EXTENSIONS):
        return _validate_zip(path)
    return True, ""


def select_best_url(links: list, pkg_name: str, version=None):
    sdist_candidates: list = []
    pure_wheel_candidates: list = []
    arch_skipped: list = []

    if version:
        prefix = f"{_norm_sep(pkg_name)}_{_norm_sep(version)}"

        def version_match(filename: str) -> bool:
            fn = _norm_sep(filename)

            return fn.startswith(prefix + "_") or fn == prefix

    else:

        def version_match(filename: str) -> bool:
            return True

    for link in links:
        href = link.get("href", "").strip()
        if not href:
            continue

        url = href.split("#")[0]
        filename = link.get_text().strip() or url.split("/")[-1]

        if not version_match(filename):
            continue

        if is_windows_url(url):
            continue
        if has_arch_tag(url):
            arch_skipped.append((url, filename))
            continue
        if is_sdist(url):
            sdist_candidates.append((url, filename))
            continue
        if is_pure_wheel(url):
            pure_wheel_candidates.append((url, filename))

    if sdist_candidates:
        url, filename = sdist_candidates[-1]
        return (url, filename, "download")
    if pure_wheel_candidates:
        url, filename = pure_wheel_candidates[-1]
        return (url, filename, "download")
    if arch_skipped:
        url, filename = arch_skipped[-1]
        return (url, filename, "skip")
    return None


def find_existing_package(pkg_name: str, version=None) -> bool:
    normalized = _norm_sep(pkg_name)

    if version:
        prefix = f"{normalized}_{_norm_sep(version)}"
        pattern = re.compile(r"^" + re.escape(prefix) + r"(?:_|$)", re.IGNORECASE)
    else:
        pattern = re.compile(r"^" + re.escape(normalized) + r"_v?\d", re.IGNORECASE)

    for f in DOWNLOAD_DIR.iterdir():
        if not f.is_file() or f.stat().st_size == 0:
            continue
        fname = _norm_sep(f.name)
        if pattern.match(fname):
            return True
    return False


async def fetch_package_page(client: httpx.AsyncClient, pkg_name: str, mirror_base: str, is_simple_index: bool) -> str:
    if is_simple_index:
        url = f"{mirror_base.rstrip('/')}/{pkg_name}/"
    else:
        url = f"{mirror_base.rstrip('/')}/{pkg_name}"

    try:
        r = await client.get(url, timeout=PAGE_TIMEOUT)
    except httpx.HTTPError as e:
        print(f"[{pkg_name}]  Network error: {e}")
        return ""

    if r.status_code != 200:
        if r.status_code == 402:
            print(f"[{pkg_name}]  HTTP 402: Payment Required")
        elif r.status_code == 403:
            print(f"[{pkg_name}]  HTTP 403: Forbidden")
        elif r.status_code == 404:
            print(f"[{pkg_name}]  Package not found on mirror")
        elif r.status_code == 429:
            print(f"[{pkg_name}]  HTTP 429: Rate limited")
        else:
            print(f"[{pkg_name}]  HTTP {r.status_code}")
        return ""

    return r.text


async def download_file(
    client: httpx.AsyncClient, url: str, filename: str, pkg_name: str = "", referer: str = ""
) -> bool:
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    output_path = DOWNLOAD_DIR / filename

    if output_path.exists() and output_path.stat().st_size > 0:
        return True

    print(f"[{pkg_name}]  Downloading: {filename}")

    headers = {"Accept": "*/*", "Accept-Language": "en-US,en;q=0.5"}
    if referer:
        headers["Referer"] = referer

    try:
        async with client.stream("GET", url, headers=headers, timeout=DOWNLOAD_TIMEOUT) as r:
            if r.status_code != 200:
                if r.status_code == 402:
                    print(f"[{pkg_name}]  HTTP 402: Payment Required")
                elif r.status_code == 403:
                    print(f"[{pkg_name}]  HTTP 403: Forbidden")
                elif r.status_code == 404:
                    print(f"[{pkg_name}]  HTTP 404: File not found")
                elif r.status_code == 429:
                    print(f"[{pkg_name}]  HTTP 429: Rate limited")
                else:
                    print(f"[{pkg_name}]  HTTP {r.status_code}")
                return False

            try:
                total = int(r.headers.get("content-length", "0") or 0)
            except ValueError:
                total = 0

            if total > MAX_FILE_SIZE:
                raise FileTooLarge(total)

            downloaded = 0
            next_milestone = 25

            with open(output_path, "wb") as f:
                async for chunk in r.aiter_bytes(chunk_size=CHUNK_SIZE):
                    downloaded += len(chunk)

                    if downloaded > MAX_FILE_SIZE:
                        raise FileTooLarge(downloaded)

                    f.write(chunk)

                    if total > 0:
                        pct = downloaded * 100 // total
                        if pct >= next_milestone:
                            async with _PRINT_LOCK:
                                cprint(f"[{pkg_name}]  Progress: {pct}% ({downloaded:,}/{total:,} bytes)")
                            next_milestone = (pct // 25 + 1) * 25

        ok, msg = await asyncio.to_thread(validate_archive, output_path, filename)
        if not ok:
            print(f"[{pkg_name}]  Integrity check failed: {msg}")
            try:
                output_path.unlink()
            except OSError:
                pass
            return False

        return True

    except FileTooLarge:
        if output_path.exists():
            try:
                output_path.unlink()
            except OSError:
                pass
        raise

    except httpx.HTTPError as e:
        print(f"[{pkg_name}]  Network error: {e}")
        if output_path.exists():
            output_path.unlink()
        return False
    except Exception as e:
        print(f"[{pkg_name}]  Unexpected error: {e}")
        if output_path.exists():
            output_path.unlink()
        return False


async def download_file_with_retry(
    client: httpx.AsyncClient, url: str, filename: str, pkg_name: str = "", max_retries: int = MAX_RETRIES
) -> bool:
    for attempt in range(max_retries):
        if attempt > 0:
            await asyncio.sleep(RETRY_DELAY * attempt)
        if await download_file(client, url, filename, pkg_name=pkg_name):
            return True
    return False


async def process_package(
    client: httpx.AsyncClient, spec: str, mirror_base: str, is_simple_index: bool, semaphore: asyncio.Semaphore
) -> tuple:
    from bs4 import BeautifulSoup

    pkg_name, version = parse_package_spec(spec)
    label = f"{pkg_name}=={version}" if version else pkg_name

    async with semaphore:
        try:
            if find_existing_package(pkg_name, version):
                print(f"[{label}]  Already exists, skipping")
                return (spec, "exists")

            html = await fetch_package_page(client, pkg_name, mirror_base, is_simple_index)
            if not html:
                return (spec, "failed")

            info = None
            try:
                soup = BeautifulSoup(html, "html.parser")
                links = soup.find_all("a", href=True)
                if links:
                    info = select_best_url(links, pkg_name, version)
            except Exception as e:
                print(f"[{label}]  Parse error: {e}")
                return (spec, "failed")

            if not info:
                if version:
                    print(f"[{label}]  Version not found on mirror")
                else:
                    print(f"[{label}]  No suitable file found on mirror")
                return (spec, "failed")

            url, filename, status = info

            if status == "skip":
                print(f"[{label}]  Skipped (arch-specific only): {filename}")
                return (spec, "skipped")

            print(f"[{label}]  URL: {url}")

            try:
                ok = await download_file_with_retry(client, url, filename, pkg_name=label)
                return (spec, "ok" if ok else "failed")

            except FileTooLarge as e:
                size_mib = e.size / (1024 * 1024)
                cap_mib = MAX_FILE_SIZE / (1024 * 1024)
                print(f"[{label}]  Skipped (size {size_mib:.2f} MiB > {cap_mib:.2f} MiB limit)")
                return (spec, "too_large")

        except Exception as e:
            print(f"[{label}]  Error: {e}")
            return (spec, "failed")


def load_packages_from_file(file_path: str) -> list:
    path = Path(file_path)
    if not path.is_file():
        print(f"Error: file not found: {file_path}", file=sys.stderr)
        sys.exit(1)

    packages = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.split("#", 1)[0].strip()
                if not line:
                    continue

                m = re.match(r"^([A-Za-z0-9_.\-]+(?:\s*==\s*[A-Za-z0-9_.\-+!]+)?)", line)
                if m:
                    packages.append(re.sub(r"\s+", "", m.group(1)))
    except OSError as e:
        print(f"Error reading file {file_path}: {e}", file=sys.stderr)
        sys.exit(1)

    return packages


async def run(args) -> int:
    global DOWNLOAD_DIR, MAX_FILE_SIZE

    if args.pypi:
        mirror_key = "pypi"
    elif args.china:
        mirror_key = "tsinghua"
    elif args.mirror:
        mirror_key = args.mirror
    else:
        mirror_key = DEFAULT_MIRROR

    mirror_base = MIRRORS[mirror_key]

    is_simple_index = mirror_key in ("pypi", "tsinghua")

    if args.directory:
        DOWNLOAD_DIR = Path(args.directory).expanduser().resolve()
        if not DOWNLOAD_DIR.is_dir():
            print(f"Error: download directory does not exist: {DOWNLOAD_DIR}", file=sys.stderr)
            return 1

    if args.max_size is not None:
        MAX_FILE_SIZE = int(args.max_size * 1024 * 1024)

    packages = list(args.packages)
    if args.file:
        file_pkgs = load_packages_from_file(args.file)
        print(f"Loaded {len(file_pkgs)} package(s) from {args.file}")
        packages.extend(file_pkgs)

    if not packages:
        return 2

    seen, unique = set(), []
    for p in packages:
        key = p.lower()
        if key not in seen:
            seen.add(key)
            unique.append(p)
    packages = unique

    concurrency = max(1, args.jobs)
    print(f"Mirror:        {mirror_key} ({mirror_base})")
    print(f"Download dir:  {DOWNLOAD_DIR}")
    print(f"Concurrency:   {concurrency}")
    print(f"Size limit:    {MAX_FILE_SIZE / (1024 * 1024):.2f} MiB")
    print(f"Integrity:     enabled (tar + zip/wheel)")
    print(f"Processing {len(packages)} package(s)...\n")

    start_time = time.time()

    timeout = httpx.Timeout(connect=PAGE_TIMEOUT, read=DOWNLOAD_TIMEOUT, write=DOWNLOAD_TIMEOUT, pool=PAGE_TIMEOUT)
    limits = httpx.Limits(max_connections=concurrency + 2, max_keepalive_connections=concurrency)
    semaphore = asyncio.Semaphore(concurrency)

    async with httpx.AsyncClient(
        timeout=timeout,
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate"},
        limits=limits,
    ) as client:
        tasks = [process_package(client, pkg, mirror_base, is_simple_index, semaphore) for pkg in packages]
        results = await asyncio.gather(*tasks, return_exceptions=False)

    elapsed = time.time() - start_time

    buckets = {"ok": [], "exists": [], "skipped": [], "too_large": [], "failed": []}
    for pkg, status in results:
        buckets.setdefault(status, []).append(pkg)

    if buckets["ok"]:
        print("\nSuccessfully downloaded:")
        for pkg in buckets["ok"]:
            print(f"  ✓ {pkg}")
    if buckets["exists"]:
        print("\nAlready present:")
        for pkg in buckets["exists"]:
            print(f"  • {pkg}")
    if buckets["skipped"]:
        print("\nSkipped (arch-specific, no pure source/wheel available):")
        for pkg in buckets["skipped"]:
            print(f"  ⚠ {pkg}")
    if buckets["too_large"]:
        print(f"\nSkipped (over {MAX_FILE_SIZE / (1024 * 1024):.2f} MiB):")
        for pkg in buckets["too_large"]:
            print(f"  ⚠ {pkg}")
    if buckets["failed"]:
        print("\nFailed to download:")
        for pkg in buckets["failed"]:
            print(f"  ✗ {pkg}")

    print(
        f"\nDone in {elapsed:.1f}s — "
        f"{len(buckets['ok'])} downloaded, "
        f"{len(buckets['exists'])} already present, "
        f"{len(buckets['skipped'])} skipped (arch), "
        f"{len(buckets['too_large'])} skipped (size), "
        f"{len(buckets['failed'])} failed"
    )

    return 1 if buckets["failed"] else 0


def main():
    parser = argparse.ArgumentParser(
        prog="pipget.py",
        description=(
            "Download packages from a PyPI mirror.  Source distributions "
            "and pure-Python wheels are preferred; arch-specific wheels "
            "and files larger than the size cap are skipped.  Archives "
            "are validated (tar / zip / wheel) after download."
        ),
        epilog=(
            "Package specs: 'name' or 'name==version' "
            "(e.g. 'aiohttp==3.5.16').  "
            "Mirror selection: default is official PyPI. Use -c for "
            "Tsinghua (China), -m for another mirror by name. "
            "-p / -c / -m are mutually exclusive."
        ),
    )
    parser.add_argument("packages", nargs="*", help="Package name(s) to download.")
    parser.add_argument(
        "-f",
        "--file",
        dest="file",
        metavar="FILE",
        help=(
            "Read package specs from FILE (one per line; blank lines and "
            "'#' comments are ignored).  Each line may be 'name' or "
            "'name==version'."
        ),
    )
    parser.add_argument(
        "-d", "--dir", dest="directory", metavar="DIR", help="Download directory (default: current directory)."
    )
    parser.add_argument(
        "-j",
        "--jobs",
        dest="jobs",
        type=int,
        default=DEFAULT_CONCURRENCY,
        metavar="N",
        help=f"Concurrent downloads (default: {DEFAULT_CONCURRENCY}).",
    )
    parser.add_argument(
        "--max-size",
        dest="max_size",
        type=float,
        default=None,
        metavar="MiB",
        help=(f"Skip files larger than this (in MiB). Default: {MAX_FILE_SIZE // (1024 * 1024)}."),
    )

    mirror_group = parser.add_mutually_exclusive_group()
    mirror_group.add_argument(
        "-p", "--pypi", action="store_true", help="Download from official PyPI (this is the default)."
    )
    mirror_group.add_argument("-c", "--china", action="store_true", help="Download from Tsinghua PyPI mirror.")
    mirror_group.add_argument(
        "-m", "--mirror", choices=list(MIRRORS.keys()), help="Explicitly choose a mirror by name."
    )

    args = parser.parse_args()

    if not args.packages and not args.file:
        parser.print_help()
        sys.exit(1)

    try:
        exit_code = asyncio.run(run(args))
    except KeyboardInterrupt:
        print("\nInterrupted by user.")
        sys.exit(130)

    if exit_code == 2:
        parser.print_help()
        sys.exit(1)
    sys.exit(exit_code)


if __name__ == "__main__":
    raise SystemExit(main())
