#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement check4update.py, a Termux script that reports outdated installed Python packages and writes a requirements file with the latest versions.

## Goal
Enumerate installed distributions, query PyPI for each package's latest version in parallel, print an updatable table, and save "name==latest" lines to requirements.txt in the purelib site-packages directory.

## Interface
- _normalize_name(name: str) -> str: lowercase; runs of hyphens, underscores, and dots collapse to a single hyphen (PEP 503 style).
- get_installed_packages() -> dict[str, str]: via importlib.metadata.distributions(), name and version from each distribution's metadata, normalized, sorted by name.
- get_latest_version(pkg_info) -> tuple[str, str, str] | None: fetches https://pypi.org/pypi/<name>/json with pycurl (FOLLOWLOCATION, 30 second timeout, USERAGENT "Package-Checker/1.0"); HTTP 200 with a version returns (name, current, latest); a missing version prints a warning and returns None; other response codes print "Error: HTTP <code> for <name>"; any exception prints "Error fetching <name>: <reason>"; all failures return None.
- compare_versions(pkg_version_tuple) -> tuple | None: passes through the tuple when versions differ, else None.
- main() (no annotations); entry under the main guard via raise SystemExit(main()).

## Behavior & Invariants
- main() uses a multiprocessing Pool of 8 processes: map get_latest_version over the installed items, then compare_versions over the results; None entries are filtered.
- With no installed packages, print "No packages found in site-packages" and return.
- Updatable packages print as "name (left-padded 30) current (15) -> latest"; sorted "name==latest" lines, each newline-terminated, are written to Path(sysconfig.get_paths()["purelib"]) / "requirements.txt".
- Final summary section prints total checked, updatable, and up-to-date counts between separator lines.

## Constraints
Termux shebang; from __future__ import annotations; stdlib (io.BytesIO, json, operator.itemgetter, pathlib, re, sysconfig, importlib.metadata, multiprocessing) plus pycurl as used above.
"""

from __future__ import annotations
from io import BytesIO
import json
from operator import itemgetter
from pathlib import Path
import re
import sysconfig


def _normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def get_installed_packages() -> dict[str, str]:
    from importlib import metadata

    packages = {}
    for distribution in metadata.distributions():
        name = distribution.metadata.get("Name")
        version = distribution.metadata.get("Version")

        if name and version:
            packages[_normalize_name(name)] = version
    return dict(sorted(packages.items(), key=itemgetter(0)))


def get_latest_version(pkg_info):
    import pycurl

    pkg_name, current_version = pkg_info
    url = f"https://pypi.org/pypi/{pkg_name}/json"
    try:
        buffer = BytesIO()
        curl = pycurl.Curl()
        curl.setopt(curl.URL, url)
        curl.setopt(curl.WRITEDATA, buffer)
        curl.setopt(curl.FOLLOWLOCATION, 1)
        curl.setopt(curl.TIMEOUT, 30)
        curl.setopt(curl.USERAGENT, "Package-Checker/1.0")
        curl.perform()
        response_code = curl.getinfo(curl.RESPONSE_CODE)
        curl.close()
        if response_code == 200:
            data = json.loads(buffer.getvalue().decode("utf-8"))
            latest_version = data.get("info", {}).get("version", "")
            if latest_version:
                return (pkg_name, current_version, latest_version)
            else:
                print(f"Warning: No version info for {pkg_name}")
                return None
        else:
            print(f"Error: HTTP {response_code} for {pkg_name}")
            return None
    except Exception as e:
        print(f"Error fetching {pkg_name}: {e!s}")
        return None


def compare_versions(pkg_version_tuple):
    if pkg_version_tuple is None:
        return None
    pkg_name, current_version, latest_version = pkg_version_tuple
    if current_version != latest_version:
        return (pkg_name, current_version, latest_version)
    return None


def main():
    import multiprocessing as mp

    print("Getting installed packages...")
    installed_packages = get_installed_packages()
    if not installed_packages:
        print("No packages found in site-packages")
        return
    print(f"Found {len(installed_packages)} installed packages")
    print("Checking for updates from PyPI...")

    with mp.Pool(processes=8) as pool:
        latest_versions = pool.map(get_latest_version, installed_packages.items())
        updatable_packages = pool.map(compare_versions, latest_versions)

    updatable_packages = [pkg for pkg in updatable_packages if pkg is not None]

    if updatable_packages:
        print("\n" + "=" * 40)
        print("UPDATABLE PACKAGES:")
        print("=" * 40)
        requirements_lines = []
        for pkg_name, current_version, latest_version in updatable_packages:
            print(f"{pkg_name:30s} {current_version:15s} -> {latest_version}")
            requirements_lines.append(f"{pkg_name}=={latest_version}\n")

        site_packages = Path(sysconfig.get_paths()["purelib"])
        requirements_path = site_packages / "requirements.txt"

        with open(requirements_path, "w") as f:
            f.writelines(sorted(requirements_lines))
        print(f"\n{len(updatable_packages)} packages can be updated")
        print(f"Upgradable packages saved to: {requirements_path}")
    else:
        print("\nAll packages are up to date!")

    print("\n" + "=" * 40)
    print("SUMMARY:")
    print(f"Total packages checked: {len(installed_packages)}")
    print(f"Updatable packages: {len(updatable_packages)}")
    print(f"Up to date: {len(installed_packages) - len(updatable_packages)}")


if __name__ == "__main__":
    raise SystemExit(main())
