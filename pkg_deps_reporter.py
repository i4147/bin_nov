#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a dependency reporter that parses installed-package METADATA files under a site-packages root and prints or saves a formatted dependency report.

## Goal
Read dist-info METADATA files to extract Name, Version and Requires-Dist lines, for one target package (positional argument) or for every package found (-a), under a root directory (-d, default "."). Print a report to stdout; optionally save it to a file (-w, default name dependency_report.txt).

## Interface
CLI: positional package (nargs "?"); -a/--all (store_true); -w/--write (nargs "?", const "dependency_report.txt" — None when omitted, the const when given bare); -d/--directory default ".". When neither a package nor -a is given, parser.error with "You must either specify a target package name or pass the -a/--all flag."
Helper rglob plus _RGLIB_SKIP_DIRS: standard scandir-based recursive fnmatch walk (symlinks skipped, prune set applied, OSError silent, patterns containing a slash delegate to Path.rglob).
Functions:
- parse_metadata_dependencies(metadata_path: Path) -> dict with keys name, version, dependencies
- find_package_metadata(target_pkg: str, root_dir: Path) -> Path | None
- generate_report(pkgs_data: list[dict]) -> str
- main() -> None

## Behavior & Invariants
- parse_metadata_dependencies: defaults name "Unknown", version "Unknown", dependencies empty list. Case-insensitive anchored regexes for "Name:", "Version:" and "Requires-Dist:" capture the remainder of the line stripped. Scanning STOPS at the first blank line, so only the header block is parsed. Any exception prints "Error parsing metadata file {path}: {e}" to stderr and returns whatever was gathered so far.
- find_package_metadata: normalize the target and each METADATA parent directory name (lowercase, hyphens to underscores); a parent starting with "{target}-" matches; the first match wins; otherwise None.
- generate_report: a 60-character equals banner, the title "PYTHON PACKAGE DEPENDENCY DIAGNOSTIC REPORT", another 60-character banner; packages sorted by lowercase name; each block is the boxed-goods emoji (U+1F4E6) followed by " Package: {name} (v{version})", then "  └── Dependencies:" with one "      ├── {dep}" line per dependency sorted alphabetically, or "  └── Dependencies: None" when empty; a blank line and closing banner at the end.
- main: with -a print "Scanning target directory '{root}' for all package distributions..." to stderr and collect every METADATA under the resolved root; none found prints "No METADATA layout fields found in this directory tree." to stderr and exits 1. Without -a, locate the target's METADATA; missing prints "Error: Could not find METADATA for package '{p}' in '{root}'." to stderr and exits 1. Print the report to stdout. With -w write it via dh.atomic_write (UTF-8) and print "[✓] Diagnostic report safely written out to: {resolved path}" to stderr; IOError prints "[✗] Failed to write report file: {e}" to stderr. Exit 0 on the success paths.

## Constraints
Shebang; from __future__ import annotations; stdlib argparse, fnmatch, os, pathlib, re, sys, typing; dh.atomic_write(path, text, encoding=...) as the only external helper (atomic file write for text content).
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING

from dh import atomic_write


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


def parse_metadata_dependencies(metadata_path: Path) -> dict:

    pkg_info = {"name": "Unknown", "version": "Unknown", "dependencies": []}
    req_pattern = re.compile(r"^Requires-Dist:\s*(.+)$", re.IGNORECASE)
    name_pattern = re.compile(r"^Name:\s*(.+)$", re.IGNORECASE)
    version_pattern = re.compile(r"^Version:\s*(.+)$", re.IGNORECASE)
    try:
        with open(metadata_path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if not line.strip():
                    break
                name_match = name_pattern.match(line)
                if name_match:
                    pkg_info["name"] = name_match.group(1).strip()
                    continue
                version_match = version_pattern.match(line)
                if version_match:
                    pkg_info["version"] = version_match.group(1).strip()
                    continue
                req_match = req_pattern.match(line)
                if req_match:
                    pkg_info["dependencies"].append(req_match.group(1).strip())
    except Exception as e:
        print(f"Error parsing metadata file {metadata_path}: {e}", file=sys.stderr)
    return pkg_info


def find_package_metadata(target_pkg: str, root_dir: Path) -> Path | None:
    normalized_target = target_pkg.lower().replace("-", "_")
    for meta_path in rglob(root_dir, "METADATA"):
        parent_name = meta_path.parent.name.lower().replace("-", "_")
        if parent_name.startswith(f"{normalized_target}-"):
            return meta_path
    return None


def generate_report(pkgs_data: list[dict]) -> str:
    lines = []
    lines.append("=" * 60)
    lines.append("PYTHON PACKAGE DEPENDENCY DIAGNOSTIC REPORT")
    lines.append("=" * 60)
    for pkg in sorted(pkgs_data, key=lambda x: x["name"].lower()):
        lines.append(f"\n📦 Package: {pkg['name']} (v{pkg['version']})")
        if pkg["dependencies"]:
            lines.append("  └── Dependencies:")
            for dep in sorted(pkg["dependencies"]):
                lines.append(f"      ├── {dep}")
        else:
            lines.append("  └── Dependencies: None")
    lines.append("\n" + "=" * 60)
    return "\n".join(lines)


def main() -> None:

    parser = argparse.ArgumentParser(
        description="Report dependencies of installed Python packages by parsing local METADATA files."
    )
    parser.add_argument("package", nargs="?", help="Name of the specific target package to analyze.")
    parser.add_argument(
        "-a",
        "--all",
        action="store_true",
        help="Process and report dependencies for all installed packages in the tree.",
    )
    parser.add_argument(
        "-w",
        "--write",
        nargs="?",
        const="dependency_report.txt",
        help="Save report to a file. Defaults to 'dependency_report.txt' if no filename given.",
    )
    parser.add_argument(
        "-d",
        "--directory",
        default=".",
        help="Root path of the site-packages directory to parse (Defaults to current folder '.').",
    )
    args = parser.parse_args()
    root_path = Path(args.directory).resolve()
    if not args.all and not args.package:
        parser.error("You must either specify a target package name or pass the -a/--all flag.")
    pkgs_to_report = []
    if args.all:
        print(f"Scanning target directory '{root_path}' for all package distributions...", file=sys.stderr)
        metadata_files = list(rglob(root_path, "METADATA"))
        if not metadata_files:
            print("No METADATA layout fields found in this directory tree.", file=sys.stderr)
            sys.exit(1)
        for meta_path in metadata_files:
            pkgs_to_report.append(parse_metadata_dependencies(meta_path))
    else:
        meta_path = find_package_metadata(args.package, root_path)
        if not meta_path:
            print(f"Error: Could not find METADATA for package '{args.package}' in '{root_path}'.", file=sys.stderr)
            sys.exit(1)
        pkgs_to_report.append(parse_metadata_dependencies(meta_path))
    report_output = generate_report(pkgs_to_report)
    print(report_output)
    if args.write:
        output_file = Path(args.write)
        try:
            atomic_write(output_file, report_output, encoding="utf-8")
            print(f"\n[✓] Diagnostic report safely written out to: {output_file.resolve()}", file=sys.stderr)
        except IOError as e:
            print(f"\n[✗] Failed to write report file: {e}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
