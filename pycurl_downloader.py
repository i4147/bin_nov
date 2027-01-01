#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a parallel URL downloader that removes succeeded URLs from the input file and keeps failures.

## Goal
Read a URL list (one per line, blank lines and #-comments ignored), download each with pycurl into ./downloads using 8 worker processes, print per-URL results, then rewrite the input file to contain only the URLs that failed (empty when all succeeded).

## Interface
Constants: WORKERS = 8; OUTPUT_DIR = Path("downloads"); TIMEOUT = 30; CONNECT_TIMEOUT = 5; USER_AGENT = "Mozilla/5.0 (compatible; PyCurlDownloader/1.0)".

- filename_from_url(url: str) -> str: urlparse; percent-decode the path; take the basename or "index"; when a query string exists append an underscore plus the query with every character outside alphanumerics, dash, underscore and dot replaced by an underscore; sanitize the whole name the same way; fall back to "index" when empty.
- unique_path(directory: Path, name: str) -> Path: directory/name when free, otherwise {stem}_{i}{suffix} with i increasing from 1.
- download_one(url: str) -> tuple[str, bool, str]: strip the URL; an empty one gives (url, False, "empty url"). Ensure OUTPUT_DIR exists. The temp file is the target name with ".part" appended after its suffix. pycurl options: URL, WRITEDATA bound to the temp file handle, FOLLOWLOCATION True, MAXREDIRS 10, TIMEOUT, CONNECTTIMEOUT, USERAGENT, NOSIGNAL 1, FAILONERROR False, SSL_VERIFYPEER and SSL_VERIFYHOST False. On pycurl.error: close the handle, delete the temp file, return (url, False, "curl error: {e}"). An HTTP status of 400 or more: delete the temp file, (url, False, "HTTP {status}"). Success: replace the temp file with the final path and return (url, True, "{name} ({size} bytes)"). Any other exception: delete the temp file, (url, False, "exception: {e}").
- worker_init(): ignore SIGINT in workers so only the parent handles Ctrl-C.
- load_urls(path: Path) -> list[str]: read as utf-8 with errors="ignore"; return stripped, non-empty lines not starting with #.
- save_failed(path: Path, failed_urls: list[str]) -> None: overwrite the file with the URLs joined by newlines plus one trailing newline, or an empty file when the list is empty.
- main(): manual sys.argv handling, no argparse.

## Behavior & Invariants
- No argument: "Usage: {argv0} <urls_file>" and exit 1. Missing input: "Input file not found: {path}" and exit 1. No URLs: "No URLs found in input file." and exit 0.
- Announce "Downloading {n} URLs with 8 workers (timeout 30s each)..."; Pool(WORKERS, initializer=worker_init) with apply_async per URL; each result is fetched with get(timeout=TIMEOUT + 5); mp.TimeoutError gives (url, False, "timeout waiting for worker"), other fetch errors give "pool error: {e}". Results print in submission order as "[{done}/{total}] OK or ERR {url} -> {message}".
- Ctrl-C in the parent prints an interruption note and marks every URL that did not succeed as failed.
- Final: failed URLs are written back to the input file in first-appearance order (duplicates collapse to one entry); then "Done. Success: {x}, Failed: {y}", "Remaining URLs saved back to: {input}", "Files saved in: {downloads resolved}". Exit 0 except the explicit sys.exit paths above.

## Known Issues
The module docstring claims a 50 second per-URL timeout while the code uses 30; the constant TIMEOUT = 30 is authoritative.

## Constraints
 (no future import). Stdlib: pathlib, signal, sys, urllib.parse, multiprocessing (imported lazily in main). Third-party: pycurl, imported lazily inside download_one (Curl handle, the setopt constants as named above, getinfo(pycurl.RESPONSE_CODE), the pycurl.error exception).
"""

from pathlib import Path
import signal
import sys
from urllib.parse import unquote, urlparse


WORKERS = 8
OUTPUT_DIR = Path("downloads")
TIMEOUT = 30
CONNECT_TIMEOUT = 5
USER_AGENT = "Mozilla/5.0 (compatible; PyCurlDownloader/1.0)"


def filename_from_url(url: str) -> str:
    parsed = urlparse(url)
    path = unquote(parsed.path)
    name = Path(path).name or "index"

    if parsed.query:
        safe_query = "".join(c if c.isalnum() or c in "-_." else "_" for c in parsed.query)
        name = f"{name}_{safe_query}"

    name = "".join(c if c.isalnum() or c in "-_." else "_" for c in name)
    return name or "index"


def unique_path(directory: Path, name: str) -> Path:
    candidate = directory / name
    if not candidate.exists():
        return candidate
    stem, suffix = candidate.stem, candidate.suffix
    i = 1
    while True:
        candidate = directory / f"{stem}_{i}{suffix}"
        if not candidate.exists():
            return candidate
        i += 1


def download_one(url: str) -> tuple[str, bool, str]:
    import pycurl

    url = url.strip()
    if not url:
        return (url, False, "empty url")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    name = filename_from_url(url)
    out_path = unique_path(OUTPUT_DIR, name)
    tmp_path = out_path.with_suffix(out_path.suffix + ".part")

    try:
        with tmp_path.open("wb") as fp:
            c = pycurl.Curl()
            c.setopt(pycurl.URL, url)
            c.setopt(pycurl.WRITEDATA, fp)
            c.setopt(pycurl.FOLLOWLOCATION, True)
            c.setopt(pycurl.MAXREDIRS, 10)
            c.setopt(pycurl.TIMEOUT, TIMEOUT)
            c.setopt(pycurl.CONNECTTIMEOUT, CONNECT_TIMEOUT)
            c.setopt(pycurl.USERAGENT, USER_AGENT)
            c.setopt(pycurl.NOSIGNAL, 1)
            c.setopt(pycurl.FAILONERROR, False)
            c.setopt(pycurl.SSL_VERIFYPEER, False)
            c.setopt(pycurl.SSL_VERIFYHOST, False)

            try:
                c.perform()
                status = c.getinfo(pycurl.RESPONSE_CODE)
                c.close()
            except pycurl.error as e:
                c.close()
                tmp_path.unlink(missing_ok=True)
                return (url, False, f"curl error: {e}")

        if status >= 400:
            tmp_path.unlink(missing_ok=True)
            return (url, False, f"HTTP {status}")

        tmp_path.replace(out_path)
        size = out_path.stat().st_size
        return (url, True, f"{out_path.name} ({size} bytes)")

    except Exception as e:
        tmp_path.unlink(missing_ok=True)
        return (url, False, f"exception: {e}")


def worker_init():

    signal.signal(signal.SIGINT, signal.SIG_IGN)


def load_urls(path: Path) -> list[str]:
    return [
        line.strip()
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def save_failed(path: Path, failed_urls: list[str]) -> None:
    if failed_urls:
        path.write_text("\n".join(failed_urls) + "\n", encoding="utf-8")
    else:
        path.write_text("", encoding="utf-8")


def main():
    import multiprocessing as mp

    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <urls_file>")
        sys.exit(1)

    input_path = Path(sys.argv[1])
    if not input_path.exists():
        print(f"Input file not found: {input_path}")
        sys.exit(1)

    urls = load_urls(input_path)
    if not urls:
        print("No URLs found in input file.")
        sys.exit(0)

    print(f"Downloading {len(urls)} URLs with {WORKERS} workers (timeout {TIMEOUT}s each)...")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    original_order = {}
    for i, u in enumerate(urls):
        original_order.setdefault(u, i)

    failed_urls: set[str] = set()

    processed_ok: set[str] = set()

    try:
        with mp.Pool(processes=WORKERS, initializer=worker_init) as pool:
            async_results = [(url, pool.apply_async(download_one, (url,))) for url in urls]

            total = len(async_results)
            done = 0
            for url, ar in async_results:
                try:
                    result = ar.get(timeout=TIMEOUT + 5)
                except mp.TimeoutError:
                    result = (url, False, "timeout waiting for worker")
                except Exception as e:
                    result = (url, False, f"pool error: {e}")

                done += 1
                u, ok, msg = result
                if ok:
                    processed_ok.add(u)
                else:
                    failed_urls.add(u)

                status = "OK " if ok else "ERR"
                print(f"[{done}/{total}] {status} {u} -> {msg}")

    except KeyboardInterrupt:
        print("\nInterrupted by user. Any unprocessed URLs remain in the file.")

        for u in urls:
            if u not in processed_ok:
                failed_urls.add(u)

    kept_in_order = sorted(failed_urls, key=lambda u: original_order.get(u, 1 << 30))
    save_failed(input_path, kept_in_order)

    ok_count = len(processed_ok)
    fail_count = len(kept_in_order)
    print(f"\nDone. Success: {ok_count}, Failed: {fail_count}")
    print(f"Remaining URLs saved back to: {input_path}")
    print(f"Files saved in: {OUTPUT_DIR.resolve()}")


if __name__ == "__main__":
    raise SystemExit(main())
