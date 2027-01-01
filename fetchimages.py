#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a breadth-first website image crawler that fetches pages with pycurl, parses links and image URLs, and saves images under a sanitized, URL-hash-deduplicated directory layout.

## Goal
Starting from a URL, crawl HTML pages of the same host (all hosts with -a) up to page and depth limits, downloading every image into an output tree laid out as output dir / sanitized host / sanitized intermediate segments / sanitized filename. Per page print "[{depth}] page  {url}"; saved images print "  -> saved {path}"; skipped fetches print "  ! skipped ({status})" to stderr; the run ends with "Done. Pages crawled: {n}  Images downloaded: {m}". main always returns 0.

## Interface
- IMAGE_EXTS: .jpg .jpeg .png .gif .webp .bmp .svg .tif .tiff .ico .avif. USER_AGENT "Mozilla/5.0 (compatible; ImageCrawler/1.0)". sanitize(segment: str) -> str: runs of characters outside A-Za-z0-9._- become "_", and an empty result becomes "_".
- class LinkParser(HTMLParser) with convert_charrefs on: collects a[href] into links; img src, data-src, data-original, and data-lazy values plus the first URL of each comma-separated srcset entry into images; source srcset likewise; records base[href].
- fetch(url: str, timeout: int = 30) -> tuple: pycurl GET with follow-location (max 10 redirects), timeout and connect timeout, custom user agent, and empty accept-encoding; returns (status code, lowercased content type, body bytes) or (None, None, None) after printing "  ! pycurl error on {url}: {exc}" to stderr; the handle is always closed.
- save_image(url: str, data: bytes, out_dir: Path) -> Path: split the percent-decoded URL path into segments (empty becomes ["index"]); a final segment without a dot gains ".bin"; when the target exists, insert an 8-hex-digit MD5 of the URL before the suffix; write bytes via dh.atomic_write and return the path.
- crawl(start_url: str, out_dir: Path, max_pages: int = 200, max_depth: int = 3, same_host: bool = True, timeout: int = 30) -> None.
- main() -> int.

CLI: positional url; -o/--output default "downloads"; -m/--max-pages int 200; -M/--max-depth int 3; -a/--all-hosts store_true (same_host is its negation); -t/--timeout int 30.

## Behavior & Invariants
- Breadth-first deque of (url, depth); fragments are stripped before visiting; visited pages dedupe; hitting max_pages prints "Reached max_pages limit." and stops.
- Non-200 or failed page fetches are skipped; responses with an image content type are saved directly; non-HTML responses are ignored.
- Image candidates are joined against the page base (honoring the base tag), fragment-stripped, must start with http(s), and dedupe by URL; each is fetched and saved only when the content type starts with image/ or the URL suffix is in IMAGE_EXTS, otherwise "  - not an image ({ctype}) {url}" is printed.
- Links are enqueued only when depth is below max_depth, the scheme is http(s), and same_host restricts the netloc to the start host's.
- HTML decodes as UTF-8 with replacement; parser errors print "  ! parse error: {exc}" to stderr without aborting.

## Constraints
Stdlib argparse, collections (deque), hashlib, html.parser, io, pathlib, re, sys, typing, urllib.parse. External dh.atomic_write; third-party pycurl imported lazily.  and from __future__ import annotations required. Entrypoint raises SystemExit(main()).
"""

from __future__ import annotations
import argparse
from collections import deque
import hashlib
from html.parser import HTMLParser
import io
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote, urljoin, urlparse

from dh import atomic_write


IMAGE_EXTS: set[str] = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".tif", ".tiff", ".ico", ".avif"}
USER_AGENT: str = "Mozilla/5.0 (compatible; ImageCrawler/1.0)"
SAFE_RE = re.compile(r"[^A-Za-z0-9._-]+")


class LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []
        self.images: list[str] = []
        self.base: str | None = None

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        a = dict(attrs)
        if tag == "base" and a.get("href"):
            self.base = a["href"]
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"])
        elif tag == "img":
            for key in ("src", "data-src", "data-original", "data-lazy"):
                if a.get(key):
                    self.images.append(a[key])
            if a.get("srcset"):
                for part in a["srcset"].split(","):
                    url = part.strip().split(" ")[0]
                    if url:
                        self.images.append(url)
        elif tag == "source" and a.get("srcset"):
            for part in a["srcset"].split(","):
                url = part.strip().split(" ")[0]
                if url:
                    self.images.append(url)


def fetch(url: str, timeout: int = 30):

    import pycurl

    body = io.BytesIO()
    headers = io.BytesIO()
    c = pycurl.Curl()
    c.setopt(c.URL, url)
    c.setopt(c.WRITEDATA, body)
    c.setopt(c.HEADERFUNCTION, headers.write)
    c.setopt(c.FOLLOWLOCATION, True)
    c.setopt(c.MAXREDIRS, 10)
    c.setopt(c.TIMEOUT, timeout)
    c.setopt(c.CONNECTTIMEOUT, timeout)
    c.setopt(c.USERAGENT, USER_AGENT)
    c.setopt(c.ACCEPT_ENCODING, "")
    try:
        c.perform()
        status = c.getinfo(c.RESPONSE_CODE)
        ctype = c.getinfo(c.CONTENT_TYPE) or ""
    except pycurl.error as exc:
        print(f"  ! pycurl error on {url}: {exc}", file=sys.stderr)
        return None, None, None
    finally:
        c.close()
    return status, ctype.lower(), body.getvalue()


def sanitize(segment: str) -> str:
    return SAFE_RE.sub("_", segment) or "_"


def save_image(url: str, data: bytes, out_dir: Path) -> Path:

    p = urlparse(url)
    segments = [s for s in unquote(p.path).split("/") if s]
    if not segments:
        segments = ["index"]
    sub = out_dir / sanitize(p.netloc)
    for seg in segments[:-1]:
        sub = sub / sanitize(seg)
    sub.mkdir(parents=True, exist_ok=True)
    fname = sanitize(segments[-1])
    if "." not in fname:
        fname += ".bin"
    target = sub / fname
    if target.exists():
        digest = hashlib.md5(url.encode("utf-8")).hexdigest()[:8]
        target = target.with_name(f"{target.stem}_{digest}{target.suffix}")
    atomic_write(target, data)
    return target


def crawl(
    start_url: str, out_dir: Path, max_pages: int = 200, max_depth: int = 3, same_host: bool = True, timeout: int = 30
) -> None:

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    start_host = urlparse(start_url).netloc
    visited_pages: set[str] = set()
    seen_images: set[str] = set()
    queue: deque[tuple[str, int]] = deque([(start_url, 0)])
    while queue:
        url, depth = queue.popleft()
        url = url.split("#", 1)[0]
        if url in visited_pages:
            continue
        if len(visited_pages) >= max_pages:
            print("Reached max_pages limit.")
            break
        visited_pages.add(url)
        print(f"[{depth}] page  {url}")
        status, ctype, body = fetch(url, timeout=timeout)
        if status != 200 or body is None:
            print(f"  ! skipped ({status})", file=sys.stderr)
            continue
        if ctype.startswith("image/"):
            if url not in seen_images:
                seen_images.add(url)
                path = save_image(url, body, out_dir)
                print(f"  -> saved {path}")
            continue
        if "html" not in ctype:
            continue
        html = body.decode("utf-8", errors="replace")
        parser = LinkParser()
        try:
            parser.feed(html)
        except Exception as exc:
            print(f"  ! parse error: {exc}", file=sys.stderr)
        base = urljoin(url, parser.base) if parser.base else url
        for raw in parser.images:
            img_url = urljoin(base, raw).split("#", 1)[0]
            if not img_url.lower().startswith(("http://", "https://")):
                continue
            if img_url in seen_images:
                continue
            seen_images.add(img_url)
            st, ct, data = fetch(img_url, timeout=timeout)
            if st == 200 and data:
                is_img = ct.startswith("image/") or Path(urlparse(img_url).path).suffix.lower() in IMAGE_EXTS
                if is_img:
                    path = save_image(img_url, data, out_dir)
                    print(f"  -> saved {path}")
                else:
                    print(f"  - not an image ({ct}) {img_url}")
        if depth >= max_depth:
            continue
        for raw in parser.links:
            nxt = urljoin(base, raw).split("#", 1)[0]
            nxt_p = urlparse(nxt)
            if nxt_p.scheme not in ("http", "https"):
                continue
            if same_host and nxt_p.netloc != start_host:
                continue
            if nxt not in visited_pages:
                queue.append((nxt, depth + 1))
    print(f"\nDone. Pages crawled: {len(visited_pages)}  Images downloaded: {len(seen_images)}")


def main() -> int:

    ap = argparse.ArgumentParser(description="Recursively download images from a website.")
    ap.add_argument("url", help="Starting URL, e.g. https://example.com/")
    ap.add_argument("-o", "--output", default="downloads", help="Output directory (default: ./downloads)")
    ap.add_argument("-m", "--max-pages", type=int, default=200, help="Maximum number of HTML pages to crawl")
    ap.add_argument("-M", "--max-depth", type=int, default=3, help="Maximum link-following depth")
    ap.add_argument("-a", "--all-hosts", action="store_true", help="Follow links to external hosts too")
    ap.add_argument("-t", "--timeout", type=int, default=30, help="Per-request timeout in seconds")
    args = ap.parse_args()
    crawl(
        start_url=args.url,
        out_dir=Path(args.output),
        max_pages=args.max_pages,
        max_depth=args.max_depth,
        same_host=not args.all_hosts,
        timeout=args.timeout,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
