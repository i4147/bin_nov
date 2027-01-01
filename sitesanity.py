#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a sanity checker for installed Python distributions that reports packages with missing recorded files and unmet core dependencies, and writes a requirements.txt of the missing top-level requirements.

## Goal
Iterate all importlib.metadata distributions in the environment (Termux site-packages), verify each RECORD-listed file exists after ignore filtering and each non-extra requirement resolves to an installed package, print a per-package report, and save the unique missing requirements. Termux CLI.

## Interface
- Logging configured at import time: loguru default handlers removed; a stdout handler at level INFO with format "[{level}] {message}".
- parse_arguments(): description "Sanity check installed Termux Python packages."; -i/--ignore (append, default []): glob pattern or filename to ignore when checking package files (e.g. "*.md"), repeatable.
- should_ignore_file(path: Path, ignore_patterns: list[str]) -> bool: True for a .pyc suffix or when the file name fnmatches any pattern.
- check_package_files(dist, ignore_patterns) -> list[str]: the recorded path strings (as written in the metadata, not absolute) of files missing on disk; empty when dist.files is None.
- check_package_dependencies(dist, installed_map: dict[str, str]) -> tuple[list[str], list[str]]: broken deps and the same strings as clean requirements; when dist.requires is None both are empty. Per requirement string: skip ones containing an extra marker ("extra =" or "extra =="); strip environment markers after the semicolon; cut the name at the first version-specifier character among <, >, =, ! and ~ applied iteratively; skip empty names; when the lowercased name is not in installed_map, the base requirement goes into both lists.
- main() -> None, exit 0.

## Behavior & Invariants
- installed_map maps lowercased distribution name to version.
- Per problematic package: "📦 PACKAGE: {name} ({version})", "   Location Target: {dist._path or 'Unknown Environment Space'}"; missing files block "   ❌ Missing Files ({n}):" showing at most the first 5 entries as "      - {f}" plus "      - ... and {x} more files missing." when truncated; missing deps block "   ⚠️  Unresolved Core Dependencies:" with "      - Missing requirement: {dep}" lines; a 40-dash separator closes each package. Missing files increment the corrupted count; missing deps increment the broken-deps count and feed the unique set.
- After the scan, unique missing deps are written to requirements.txt (sorted, one per line, each newline-terminated) and a log records the saved count and the resolved path; nothing is written when the set is empty.
- Summary logs: "=== SCAN SUMMARY ===", "Total packages evaluated: {n}", "Packages with missing files: {n}", "Packages with missing dependencies: {n}".

## Constraints
 stdlib: argparse, fnmatch.fnmatch, pathlib, sys; importlib.metadata imported lazily in main. Third-party: loguru as configured above.
- Entry: raise SystemExit(main()).
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatch
from pathlib import Path
import sys

from loguru import logger


logger.remove()
logger.add(sys.stdout, level="INFO", format="[{level}] {message}")


def parse_arguments():
    parser = argparse.ArgumentParser(description="Sanity check installed Termux Python packages.")
    parser.add_argument(
        "-i",
        "--ignore",
        action="append",
        default=[],
        help="Glob pattern or filename to ignore when checking package files (e.g., '*.md'). Can be used multiple times.",
    )
    return parser.parse_args()


def should_ignore_file(path: Path, ignore_patterns: list[str]) -> bool:
    if path.suffix == ".pyc":
        return True
    name = path.name
    return any(fnmatch(name, pattern) for pattern in ignore_patterns)


def check_package_files(dist, ignore_patterns: list[str]) -> list[str]:
    missing_files = []
    if dist.files is None:
        return missing_files
    for package_file in dist.files:
        path = Path(dist.locate_file(package_file))
        if should_ignore_file(path, ignore_patterns):
            continue
        if not path.exists():
            missing_files.append(str(package_file))
    return missing_files


def check_package_dependencies(dist, installed_map: dict[str, str]) -> tuple[list[str], list[str]]:
    broken_deps = []
    clean_reqs_for_file = []
    if dist.requires is None:
        return broken_deps, clean_reqs_for_file
    for req_str in dist.requires:
        if "extra ==" in req_str or "extra =" in req_str:
            continue
        parts = req_str.split(";")
        base_requirement = parts[0].strip()
        dep_name = base_requirement
        for op in ["<", ">", "=", "!", "~"]:
            if op in dep_name:
                dep_name = dep_name.split(op)[0].strip()
        if not dep_name:
            continue
        if dep_name.lower() not in installed_map:
            broken_deps.append(base_requirement)
            clean_reqs_for_file.append(base_requirement)
    return broken_deps, clean_reqs_for_file


def main():
    import importlib.metadata

    args = parse_arguments()
    logger.info("Starting Termux site-packages verification scan...\n")
    distributions = list(importlib.metadata.distributions())
    installed_map = {d.metadata["Name"].lower(): d.version for d in distributions}
    unique_missing_deps = set()
    corrupted_packages_count = 0
    broken_deps_count = 0
    for dist in distributions:
        pkg_name = dist.metadata["Name"]
        pkg_version = dist.version
        origin_path = getattr(dist, "_path", "Unknown Environment Space")
        missing_files = check_package_files(dist, args.ignore)
        missing_deps, file_deps = check_package_dependencies(dist, installed_map)
        if missing_files or missing_deps:
            print(f"📦 PACKAGE: {pkg_name} ({pkg_version})")
            print(f"   Location Target: {origin_path}")
            if missing_files:
                corrupted_packages_count += 1
                print(f"   ❌ Missing Files ({len(missing_files)}):")
                for f in missing_files[:5]:
                    print(f"      - {f}")
                if len(missing_files) > 5:
                    print(f"      - ... and {len(missing_files) - 5} more files missing.")
            if missing_deps:
                broken_deps_count += 1
                print("   ⚠️  Unresolved Core Dependencies:")
                for dep in missing_deps:
                    print(f"      - Missing requirement: {dep}")
                for clean_dep in file_deps:
                    unique_missing_deps.add(clean_dep)
            print("-" * 40)
    if unique_missing_deps:
        req_file = Path("requirements.txt")
        with open(req_file, "w", encoding="utf-8") as f:
            for dep in sorted(unique_missing_deps):
                f.write(f"{dep}\n")
        logger.info(f"📝 Saved {len(unique_missing_deps)} unique main dependencies to: {req_file.resolve()}")
    logger.info("=== SCAN SUMMARY ===")
    logger.info(f"Total packages evaluated: {len(distributions)}")
    logger.info(f"Packages with missing files: {corrupted_packages_count}")
    logger.info(f"Packages with missing dependencies: {broken_deps_count}")


if __name__ == "__main__":
    raise SystemExit(main())
