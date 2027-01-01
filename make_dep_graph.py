#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Build a JSON mapping of every installed distribution to its dependency names by reading site-packages METADATA files.

## Interface
- get_installed_packages_dependencies(): scans the first sys.path entry containing "site-packages". If none exists, returns the string "Could not find site-packages directory." (not a dict). Otherwise iterates its entries; for each directory ending in ".dist-info" that contains a METADATA file, the package name is the directory name with the ".dist-info" suffix removed, and the dependencies come from that file's "Requires-Dist:" lines: drop everything from ";" onward (environment markers), then strip version-specifier characters <, >, =, ~, then cut at "(" and strip whitespace. Returns dict[str, list[str]] (packages with no Requires-Dist lines map to an empty list).
- Entry: if __name__ == "__main__": calls the function; a string result is printed as an error message, otherwise it is written to package_dependencies.json with json.dump(indent=4, ensure_ascii=False), utf-8, and "Package dependencies saved to package_dependencies.json" is printed. No SystemExit wrapper; exit code follows normal termination.

## Behavior & Invariants
- Only .dist-info layouts are considered (no egg-info); METADATA must exist for a package to appear.
- Dependency entries are bare names (no versions, markers, or extras brackets); duplicates are not deduplicated.
- The output JSON is a single object mapping package name to dependency list, insertion order following os.listdir order.

## Constraints
Stdlib only: __future__ annotations, json, os, pathlib, re, sys. Termux shebang.
"""

from __future__ import annotations
import json
import os
from pathlib import Path
import re
import sys


def get_installed_packages_dependencies():
    dependencies = {}
    site_packages_path = None
    for path in sys.path:
        if "site-packages" in path:
            site_packages_path = path
            break
    if not site_packages_path:
        return "Could not find site-packages directory."
    for package_dir in os.listdir(site_packages_path):
        if package_dir.endswith(".dist-info"):
            dist_info_path = os.path.join(site_packages_path, package_dir)
            metadata_path = os.path.join(dist_info_path, "METADATA")
            if Path(metadata_path).exists():
                package_name = package_dir.split(".dist-info")[0]
                package_dependencies = []
                with Path(metadata_path).open(encoding="utf-8") as f:
                    for line in f:
                        if line.startswith("Requires-Dist:"):
                            dep = re.sub(r";.*", "", line.split("Requires-Dist:")[1].strip())
                            dep = re.sub(r"[<>=~]", "", dep).split("(")[0].strip()
                            package_dependencies.append(dep)
                dependencies[package_name] = package_dependencies
    return dependencies


if __name__ == "__main__":
    all_dependencies = get_installed_packages_dependencies()
    if isinstance(all_dependencies, str):
        print(all_dependencies)
    else:
        output_file = "package_dependencies.json"
        with Path(output_file).open("w", encoding="utf-8") as f:
            json.dump(all_dependencies, f, indent=4, ensure_ascii=False)
        print(f"Package dependencies saved to {output_file}")
