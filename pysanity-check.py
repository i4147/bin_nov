#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Python environment sanity checker: verify every installed distribution is importable and report outdated packages.

## Interface
- _normalize_name(name: str) -> str: collapse runs of hyphens, underscores and dots into a single hyphen, lowercased (PEP 503 style); implemented with the re.sub alias imported as re_sub.
- get_installed_python_packages() -> list[tuple[str, str]]: iterate importlib_metadata.distributions() (imported locally); take metadata Name and Version through _normalize_name; keep only pairs where both are present.
- check_package_importable(package_name: str) -> tuple[bool, str]: importlib.import_module; success gives (True, "OK"); ImportError gives (False, "ImportError: <e>"); any other exception gives (False, "Unexpected error: <e>").
- get_latest_version(package_name: str) -> str: run [sys.executable, "-m", "pip", "install", "<pkg>==", "--dry-run"] captured, text, check=True; extract the first "would be installed (...)" match from stdout; CalledProcessError or no match returns "Unknown".
- main() -> None. The module imports both re and re.sub (as re_sub).

## Behavior & Invariants
Header "=== Python Packages Sanity Check ===" then "Found N installed Python packages.". Importability pass: failures print "[!] <name> (v<version>): <msg>" and are counted. Version pass prints "Checking for outdated packages (this may take a while)..."; a package is outdated when the latest version is neither "Unknown" nor the installed one; outdated entries print "- <name>: <ver> (latest: <lat>)", otherwise "All packages are up to date.". Summary prints "Issues found: N" plus "All packages are importable." or "Some packages may need attention.". Note the checks use normalized distribution names, which can differ from the actual import names.

## Constraints
; from __future__ import annotations; stdlib importlib, re, subprocess, sys; third-party importlib_metadata (distributions()).
"""

from __future__ import annotations
import importlib
import re
from re import sub as re_sub
import subprocess
import sys


def _normalize_name(name: str) -> str:

    return re_sub(r"[-_.]+", "-", name).lower()


def get_installed_python_packages() -> list[tuple[str, str]]:
    import importlib_metadata

    pkgs = []
    for d in importlib_metadata.distributions():
        pkgname = d.metadata.get("Name")
        pkgname = _normalize_name(pkgname)
        pkgver = d.metadata.get("Version")
        if pkgname and pkgver:
            pkgs.append((pkgname, pkgver))
    return pkgs


def check_package_importable(package_name: str) -> tuple[bool, str]:
    try:
        importlib.import_module(package_name)
        return True, "OK"
    except ImportError as e:
        return False, f"ImportError: {e}"
    except Exception as e:
        return False, f"Unexpected error: {e}"


def get_latest_version(package_name: str) -> str:
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pip", "install", f"{package_name}==", "--dry-run"],
            capture_output=True,
            text=True,
            check=True,
        )
        match = re.search(r"would be installed \(([^)]+)\)", result.stdout)
        if match:
            return match.group(1)
    except subprocess.CalledProcessError:
        pass
    return "Unknown"


def main() -> None:
    print("=== Python Packages Sanity Check ===")
    installed_pkgs = get_installed_python_packages()
    print(f"Found {len(installed_pkgs)} installed Python packages.\n")
    issues_found = 0
    for pkg_name, pkg_version in installed_pkgs:
        is_ok, msg = check_package_importable(pkg_name)
        if not is_ok:
            print(f"[!] {pkg_name} (v{pkg_version}): {msg}")
            issues_found += 1
    print("\n=== Version Check (Optional) ===")
    print("Checking for outdated packages (this may take a while)...")
    outdated_pkgs = []
    for pkg_name, pkg_version in installed_pkgs:
        latest_version = get_latest_version(pkg_name)
        if latest_version not in {"Unknown", pkg_version}:
            outdated_pkgs.append((pkg_name, pkg_version, latest_version))
    if outdated_pkgs:
        print("Outdated packages found:")
        for pkg_name, pkg_version, latest_version in outdated_pkgs:
            print(f"- {pkg_name}: {pkg_version} (latest: {latest_version})")
    else:
        print("All packages are up to date.")
    print("\n=== Summary ===")
    print(f"Issues found: {issues_found}")
    if issues_found == 0:
        print("All packages are importable.")
    else:
        print("Some packages may need attention.")


if __name__ == "__main__":
    raise SystemExit(main())
