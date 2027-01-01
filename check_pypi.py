#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Classify each pinned requirement (name==version) in a requirements file by what distributions PyPI hosts for it.

## Interface
- Module constant PYPI = "https://pypi.org/pypi/{name}/{version}/json".
- def fetch(line: str): classify one requirements line; return None for blank lines or lines without ==; otherwise return (name, status) with status one of PURE, COMPILED_OR_MIXED, SDIST_ONLY, NOT_FOUND, HTTP_<code>, NETWORK_ERROR.
- def main(path: str) -> None: read the file, classify all lines concurrently with ThreadPoolExecutor(max_workers=16) (imported inside main), and print "{name:<40} {status}" for every classified line in submission order.
Entry: main(sys.argv[1] if given else "requirements.txt").

## Behavior
- Split each stripped line on the first ==; trim name and version.
- Query the PyPI JSON API with a 15 second timeout.
- HTTPError 404 gives NOT_FOUND; any other HTTPError gives HTTP_<code>; other OS-level errors (DNS, refused, timeout) give NETWORK_ERROR.
- From the release file list: any filename ending with none-any.whl gives PURE; otherwise any bdist_wheel entry gives COMPILED_OR_MIXED; otherwise SDIST_ONLY.
- Unqualified lines are skipped silently.

## Constraints
; stdlib only: json, sys, urllib.error, urllib.request, concurrent.futures (inside main). This module has no __future__ import. Exit 0; a missing requirements file propagates the exception (non-zero exit).
"""

import json
import sys
import urllib.error
import urllib.request


PYPI = "https://pypi.org/pypi/{name}/{version}/json"


def fetch(line: str):
    line = line.strip()
    if not line or "==" not in line:
        return None
    name, version = line.split("==", 1)
    url = PYPI.format(name=name.strip(), version=version.strip())
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as exc:
        return name, "NOT_FOUND" if exc.code == 404 else f"HTTP_{exc.code}"
    except OSError:
        return name, "NETWORK_ERROR"

    files = data.get("urls", [])
    if any(f["filename"].endswith("none-any.whl") for f in files):
        return name, "PURE"
    if any(f["packagetype"] == "bdist_wheel" for f in files):
        return name, "COMPILED_OR_MIXED"
    return name, "SDIST_ONLY"


def main(path: str) -> None:
    from concurrent.futures import ThreadPoolExecutor

    with open(path, encoding="utf-8") as fh:
        lines = fh.readlines()
    with ThreadPoolExecutor(max_workers=16) as pool:
        for result in pool.map(fetch, lines):
            if result:
                print(f"{result[0]:<40} {result[1]}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "requirements.txt")
