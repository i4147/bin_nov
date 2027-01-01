#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Fetch the newest packages from the PyPI RSS feed and save their names, one per line, to latest_pypi_packages.txt.

## Interface
- RSS_URL = "https://pypi.org/rss/packages.xml"
- OUTPUT_FILE = Path("latest_pypi_packages.txt")
- def fetch_latest_packages(url: str = RSS_URL) -> list[str]: imports urllib.request and xml.etree.ElementTree inside; request the feed with User-Agent pypi-latest-fetcher/1.0 and a 30 second timeout, parse the XML, and for each ./channel/item derive the package name: from the link text after /project/ (trailing slashes stripped) when the link contains it, otherwise from the title with its trailing space-separated token removed; skip items yielding an empty name.
- def main() -> None: fetch, write the names joined by newlines plus a final newline in UTF-8, print "Saved {n} package names to {resolved path}", then "  - {name}" per package.
Entry: raise SystemExit(main()).

## Behavior
No CLI arguments; network or XML errors propagate uncaught (non-zero exit). A feed with no items writes an empty file (just the newline) and reports zero.

## Constraints
; no __future__ import; stdlib pathlib, urllib.request, xml.etree.ElementTree only. The module keeps a two-line docstring stating the goal.
"""

from pathlib import Path


RSS_URL = "https://pypi.org/rss/packages.xml"
OUTPUT_FILE = Path("latest_pypi_packages.txt")


def fetch_latest_packages(url: str = RSS_URL) -> list[str]:
    import urllib.request
    import xml.etree.ElementTree as ET

    req = urllib.request.Request(url, headers={"User-Agent": "pypi-latest-fetcher/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = resp.read()

    root = ET.fromstring(data)
    names: list[str] = []

    for item in root.findall("./channel/item"):
        title = item.findtext("title", default="").strip()
        link = item.findtext("link", default="").strip()

        name = ""
        if "/project/" in link:
            name = link.rstrip("/").rsplit("/project/", 1)[-1]
        elif title:
            name = title.rsplit(" ", 1)[0]

        if name:
            names.append(name)

    return names


def main() -> None:
    packages = fetch_latest_packages()
    OUTPUT_FILE.write_text("\n".join(packages) + "\n", encoding="utf-8")
    print(f"Saved {len(packages)} package names to {OUTPUT_FILE.resolve()}")
    for name in packages:
        print(f"  - {name}")


if __name__ == "__main__":
    raise SystemExit(main())
