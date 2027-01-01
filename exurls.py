#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Extract and categorize every HTTP(S) link on a web page.

## Goal
Given a URL (argument or interactive prompt), fetch the page with a browser-like session, collect unique absolute http/https URLs from anchor hrefs and from video/source/iframe src attributes, split them internal vs external by host, write all_links.txt always and internal.txt / external.txt only when non-empty, then print "Total links: {n} (Internal: {i}, External: {e})".

## Interface
- create_session() -> requests.Session with headers: desktop Chrome 124 User-Agent, standard Accept media types, Accept-Language en-US with fa fallback, gzip/deflate/br encoding, keep-alive connection, Upgrade-Insecure-Requests 1, Cache-Control max-age=0.
- extract_links(url: str, session: requests.Session) -> sorted list of unique URLs: GET with timeout 30 and redirects allowed; raise_for_status; resp.encoding set to resp.apparent_encoding or "utf-8"; parsed with BeautifulSoup(resp.text, "html.parser") (bs4 imported lazily); hrefs are stripped, with empty, "#" and "javascript:" values dropped; every value urljoin-ed against the page URL; only http/https schemes kept.
- split_internal_external(base_url, links) -> (internal, external): netloc equality against urlparse(base_url).netloc; input order preserved.
- save_links(name: str, links) -> None: writes the URLs one per line joined by newlines (utf-8, no trailing newline after the last) and prints "Saved {n} links to {name}".
- main() -> None.

## CLI and error handling
description "Extract and save all URLs from a webpage"; positional url nargs="?" ("Target URL"); when absent, prompts with input("Enter URL: ") and strips. The URL must start with http:// or https:// else a stderr error and exit 1. HTTPError status 403 → stderr "Access forbidden (403). The site may be blocking automated access."; any other fetch or parse failure → stderr "Failed to fetch or parse URL: {e}"; both exit 1.

## Constraints
Shebang and annotations future import. Third-party: requests (Session, exceptions.HTTPError), bs4 (BeautifulSoup, html.parser only). Stdlib: argparse, pathlib, sys, urllib.parse.
"""

from __future__ import annotations
import argparse
from pathlib import Path
import sys
from urllib.parse import urljoin, urlparse

import requests
from requests.sessions import Session


def create_session() -> Session:
    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,fa;q=0.8",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
        "Cache-Control": "max-age=0",
    })
    return session


def extract_links(url: str, session: requests.Session):
    from bs4 import BeautifulSoup

    resp = session.get(url, timeout=30, allow_redirects=True)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "utf-8"
    soup = BeautifulSoup(resp.text, "html.parser")
    links = set()
    for tag in soup.find_all("a", href=True):
        href = tag.get("href").strip()
        if href and not href.startswith("#") and not href.startswith("javascript:"):
            abs_url = urljoin(url, href)
            parsed = urlparse(abs_url)
            if parsed.scheme in {"http", "https"}:
                links.add(abs_url)
    for tag in soup.find_all(["video", "source", "iframe"], src=True):
        src = tag.get("src").strip()
        if src:
            abs_url = urljoin(url, src)
            parsed = urlparse(abs_url)
            if parsed.scheme in {"http", "https"}:
                links.add(abs_url)
    return sorted(links)


def split_internal_external(base_url, links):
    base_domain = urlparse(base_url).netloc
    internal = []
    external = []
    for link in links:
        if urlparse(link).netloc == base_domain:
            internal.append(link)
        else:
            external.append(link)
    return internal, external


def save_links(name: str, links) -> None:
    path = Path(name)
    content = "\n".join(links)
    path.write_text(content, encoding="utf-8")
    print(f"Saved {len(links)} links to {name}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract and save all URLs from a webpage")
    parser.add_argument("url", nargs="?", help="Target URL")
    args = parser.parse_args()
    url = args.url or input("Enter URL: ").strip()
    if not url.startswith(("http://", "https://")):
        print("Error: URL must start with http:// or https://", file=sys.stderr)
        sys.exit(1)
    session = create_session()
    try:
        links = extract_links(url, session)
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 403:
            print("Access forbidden (403). The site may be blocking automated access.", file=sys.stderr)
        else:
            print(f"HTTP error: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Failed to fetch or parse URL: {e}", file=sys.stderr)
        sys.exit(1)
    internal, external = split_internal_external(url, links)
    save_links("all_links.txt", links)
    if internal:
        save_links("internal.txt", internal)
    if external:
        save_links("external.txt", external)
    print(f"Total links: {len(links)} (Internal: {len(internal)}, External: {len(external)})")


if __name__ == "__main__":
    raise SystemExit(main())
