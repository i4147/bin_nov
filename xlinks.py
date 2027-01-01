#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Extract every URL from a remote web page and save the unique ones to urls.txt.

## Goal
With exactly one argument (the URL), fetch the HTML, harvest all http/https URLs appearing anywhere in the page plus every href/src attribute value (absolute, or resolved against the page), dedupe, and write the sorted list to urls.txt, one per line, each followed by a newline.

## Interface
- fetch_html(url: str, timeout: int = 15) -> str: urllib.request.Request carrying a desktop Chrome/120 User-Agent; urlopen with the timeout; charset from the response headers get_content_charset() or utf-8; body decoded with errors replaced.
- extract_urls(html: str, base_url: str) -> set[str]: first a case-insensitive regex for http/https URLs running until whitespace or quote or angle-bracket characters, with trailing punctuation stripped (periods, commas, semicolons, colons, exclamation and question marks, closing parentheses, the closing square bracket, apostrophes and quotes); then a regex for href and src attribute values in single or double quotes: skip empty values, "#" fragments, and javascript:, mailto:, tel:, data: schemes; resolve the rest with urljoin(base_url, value). Returns the set, unordered.
- save_urls(urls, filename: str = "urls.txt") -> None: sorted(urls), one per line, utf-8.
- main() -> None.

## CLI and errors (manual argv)
argv length not exactly 2 → "Usage: python script.py <URL>", exit 1. urlparse validation: scheme must be http or https with a non-empty netloc, else "Invalid URL: {url}", exit 1. Progress prints "Fetching: {url}", "Downloaded {n} characters of HTML.", "Found {n} unique URLs.", "Saved to urls.txt". urllib.error.HTTPError → "HTTP error {code}: {reason}"; URLError → "URL error: {reason}"; other exceptions → "Error: {e}"; all exit 1.

## Constraints
 with the annotations future import; stdlib only: re, sys, typing, urllib.error, urllib.parse, urllib.request.
"""

from __future__ import annotations
import re
import sys
from typing import TYPE_CHECKING, Any, Iterable, Sequence
import urllib.error
from urllib.parse import urljoin, urlparse
import urllib.request


def fetch_html(url: str, timeout: int = 15) -> str:
    """Fetch HTML content from a URL."""

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        )
    }
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, errors="replace")


def extract_urls(html: str, base_url: str):
    """
    Extract URLs from HTML content.
    - Absolute URLs (http://, https://) are kept as-is.
    - Relative URLs (href/src) are resolved against the base URL.
    - Fragment-only links (#...) are skipped.
    """

    urls = set()

    # 1) Absolute URLs anywhere in the page
    absolute_pattern = re.compile(r'https?://[^\s"\'<>]+', re.IGNORECASE)
    for match in absolute_pattern.findall(html):
        # Clean trailing punctuation that isn't part of the URL
        cleaned = match.rstrip(".,;:!?)\\]'\"")
        urls.add(cleaned)

    # 2) href/src attributes (may be relative)
    attr_pattern = re.compile(r'(?:href|src)\s*=\s*["\']([^"\']+)["\']', re.IGNORECASE)
    for raw in attr_pattern.findall(html):
        raw = raw.strip()
        if not raw or raw.startswith("#"):
            continue
        if raw.lower().startswith(("javascript:", "mailto:", "tel:", "data:")):
            continue
        # Resolve relative URLs against the base URL
        resolved = urljoin(base_url, raw)
        urls.add(resolved)

    return urls


def save_urls(urls: Iterable[Any], filename: str = "urls.txt") -> None:
    """Save a sorted list of URLs to a file."""
    with open(filename, "w", encoding="utf-8") as f:
        f.writelines(url + "\n" for url in sorted(urls))


def main() -> None:

    if len(sys.argv) != 2:
        print("Usage: python script.py <URL>")
        sys.exit(1)

    target_url = sys.argv[1]

    # Basic validation
    parsed = urlparse(target_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        print(f"Invalid URL: {target_url}")
        sys.exit(1)

    print(f"Fetching: {target_url}")
    try:
        html = fetch_html(target_url)
    except urllib.error.HTTPError as e:
        print(f"HTTP error {e.code}: {e.reason}")
        sys.exit(1)
    except urllib.error.URLError as e:
        print(f"URL error: {e.reason}")
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)

    print(f"Downloaded {len(html)} characters of HTML.")
    urls = extract_urls(html, target_url)
    print(f"Found {len(urls)} unique URLs.")

    save_urls(urls, "urls.txt")
    print("Saved to urls.txt")


if __name__ == "__main__":
    raise SystemExit(main())
