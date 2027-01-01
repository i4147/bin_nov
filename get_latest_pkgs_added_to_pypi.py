#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement get_latest_pkgs_added_to_pypi.py, which fetches the PyPI updates RSS feed and saves it as JSON, CSV, or text.

## Goal
Download https://pypi.org/rss/updates.xml, parse item entries into package dicts, optionally trim to the newest N, and write them to an output file in the chosen format, printing a short summary.

## Interface
- fetch_pypi_updates() -> list[dict[str, str]]: GET the updates feed with a 30 second timeout; raise_for_status; parse the XML body. Each .//item contributes title, link, description, pub_date, guid (empty string when the element is missing); items whose title is non-empty also get package_name = the first title token and version = the second token or empty. requests.RequestException prints "Error fetching RSS feed: {e}" to stderr and exits 1; ET.ParseError prints "Error parsing XML: {e}" and exits 1.
- save_to_json(packages, filename): json.dump with indent 2 and ensure_ascii=False; prints "Saved {n} packages to {filename}".
- save_to_csv(packages, filename): an empty list prints "No packages to save" to stderr and writes nothing; otherwise csv.DictWriter with fieldnames from the first record's keys, header plus rows, newline="" and UTF-8; the same saved line.
- save_to_text(packages, filename): header "PyPI Latest Package Updates", "Fetched at: {isoformat now}", an equals rule, then numbered blocks with Version, Published, Link, Description using .get defaults Unknown and N/A; the same saved line.
- main(): argparse described below. Entry raise SystemExit(main()).

Argparse: description "Fetch latest package updates from PyPI RSS feed"; -o/--output default pypi_updates.json; -f/--format choices json, csv, txt, default json; -n/--num-packages type int, default None.

## Behavior & Invariants
- Flow: print "Fetching latest packages from PyPI..."; fetch; -n trims packages to the first N when set; the output filename is the -o value without its final extension plus the format's extension (json/csv/txt); dispatch to the matching saver; then "Summary:" with "  Total packages fetched: {n}" and, when packages exist, "  Latest package: {name} v{version}" and "  Latest update time: {pub_date}" from the first record.
- requests and xml.etree.ElementTree are imported inside fetch_pypi_updates.

## Spec Gaps
- CSV rows may lack package_name and version when an item has no title, while the header comes from the first record; DictWriter semantics apply (missing keys filled, extra keys an error), so the first record is expected to be representative.

## Constraints
 Stdlib: argparse, csv, datetime, json, sys, xml.etree.ElementTree. Third-party: requests only. No dh.
"""

from __future__ import annotations
import argparse
import csv
from datetime import datetime
import json
import sys


def fetch_pypi_updates() -> list[dict[str, str]]:
    import xml.etree.ElementTree as ET
    import requests

    url = "https://pypi.org/rss/updates.xml"
    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        root = ET.fromstring(response.content)
        namespaces = {"atom": "http://www.w3.org/2005/Atom", "dc": "http://purl.org/dc/elements/1.1/"}
        packages = []
        for item in root.findall(".//item"):
            package_info = {
                "title": item.find("title").text if item.find("title") is not None else "",
                "link": item.find("link").text if item.find("link") is not None else "",
                "description": item.find("description").text if item.find("description") is not None else "",
                "pub_date": item.find("pubDate").text if item.find("pubDate") is not None else "",
                "guid": item.find("guid").text if item.find("guid") is not None else "",
            }
            if package_info["title"]:
                parts = package_info["title"].split()
                if parts:
                    package_info["package_name"] = parts[0]
                    package_info["version"] = parts[1] if len(parts) > 1 else ""
            packages.append(package_info)
        return packages
    except requests.RequestException as e:
        print(f"Error fetching RSS feed: {e}", file=sys.stderr)
        sys.exit(1)
    except ET.ParseError as e:
        print(f"Error parsing XML: {e}", file=sys.stderr)
        sys.exit(1)


def save_to_json(packages: list[dict[str, str]], filename: str) -> None:
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(packages, f, indent=2, ensure_ascii=False)
    print(f"Saved {len(packages)} packages to {filename}")


def save_to_csv(packages: list[dict[str, str]], filename: str) -> None:
    if not packages:
        print("No packages to save", file=sys.stderr)
        return
    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=packages[0].keys())
        writer.writeheader()
        writer.writerows(packages)
    print(f"Saved {len(packages)} packages to {filename}")


def save_to_text(packages: list[dict[str, str]], filename: str) -> None:
    with open(filename, "w", encoding="utf-8") as f:
        f.write("PyPI Latest Package Updates\n")
        f.write(f"Fetched at: {datetime.now().isoformat()}\n")
        f.write("=" * 40 + "\n\n")
        for i, pkg in enumerate(packages, 1):
            f.write(f"{i}. {pkg.get('package_name', 'Unknown')}\n")
            f.write(f"   Version: {pkg.get('version', 'N/A')}\n")
            f.write(f"   Published: {pkg.get('pub_date', 'N/A')}\n")
            f.write(f"   Link: {pkg.get('link', 'N/A')}\n")
            f.write(f"   Description: {pkg.get('description', 'N/A')}\n")
            f.write("\n")
    print(f"Saved {len(packages)} packages to {filename}")


def main():

    parser = argparse.ArgumentParser(description="Fetch latest package updates from PyPI RSS feed")
    parser.add_argument(
        "-o", "--output", default="pypi_updates.json", help="Output filename (default: pypi_updates.json)"
    )
    parser.add_argument(
        "-f", "--format", choices=["json", "csv", "txt"], default="json", help="Output format (default: json)"
    )
    parser.add_argument(
        "-n", "--num-packages", type=int, default=None, help="Number of latest packages to save (default: all)"
    )
    args = parser.parse_args()
    print("Fetching latest packages from PyPI...")
    packages = fetch_pypi_updates()
    if args.num_packages:
        packages = packages[: args.num_packages]
    base_name = args.output.rsplit(".", 1)[0]
    extension_map = {"json": ".json", "csv": ".csv", "txt": ".txt"}
    filename = base_name + extension_map.get(args.format, ".json")
    save_functions = {"json": save_to_json, "csv": save_to_csv, "txt": save_to_text}
    save_functions[args.format](packages, filename)
    print("\nSummary:")
    print(f"  Total packages fetched: {len(packages)}")
    if packages:
        print(f"  Latest package: {packages[0].get('package_name', 'Unknown')} v{packages[0].get('version', '?')}")
        print(f"  Latest update time: {packages[0].get('pub_date', 'Unknown')}")


if __name__ == "__main__":
    raise SystemExit(main())
