#!/data/data/com.termux/files/usr/bin/env python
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
