#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement sgist.py, a Termux CLI tool that searches recent public GitHub gists by keyword using a 4-process pool.

## Goal
Fetch the requested number of pages of public gists from the GitHub API in parallel, deduplicate by gist id, filter by required terms and optional language, and log each matching gist with its description, URL, and file names. Env: optional GIST_TOKEN adds a Bearer Authorization header; HEADERS always carry the GitHub JSON Accept header and a gist-search User-Agent; API_URL = "https://api.github.com/gists/public".

## Interface
- fetch_page(job: tuple[int, int]) -> list[dict]: job is (page, per_page); GET API_URL with those query params, 15 second timeout, and HEADERS; on requests.RequestException log a warning with the page number and return [].
- matches(gist: dict, terms: list[str], language: str | None) -> bool: haystack is the gist description (or empty string when None) joined with all file names, lowercased; every term must appear; when language is given at least one file's language attribute must equal it case-insensitively.
- main() -> None. argparse: description "Search public GitHub gists by keyword"; positional "query" nargs "+" (help "Terms that must all appear in the description or filenames"); -n/--pages int default 5 (help "Number of pages to scan (default: 5)"); -s/--per-page int default 100, choices range(1, 101), metavar "1-100"; -l/--language (help "Only show gists containing this language, e.g. python"); -v/--verbose store_true (help "Show debug logging"). Entry: raise SystemExit(main()).

## Behavior and Invariants
Logging goes through loguru: remove default handlers, add a sink that prints messages raw, at DEBUG level when verbose else INFO. Query terms are lowercased. Jobs are one per page from 1 to pages with the chosen per_page, run through multiprocessing Pool(4) with imap_unordered. Results stream in as pages complete: skip gists whose id was already seen or that fail matches; count and log each hit at success level with the description (fallback "(no description)"), the html_url, and comma-joined file names. Finish with an info line "Scanned {pages} pages, found {hits} matching gists".

## Constraints
; from __future__ import annotations. Stdlib: argparse, os, multiprocessing (imported inside main). Third-party: requests (lazily inside fetch_page), loguru (logger.debug/warning/success/info with brace-style formatting).
"""

from __future__ import annotations
import argparse
import os


API_URL: str = "https://api.github.com/gists/public"
TOKEN = os.environ.get("GIST_TOKEN")
HEADERS: dict[str, str] = {"Accept": "application/vnd.github+json", "User-Agent": "gist-search"}
if TOKEN:
    HEADERS["Authorization"] = f"Bearer {TOKEN}"


def fetch_page(job: tuple[int, int]) -> list[dict]:

    from loguru import logger
    import requests

    page, per_page = job
    try:
        resp = requests.get(API_URL, headers=HEADERS, params={"page": page, "per_page": per_page}, timeout=15)
        resp.raise_for_status()
        logger.debug("page {} returned {} gists", page, len(resp.json()))
        return resp.json()
    except requests.RequestException as exc:
        logger.warning("page {} failed: {}", page, exc)
        return []


def matches(gist: dict, terms: list[str], language: str | None) -> bool:
    files = gist.get("files", {})
    haystack = " ".join([gist.get("description") or "", *files.keys()]).lower()
    if not all(term in haystack for term in terms):
        return False
    if language:
        return any((f.get("language") or "").lower() == language.lower() for f in files.values())
    return True


def main() -> None:

    import multiprocessing as mp
    from loguru import logger

    parser = argparse.ArgumentParser(description="Search public GitHub gists by keyword")
    parser.add_argument("query", nargs="+", help="Terms that must all appear in the description or filenames")
    parser.add_argument("-n", "--pages", type=int, default=5, help="Number of pages to scan (default: 5)")
    parser.add_argument("-s", "--per-page", type=int, default=100, choices=range(1, 101), metavar="1-100")
    parser.add_argument("-l", "--language", help="Only show gists containing this language, e.g. python")
    parser.add_argument("-v", "--verbose", action="store_true", help="Show debug logging")
    args = parser.parse_args()

    logger.remove()
    logger.add(lambda msg: print(msg, end=""), level="DEBUG" if args.verbose else "INFO")

    terms = [t.lower() for t in args.query]
    jobs = [(page, args.per_page) for page in range(1, args.pages + 1)]
    seen: set[str] = set()
    hits = 0

    with mp.Pool(processes=4) as pool:
        for gists in pool.imap_unordered(fetch_page, jobs):
            for gist in gists:
                gid = gist["id"]
                if gid in seen or not matches(gist, terms, args.language):
                    continue
                seen.add(gid)
                hits += 1
                files = ", ".join(gist.get("files", {}).keys())
                logger.success(
                    "{}\n  {}\n  files: {}", gist.get("description") or "(no description)", gist["html_url"], files
                )

    logger.info("Scanned {} pages, found {} matching gists", args.pages, hits)


if __name__ == "__main__":
    raise SystemExit(main())
