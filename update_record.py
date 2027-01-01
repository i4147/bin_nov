#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement update_record.py, which regenerates the sha256 RECORD files of every .dist-info directory under the current site-packages folder.

## Goal
Run from a site-packages directory: for each sibling *.dist-info, rewrite RECORD with correct base64 sha256 hashes and sizes of the installed files, skipping missing and excluded files, and refresh RECORD's own self-hash line. Distributions are processed in parallel.

## Interface
- calculate_file_hash(path: Path) -> str: sha256 streamed in 64KiB chunks, urlsafe-base64 without padding, prefixed "sha256="; any failure logs via loguru and returns "".
- get_file_size(path: Path) -> int: st_size, or 0 on failure.
- parse_record_line(line: str) -> tuple[str, str, str]: strip, split on commas; three parts pass through, two parts yield an empty third, otherwise (first, "", "").
- should_include_file(path: Path) -> bool: False for .pyc files (by suffix or name ending) and for the names direct_url.json, INSTALLER, RECORD.
- process_dist_info(dist_info_dir: Path) -> bool: pool worker, True on success.
- main() -> None; entry calls multiprocessing.freeze_support() then raise SystemExit(main()).

Logging: loguru with all default handlers removed and a stderr sink at INFO using the format "{time:YYYY-MM-DD HH:mm:ss,SSS} - {level} - {message}".

## Behavior & Invariants
- RECORD must exist, else log an error and return False; an unreadable RECORD or a failed write returns False.
- Each non-blank line: skip the RECORD entry itself; skip excluded files; a nonexistent file logs a warning and is collected as missing; recompute the hash — when empty, keep the original line verbatim minus its trailing newline, otherwise emit "{relative_path},{new_hash},{new_size}". Original order is preserved. After all files, append "{record_relative},," (empty hash and size).
- A per-distribution warning summarizes missing files with count and comma-joined names.
- Second pass: recompute RECORD's own hash and size and rewrite its final line as "{first_field},{record_hash},{record_size}" plus a newline; a self-hash failure logs but still counts as success.
- main: cwd is the site-packages root; sorted glob of *.dist-info; when none, log a warning that the script must be run from a site-packages folder and exit 0. A Pool of 8 with imap_unordered; final stdout line "Summary: {updated} updated, {failed} failed".

## Known Issues
- The source uses print("Processing %s", record_path) style calls, which print a literal percent-s placeholder; use plain interpolated progress messages instead.

## Constraints
 Stdlib: base64, hashlib, multiprocessing, pathlib, site, sys. Third-party: loguru only. The hash format matches wheel RECORD conventions (urlsafe base64, padding stripped).
"""

from __future__ import annotations
import base64
import hashlib
import multiprocessing
from pathlib import Path
import site
import sys

from loguru import logger


logger.remove()
logger.add(sys.stderr, level="INFO", format="{time:YYYY-MM-DD HH:mm:ss,SSS} - {level} - {message}")


def calculate_file_hash(path: Path) -> str:
    sha256_hash = hashlib.sha256()
    try:
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                sha256_hash.update(chunk)
        raw_hash = sha256_hash.digest()
        b64_hash = base64.urlsafe_b64encode(raw_hash).decode("ascii").rstrip("=")
        return f"sha256={b64_hash}"
    except Exception:
        logger.exception("Error hashing {}", path)
        return ""


def get_file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except Exception:
        logger.exception("Error getting size for {}", path)
        return 0


def parse_record_line(line: str) -> tuple[str, str, str]:
    parts = line.strip().split(",")
    if len(parts) == 3:
        return parts[0], parts[1], parts[2]
    if len(parts) == 2:
        return parts[0], parts[1], ""
    return parts[0], "", ""


def should_include_file(path: Path) -> bool:
    name = path.name
    return not (path.suffix == ".pyc" or name.endswith(".pyc") or name in ("direct_url.json", "INSTALLER", "RECORD"))


def process_dist_info(dist_info_dir: Path) -> bool:
    record_path = dist_info_dir / "RECORD"
    print("Processing %s", record_path)
    if not record_path.exists():
        logger.error("RECORD not found: {}", record_path)
        return False
    try:
        with record_path.open("r", encoding="utf-8") as f:
            lines = f.readlines()
    except Exception:
        logger.exception("Failed to read {}", record_path)
        return False
    new_lines = []
    missing_files = []
    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        relative_path, _old_hash, _old_size = parse_record_line(line)
        if relative_path == "RECORD":
            continue
        full_path = dist_info_dir.parent / relative_path
        if not should_include_file(full_path):
            logger.debug("Skipping excluded file: {}", relative_path)
            continue
        if not full_path.exists():
            missing_files.append(relative_path)
            logger.warning("Missing file: {}", relative_path)
            continue
        new_hash = calculate_file_hash(full_path)
        if not new_hash:
            logger.warning("Hash failed for {}, keeping original line", relative_path)
            new_lines.append(raw_line.rstrip("\n"))
            continue
        new_size = get_file_size(full_path)
        new_lines.append(f"{relative_path},{new_hash},{new_size}")
    record_relative = str(record_path.relative_to(dist_info_dir.parent))
    new_lines.append(f"{record_relative},,")
    if missing_files:
        logger.warning("{} missing files in {}: {}", len(missing_files), dist_info_dir.name, ", ".join(missing_files))
    try:
        record_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
        print("Updated %s", record_path)
    except Exception:
        logger.exception("Failed to write {}", record_path)
        return False
    try:
        record_hash = calculate_file_hash(record_path)
        record_size = get_file_size(record_path)
        with record_path.open("r", encoding="utf-8") as f:
            final_lines = f.readlines()
        if final_lines:
            last = final_lines[-1].strip().split(",")
            if len(last) >= 1:
                final_lines[-1] = f"{last[0]},{record_hash},{record_size}\n"
        record_path.write_text("".join(final_lines), encoding="utf-8")
        logger.debug("Self-hash updated for {}", record_path)
    except Exception:
        logger.exception("Failed to update self-hash for {}", record_path)
    return True


def main() -> None:
    site_packages = Path.cwd()
    dist_info_dirs = sorted(site_packages.glob("*.dist-info"))
    if not dist_info_dirs:
        logger.warning("you should run this script from a site packages folder.")
        sys.exit(0)
    print("Found %d distribution(s)", len(dist_info_dirs))
    updated = 0
    failed = 0
    with multiprocessing.Pool(processes=8) as pool:
        for success in pool.imap_unordered(process_dist_info, dist_info_dirs):
            if success:
                updated += 1
            else:
                failed += 1
    print(f"Summary: {updated} updated, {failed} failed")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
