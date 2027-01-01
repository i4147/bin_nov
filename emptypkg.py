#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a packaging-hygiene audit: find installed distributions and wheel files that contain no real payload, only metadata.

## Interface
- is_empty_package(dist_info_path) -> bool: a dist-info directory is empty when its RECORD csv exists and every non-empty row's first column resolves to a path inside the dist-info directory itself (the dist-info parent joined with the recorded path, resolved, must start with the resolved dist-info path followed by a separator). Missing RECORD gives False.
- is_empty_whl(whl_path: Path) -> bool: open as zip; collect members whose name contains ".dist-info/"; none gives False; take the first member's top-level segment as the metadata directory and require every non-directory entry to live under it, otherwise False. zipfile.BadZipFile prints "Warning: <path> is not a valid zip file" and returns False. zipfile may be imported locally.
- find_empty_packages(site_packages): top-level *.dist-info directories that pass is_empty_package, returned as str paths; a non-directory site path yields an empty list.
- find_empty_wheels(cwd: Path) -> list: non-recursive cwd glob("*.whl") filtered by is_empty_whl, as str paths.
- main() -> None.

## Behavior & Invariants
site_packages comes from sysconfig.get_paths()["purelib"]. Report sections: "Empty installed packages (site-packages)" listing each entry, else "No empty installed packages found."; "Empty wheel files in current directory" listing each, else "No empty wheel files found in current directory."; when both lists are empty also print "No empty packages or wheels found.".

## Constraints
; from __future__ import annotations; stdlib only: csv, pathlib, sysconfig, zipfile.
"""

from __future__ import annotations
import csv
from pathlib import Path
import sysconfig


def is_empty_package(dist_info_path) -> bool:
    dist_info_path = Path(dist_info_path)
    record_file = dist_info_path / "RECORD"
    if not record_file.is_file():
        return False
    with record_file.open(newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        for row in reader:
            if not row:
                continue
            rel_path = row[0]
            abs_path = (dist_info_path.parent / rel_path).resolve()
            if not str(abs_path).startswith(str(dist_info_path.resolve()) + "/"):
                return False
    return True


def is_empty_whl(whl_path: Path) -> bool:
    import zipfile

    try:
        with zipfile.ZipFile(whl_path, "r") as zf:
            dist_info_dirs = [name for name in zf.namelist() if ".dist-info/" in name]
            if not dist_info_dirs:
                return False
            dist_info_dir = dist_info_dirs[0].split("/")[0] + "/"
            for file_name in zf.namelist():
                if file_name.endswith("/"):
                    continue
                if not file_name.startswith(dist_info_dir):
                    return False
            return True
    except zipfile.BadZipFile:
        print(f"Warning: {whl_path} is not a valid zip file")
        return False


def find_empty_packages(site_packages: str):
    site_packages_path = Path(site_packages)
    empty = []
    if not site_packages_path.is_dir():
        return empty
    for entry in site_packages_path.iterdir():
        if entry.name.endswith(".dist-info") and entry.is_dir() and is_empty_package(entry):
            empty.append(str(entry))
    return empty


def find_empty_wheels(cwd: Path) -> list:
    empty_wheels = []
    for file in cwd.glob("*.whl"):
        if is_empty_whl(file):
            empty_wheels.append(str(file))
    return empty_wheels


def main() -> None:
    site_packages = sysconfig.get_paths()["purelib"]
    empty_installed = find_empty_packages(site_packages)
    cwd = Path.cwd()
    empty_wheels = find_empty_wheels(cwd)
    if empty_installed:
        print("\n=== Empty installed packages (site-packages) ===")
        for pkg in empty_installed:
            print(f"  {pkg}")
    else:
        print("\nNo empty installed packages found.")
    if empty_wheels:
        print("\n=== Empty wheel files in current directory ===")
        for whl in empty_wheels:
            print(f"  {whl}")
    else:
        print("\nNo empty wheel files found in current directory.")
    if not empty_installed and not empty_wheels:
        print("\nNo empty packages or wheels found.")


if __name__ == "__main__":
    raise SystemExit(main())
