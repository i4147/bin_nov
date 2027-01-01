#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement psearch.py, a CLI tool that searches PyPI package names and prints text or JSON results.

## Goal
Given a query, fetch PyPI package data over HTTP, keep packages whose name contains the query case-insensitively, and print matches as human-readable blocks or as a JSON array. No matches in text mode exits 1; request failures print an error to stderr and yield no results.

## Interface
- @dataclass Package with fields name: str, version: str, summary: str, url: str; __str__ returns "{name} ({version})" then a two-space-indented summary line and a two-space-indented url line.
- class PyPISearch with class constants BASE_URL = "https://pypi.org/pypi" and SEARCH_URL = "https://pypi.org/pypi/_/json".
  - __init__(self, timeout: int = 10) stores the timeout.
  - search(self, query: str, limit: int | None = None) -> list[Package]: requests.get the SEARCH_URL with the timeout, raise_for_status, parse JSON; on any requests.RequestException print "Error fetching PyPI data: {e}" to stderr and return []. Iterate the "packages" dict; a package matches when the lowercase query is a substring of the lowercase name. Build Package with version from the "latest" entry ("unknown" fallback), summary ("No description" fallback), and url "{BASE_URL}/{name}/". Stop early once limit matches are collected (limit None or falsy means unlimited). Return results sorted by lowercase name.
  - search_json(self, query: str, limit: int | None = None) -> str: search then json.dumps a list of dicts with keys name, version, summary, url, indent 2.
- main(): argparse, description "Search PyPI packages", formatter RawDescriptionHelpFormatter; positional "query" (help "Package name or keyword to search"); -l/--limit int default None (help "Limit results (default: all matches)"); -j/--json store_true (help "Output as JSON"); -t/--timeout int default 10 (help "Request timeout in seconds (default: 10)"). Entry: raise SystemExit(main()).

## Behavior and Invariants
JSON mode prints the JSON string. Text mode: zero results prints "No packages found for '{query}'" to stderr and exits 1; otherwise prints "Found {n} package(s):", a blank line, then each package followed by a blank line.

## Constraints
; from __future__ import annotations. Stdlib: argparse, dataclasses, json, sys. Third-party requests, imported lazily inside search; Response methods used: raise_for_status, .json().
"""

from __future__ import annotations
import argparse
from dataclasses import dataclass
import json
import sys


@dataclass
class Package:
    name: str
    version: str
    summary: str
    url: str

    def __str__(self) -> str:
        return f"{self.name} ({self.version})\n  {self.summary}\n  {self.url}"


class PyPISearch:
    BASE_URL = "https://pypi.org/pypi"
    SEARCH_URL = "https://pypi.org/pypi/_/json"

    def __init__(self, timeout: int = 10):
        self.timeout = timeout

    def search(self, query: str, limit: int | None = None) -> list[Package]:
        import requests

        try:
            response = requests.get(self.SEARCH_URL, timeout=self.timeout)
            response.raise_for_status()
            data = response.json()
        except requests.RequestException as e:
            print(f"Error fetching PyPI data: {e}", file=sys.stderr)
            return []
        query_lower = query.lower()
        results = []
        for pkg_name, pkg_data in data.get("packages", {}).items():
            if query_lower in pkg_name.lower():
                info = pkg_data.get("latest", {})
                results.append(
                    Package(
                        name=pkg_name,
                        version=info.get("version", "unknown"),
                        summary=info.get("summary", "No description"),
                        url=f"{self.BASE_URL}/{pkg_name}/",
                    )
                )
            if limit and len(results) >= limit:
                break
        return sorted(results, key=lambda p: p.name.lower())

    def search_json(self, query: str, limit: int | None = None) -> str:
        results = self.search(query, limit)
        return json.dumps(
            [{"name": pkg.name, "version": pkg.version, "summary": pkg.summary, "url": pkg.url} for pkg in results],
            indent=2,
        )


def main():
    parser = argparse.ArgumentParser(
        description="Search PyPI packages", formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("query", help="Package name or keyword to search")
    parser.add_argument("-l", "--limit", type=int, default=None, help="Limit results (default: all matches)")
    parser.add_argument("-j", "--json", action="store_true", help="Output as JSON")
    parser.add_argument("-t", "--timeout", type=int, default=10, help="Request timeout in seconds (default: 10)")
    args = parser.parse_args()
    searcher = PyPISearch(timeout=args.timeout)
    if args.json:
        print(searcher.search_json(args.query, args.limit))
    else:
        results = searcher.search(args.query, args.limit)
        if not results:
            print(f"No packages found for '{args.query}'", file=sys.stderr)
            sys.exit(1)
        print(f"Found {len(results)} package(s):\n")
        for pkg in results:
            print(pkg)
            print()


if __name__ == "__main__":
    raise SystemExit(main())
