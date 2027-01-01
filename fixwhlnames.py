#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux command-line tool that repairs batch-renamed .whl files by reading the METADATA embedded inside each wheel and renaming files to canonical PEP 427 wheel filenames, with a dry-run default, optional backups, and an 8-worker parallel info mode.

## Goal
Given a directory of .whl files whose names were mangled by a batch rename, recover the true package name and version from each wheel's internal dist-info METADATA file, derive valid python/abi/platform tags, and rename each file to name-version-pythontag-abi-platform.whl. Runs on Termux/Android; typical use is scanning a downloads folder. Two modes: a sequential rename/dry-run mode (default) and an info-only mode that extracts and prints metadata in parallel.

## Interface
Module constants (contract): WHEEL_SUFFIX = ".whl"; METADATA_SUFFIX = ".dist-info/METADATA"; WHEEL_METADATA_SUFFIX = ".dist-info/WHEEL"; BACKUP_DIR_NAME = "whl_backup"; POOL_WORKERS = 8. Type aliases: Metadata = dict[str, str] with keys "name" and "version"; Tags = tuple[str, str, str] of (python_tag, abi_tag, platform_tag).

- extract_metadata_from_wheel(wheel_path: Path) -> Metadata | None: open the wheel as a zip, take the first entry ending in METADATA_SUFFIX, parse it as RFC 822 headers (email.parser.HeaderParser), return the Name and Version headers as a dict; None when no METADATA entry, missing Name or Version, BadZipFile, or any read error.
- extract_wheel_tags(filename: str) -> Tags | None: derive tags from the current filename. Try a strict pattern for common tags (python part like py3, py2.py3, py2, or cpNN; abi like none, abiN, or cpNNm; platform like manylinux variants, linux, win_amd64, win32, macosx variants), then a permissive pattern of three lowercase alphanumeric tag components. If neither matches but the filename contains a cp3N interpreter tag, return (cp3N, "none", "any"). Otherwise None.
- reconstruct_wheel_name(wheel_path: Path, metadata: Metadata, original_filename: str) -> str | None: combine metadata name and version with tags from extract_wheel_tags on the current filename; when tags are unavailable, read the WHEEL metadata file and if it declares Root-Is-Purelib: true, take python and abi tags from its first "Tag: python-abi-" line (empty abi becomes "none") and platform "any"; final fallback is "py3-none-any".
- _process_single_file(path: Path, dry_run: bool, backup_dir: Path | None) -> tuple[bool, str | None]: returns (renamed or would-rename flag, failed filename or None).
- fix_whl_files_by_metadata(directory: str = ".", dry_run: bool = True, backup: bool = True) -> tuple[int, list[str]]: sequential mode; returns (count renamed or would-rename, list of failed filenames).
- _extract_info_worker(wheel_path: Path) -> tuple[str, Metadata | None, str | None]: pool worker returning (old filename, metadata or None, proposed new filename or None).
- batch_fix_with_parallel(directory: str = ".") -> None: info-only mode using multiprocessing.
- _build_arg_parser() -> argparse.ArgumentParser; main() -> int (always returns 0).

CLI (prog = script name; argparse defaults): positional directory, nargs "?", default ".", directory containing .whl files; --write/-w store_true actually rename files (dry run by default); --no-backup/-b store_true skip backups (backups created by default when writing); --info-only/-i store_true only extract and print wheel info via the parallel path, never renaming. main dispatches: info_only triggers batch_fix_with_parallel(args.directory), otherwise fix_whl_files_by_metadata(directory, dry_run=not write, backup=not no_backup).

## Behavior and Invariants
- Discovery: sorted(path.glob("*" + WHEEL_SUFFIX)) in the given directory only, non-recursive. No wheels: log a warning and return (0, []) or return quietly in info mode.
- Per file in sequential mode: metadata failure records the file as failed; a reconstructed name equal to the current name skips it as already correct; dry run prints the proposed name and counts it; otherwise, if backups are enabled, copy2 the file into directory/whl_backup (created with exist_ok) before renaming, then rename within the same directory via Path.rename; rename OSError is logged and the file recorded as failed.
- Backup directory is created only when not dry-run and backup is enabled; announce its path.
- Summary always prints the total file count; dry run prints would-rename and would-skip/error counts plus a hint to rerun with the write flag; apply mode prints renamed and failed counts and lists failed filenames.
- Info-only mode: multiprocessing.Pool(processes=POOL_WORKERS), one apply_async task per file, results collected in submission order via result.get(); per-task exceptions are logged and skipped. Each result prints old name, package name, version, and proposed name; wheels without metadata print a no-metadata placeholder.
- No exception may escape to the user; every extraction error becomes a logged message and a failed entry.

## Constraints
- ; from __future__ import annotations; full type annotations.
- Stdlib only: argparse, email.parser (HeaderParser), pathlib, re, shutil, typing (Any, Final), multiprocessing, zipfile (zipfile and loguru may be imported lazily inside function bodies). Third-party: loguru for logging (brace-style warning/error/success messages).
- Keep the design: metadata-driven renaming (never trust the current filename for name/version), two-stage tag regexes plus cp3N and WHEEL-file fallbacks, sequential rename mode versus parallel Pool(8) info mode, sorted discovery, rename within the same directory.
- Entrypoint: under if __name__ == "__main__", raise SystemExit(main()).

## Known Issues
- The original docstring mentions an --apply flag, but the implemented write flag is --write/-w; --write is the contract.
- Several progress messages were emitted with print() using loguru-style brace placeholders, which print() does not interpolate (literal braces and stray arguments appeared in output). The fixed behavior: format every human-facing message before printing so actual filenames and counts appear.
"""

from __future__ import annotations
import argparse
from email.parser import HeaderParser
from pathlib import Path
import re
import shutil
from typing import Any, Final


WHEEL_SUFFIX: Final[str] = ".whl"
METADATA_SUFFIX: Final[str] = ".dist-info/METADATA"
WHEEL_METADATA_SUFFIX: Final[str] = ".dist-info/WHEEL"
BACKUP_DIR_NAME: Final[str] = "whl_backup"
POOL_WORKERS: Final[int] = 8

TAG_PATTERNS: Final[tuple[str, ...]] = (
    (
        r".*?-.*?-.*?-(py3|py2\.py3|py2|cp[0-9]+)-(none|abi[0-9]+|cp[0-9]+m?)-"
        r"(manylinux[0-9_]+|linux|win_amd64|win32|macosx[0-9_]+)\.whl$"
    ),
    (
        r".*?-.*?-.*?-([a-z0-9]+(?:[\.\-][a-z0-9]+)?)-"
        r"([a-z0-9]+(?:[\.\-][a-z0-9]+)?)-"
        r"([a-z0-9_]+(?:[\.\-][a-z0-9_]+)?)\.whl$"
    ),
)

CP3_PATTERN: Final[re.Pattern[str]] = re.compile(r"cp3[0-9]")
TAG_LINE_PATTERN: Final[re.Pattern[str]] = re.compile(r"Tag: (.*?)-(.*?)-")

Metadata = dict[str, str]
Tags = tuple[str, str, str]


def extract_metadata_from_wheel(wheel_path: Path) -> Metadata | None:
    import zipfile
    from loguru import logger

    try:
        with zipfile.ZipFile(wheel_path, "r") as zf:
            metadata_files = [f for f in zf.namelist() if f.endswith(METADATA_SUFFIX)]
            if not metadata_files:
                logger.warning("No METADATA file found in {}", wheel_path.name)
                return None
            with zf.open(metadata_files[0]) as f:
                content = f.read().decode("utf-8", errors="ignore")
            parser = HeaderParser()
            msg = parser.parsestr(content)
            name = msg.get("Name")
            version = msg.get("Version")
            if name and version:
                return {"name": name, "version": version}
            logger.warning("Could not find Name/Version in METADATA of {}", wheel_path.name)
            return None
    except zipfile.BadZipFile:
        logger.error("{} is not a valid zip file", wheel_path.name)
        return None
    except Exception as e:  # noqa: BLE001
        logger.error("Error reading {}: {}", wheel_path.name, e)
        return None


def extract_wheel_tags(filename: str) -> Tags | None:
    for pattern in TAG_PATTERNS:
        match = re.search(pattern, filename)
        if match:
            return match.group(1), match.group(2), match.group(3)
    if "cp3" in filename:
        py_match = CP3_PATTERN.search(filename)
        if py_match:
            return py_match.group(0), "none", "any"
    return None


def reconstruct_wheel_name(wheel_path: Path, metadata: Metadata, original_filename: str) -> str | None:
    import zipfile
    from loguru import logger

    name = metadata["name"]
    version = metadata["version"]
    tags = extract_wheel_tags(wheel_path.name)
    if tags:
        python_tag, abi_tag, platform_tag = tags
        return f"{name}-{version}-{python_tag}-{abi_tag}-{platform_tag}.whl"
    try:
        with zipfile.ZipFile(wheel_path, "r") as zf:
            wheel_files = [f for f in zf.namelist() if f.endswith(WHEEL_METADATA_SUFFIX)]
            if wheel_files:
                with zf.open(wheel_files[0]) as f:
                    content = f.read().decode("utf-8", errors="ignore")
                    if "Root-Is-Purelib: true" in content:
                        py_match = TAG_LINE_PATTERN.search(content)
                        if py_match:
                            python_tag = py_match.group(1)
                            abi_tag = py_match.group(2) or "none"
                            return f"{name}-{version}-{python_tag}-{abi_tag}-any.whl"
    except (zipfile.BadZipFile, KeyError, OSError) as e:
        logger.error("Error reading WHEEL metadata from {}: {}", wheel_path.name, e)
    logger.warning("Could not determine tags for {}, using generic 'py3-none-any'", wheel_path.name)
    return f"{name}-{version}-py3-none-any.whl"


def _process_single_file(path: Path, dry_run: bool, backup_dir: Path | None) -> tuple[bool, str | None]:
    from loguru import logger

    print("[{}] Processing", path.name)
    metadata = extract_metadata_from_wheel(path)
    if not metadata:
        return False, path.name
    proper_name = reconstruct_wheel_name(path, metadata, path.name)
    if not proper_name:
        return False, path.name
    if proper_name == path.name:
        print("Already has correct name: {}", path.name)
        return False, None
    if dry_run:
        print("Would rename to: {}", proper_name)
        return True, None
    if backup_dir is not None:
        backup_path = backup_dir / path.name
        shutil.copy2(path, backup_path)
        print("Backup created: {}", backup_path.name)
    try:
        new_path = path.parent / proper_name
        path.rename(new_path)
        logger.success("Renamed to: {}", proper_name)
        return True, None
    except OSError as e:
        logger.error("Error renaming {}: {}", path.name, e)
        return False, path.name


def fix_whl_files_by_metadata(directory: str = ".", dry_run: bool = True, backup: bool = True) -> tuple[int, list[str]]:
    from loguru import logger

    path = Path(directory)
    whl_files = sorted(path.glob(f"*{WHEEL_SUFFIX}"))
    if not whl_files:
        logger.warning("No .whl files found in {}", directory)
        return 0, []
    print("Found {} .whl files", len(whl_files))
    renamed_count = 0
    failed_files: list[str] = []
    backup_dir: Path | None = None
    if backup and not dry_run:
        backup_dir = path / BACKUP_DIR_NAME
        backup_dir.mkdir(exist_ok=True)
        print("Backups will be saved to: {}", backup_dir)
    for idx, path in enumerate(whl_files, 1):
        print("[{}/{}] Processing: {}", idx, len(whl_files), path.name)
        renamed, failed = _process_single_file(path, dry_run, backup_dir)
        if renamed:
            renamed_count += 1
        if failed is not None:
            failed_files.append(failed)
    print("=" * 40)
    print("SUMMARY:")
    print("Total files: {}", len(whl_files))
    if not dry_run:
        print("Successfully renamed: {}", renamed_count)
        print("Failed: {}", len(failed_files))
        if failed_files:
            print("Failed files: {}", ", ".join(failed_files))
    else:
        print("Would rename: {} files", renamed_count)
        print("Would skip/error: {}", len(failed_files))
    if dry_run and renamed_count > 0:
        print("Dry run complete. Run with --apply to apply changes.")
    return renamed_count, failed_files


def _extract_info_worker(wheel_path: Path) -> tuple[str, Metadata | None, str | None]:
    metadata = extract_metadata_from_wheel(wheel_path)
    if not metadata:
        return wheel_path.name, None, None
    proper_name = reconstruct_wheel_name(wheel_path, metadata, wheel_path.name)
    return wheel_path.name, metadata, proper_name


def batch_fix_with_parallel(directory: str = ".") -> None:
    from multiprocessing import Pool
    from loguru import logger

    path = Path(directory)
    whl_files = sorted(path.glob(f"*{WHEEL_SUFFIX}"))
    if not whl_files:
        logger.warning("No .whl files found in {}", directory)
        return
    print("Processing {} files with {} workers...", len(whl_files), POOL_WORKERS)
    results: list[tuple[str, Metadata | None, str | None]] = []
    with Pool(processes=POOL_WORKERS) as pool:
        async_results: list[Any] = [pool.apply_async(_extract_info_worker, (f,)) for f in whl_files]
        for ar in async_results:
            try:
                results.append(ar.get())
            except Exception as e:  # noqa: BLE001
                logger.error("Error processing file: {}", e)
    print("Extracted information:")
    for old_name, metadata, proper_name in results:
        if metadata is None:
            logger.warning("{} -> <no metadata>", old_name)
        else:
            print("{} -> {} {} -> {}", old_name, metadata["name"], metadata["version"], proper_name)


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=("Fix batch-renamed .whl files by reading METADATA from inside each wheel"),
        epilog=("This is the most accurate method as it extracts the real package name and version."),
    )
    parser.add_argument(
        "directory", nargs="?", default=".", help="Directory containing .whl files (default: current directory)"
    )
    parser.add_argument("--write", "-w", action="store_true", help="Actually rename files (dry run by default)")
    parser.add_argument(
        "--no-backup",
        "-b",
        default=True,
        action="store_true",
        help="Skip creating backups (backups are created by default)",
    )
    parser.add_argument("--info-only", "-i", action="store_true", help="Only show extracted info without renaming")
    return parser


def main() -> int:
    parser = _build_arg_parser()
    args = parser.parse_args()
    if args.info_only:
        print("Extracting wheel information (no renaming):")
        batch_fix_with_parallel(args.directory)
    else:
        fix_whl_files_by_metadata(directory=args.directory, dry_run=not args.write, backup=not args.no_backup)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
