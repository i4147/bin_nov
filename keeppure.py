#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a requirements.txt cleaner for Termux: detect installed packages that ship binary extensions (.so or .pyd) and strip them from a requirements file, keeping only pure-Python requirements.

## Interface
- get_all_dist_info_dirs(): iterate site.getsitepackages() plus site.getusersitepackages(); only existing directories count; return the joined paths of every *.dist-info child directory.
- check_package_binary(dist_info_path) -> str | None: parse the RECORD file as csv; when any first-column entry ends with .so or .pyd return the package name (dist-info directory name without .dist-info, first dash-separated token, lowercased); missing RECORD or any exception yields None.
- get_binary_packages_parallel(): map check_package_binary over all dist-info dirs with a multiprocessing.Pool of cpu_count() processes; return the set of non-None names.
- clean_requirements_txt(requirements_file: str = "requirements.txt") -> None.

## Behavior & Invariants
Missing requirements file: print "Error: <file> not found" and return. Write the newline-joined binary package names to /sdcard/data/binary and print "binary_pkgs created.". Rewrite the requirements file: comment lines (starting with #) first in original order, then the sorted pure requirement lines; blank lines dropped. A requirement's package name is the text before the first ==, >=, <= or ~=, stripped and lowercased. Removed packages are reported with a count header and bulleted sorted list; when nothing was removed print a "No binary packages found in requirements.txt" message. Main guard takes an optional argv[1] path, default requirements.txt.

## Known Issues
The source referenced Pool without importing it (only cpu_count came from multiprocessing); the implementation must import Pool together with cpu_count so the parallel scan works.

## Constraints
; from __future__ import annotations; stdlib only: csv, os, pathlib, site, multiprocessing, sys.
"""

from __future__ import annotations
import csv
import os
from pathlib import Path
import site


def get_all_dist_info_dirs():
    dist_info_dirs = []
    for site_dir in [*site.getsitepackages(), site.getusersitepackages()]:
        if Path(site_dir).exists():
            dist_info_dirs.extend(
                os.path.join(site_dir, item) for item in os.listdir(site_dir) if item.endswith(".dist-info")
            )
    return dist_info_dirs


def check_package_binary(dist_info_path) -> str | None:
    record_file = os.path.join(dist_info_path, "RECORD")
    pkg_name = Path(dist_info_path).name.replace(".dist-info", "").split("-")[0].lower()
    if Path(record_file).exists():
        try:
            with Path(record_file).open(encoding="utf-8") as f:
                reader = csv.reader(f)
                for row in reader:
                    if row and any(row[0].endswith(ext) for ext in [".so", ".pyd"]):
                        return pkg_name
        except:
            pass
    return None


def get_binary_packages_parallel():
    from multiprocessing import Pool, cpu_count

    dist_info_dirs = get_all_dist_info_dirs()
    with Pool(processes=cpu_count()) as pool:
        results = pool.map(check_package_binary, dist_info_dirs)
    return {pkg for pkg in results if pkg}


def clean_requirements_txt(requirements_file: str = "requirements.txt") -> None:
    if not Path(requirements_file).exists():
        print(f"Error: {requirements_file} not found")
        return
    binary_packages = get_binary_packages_parallel()
    with Path("/sdcard/data/binary").open("w", encoding="utf-8") as fbin:
        fbin.write("\n".join(binary_packages))
        print("binary_pkgs created.")
    with Path(requirements_file).open(encoding="utf-8") as f:
        lines = [line.rstrip() for line in f]
    comments = [line for line in lines if line.startswith("#")]
    requirements = [line for line in lines if line and not line.startswith("#")]
    pure_python = []
    removed = []
    for req in requirements:
        pkg_name = req.split("==")[0].split(">=")[0].split("<=")[0].split("~=")[0].strip().lower()
        if pkg_name in binary_packages:
            removed.append(req)
        else:
            pure_python.append(req)
    with Path(requirements_file).open("w", encoding="utf-8") as f:
        f.writelines(f"{comment}\n" for comment in comments)
        f.writelines(f"{pkg}\n" for pkg in sorted(pure_python))
    if removed:
        print(f"\n🗑️  Removed binary packages ({len(removed)}):")
        for pkg in sorted(removed):
            print(f"   - {pkg}")
    else:
        print("✅ No binary packages found in requirements.txt")


if __name__ == "__main__":
    import sys

    req_file = sys.argv[1] if len(sys.argv) > 1 else "requirements.txt"
    clean_requirements_txt(req_file)
