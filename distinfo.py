#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Report installed packages that have more than one version present across the site-packages directories.

## Interface
- def get_site_packages_dirs(): site.getsitepackages() entries (any exception suppressed, contributing nothing) plus site.getusersitepackages(), deduplicated preserving first-occurrence order.
- def parse_pkg_info(dirname): match directory names of the form NAME-VERSION.dist-info or NAME-VERSION.egg-info, where VERSION starts with a digit and runs lazily up to the suffix; return (name.lower(), version), else (None, None).
- def find_multiple_versions() -> None. Entry: called directly under the main guard (exit 0).

## Behavior
For each returned directory that exists, scan its direct entries; every name ending in .dist-info or .egg-info is parsed and its version recorded per lowercase package name. Then print, for packages with two or more distinct versions in sorted-by-name order: an empty line, "Package: {pkg}", then "  - Version: {v}" per version in sorted order. Finish with an empty line and "Done.". Missing site directories are skipped; non-matching entry names are ignored. No CLI arguments.

## Constraints
; from __future__ import annotations; stdlib collections.defaultdict, contextlib.suppress, pathlib, re, site only.
"""

from __future__ import annotations
from collections import defaultdict
import contextlib
from pathlib import Path
import re
import site


def get_site_packages_dirs():
    dirs = []
    with contextlib.suppress(Exception):
        dirs.extend(site.getsitepackages())
    dirs.append(site.getusersitepackages())
    return list(dict.fromkeys(dirs))


def parse_pkg_info(dirname):
    m = re.match(r"(.+)-(\d+.*?)(\.dist-info|\.egg-info)$", dirname)
    if m:
        return m.group(1).lower(), m.group(2)
    return None, None


def find_multiple_versions() -> None:
    pkg_versions = defaultdict(set)
    for sp_dir in get_site_packages_dirs():
        sp_path = Path(sp_dir)
        if not sp_path.is_dir():
            continue
        for entry in sp_path.iterdir():
            if entry.name.endswith((".dist-info", ".egg-info")):
                name, version = parse_pkg_info(entry.name)
                if name:
                    pkg_versions[name].add(version)
    for pkg, versions in sorted(pkg_versions.items()):
        if len(versions) > 1:
            print(f"\nPackage: {pkg}")
            for v in sorted(versions):
                print(f"  - Version: {v}")
    print("\nDone.")


if __name__ == "__main__":
    find_multiple_versions()
