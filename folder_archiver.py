#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement folder_archiver.py, a Termux CLI that archives folders with the shutil archive formats and optionally deletes the sources.

## Goal
The create subcommand packs each given folder as tar, tar.gz, tar.bz2, tar.xz, or zip, naming the archive after the folder (or an explicit output path for a single folder), optionally removing the folder afterwards, with a dry-run preview mode.

## Interface
Constant: FORMAT_SUFFIX maps tar to .tar, gztar to .tar.gz, bztar to .tar.bz2, xztar to .tar.xz, zip to .zip.
- create_archive(folder: Path, fmt: str, output: Path | None, cleanup: bool, dry_run: bool) -> Path
- build_parser() -> argparse.ArgumentParser: description "Archive creation and cleanup tool.", epilog example using %(prog)s; required subcommand create with positionals folders (nargs="+", type Path); -f/--format (choices sorted(FORMAT_SUFFIX), default "tar"); -o/--output (type Path, default None); -c/--cleanup (store_true); -n/--dry-run (store_true).
- main(argv: Sequence[str] | None = None) -> int; entry under the main guard via raise SystemExit(main()).

## Behavior & Invariants
- Default archive path: the folder's parent plus the folder name plus the format's suffix; --output overrides it (and only then requires exactly one folder, else print "Error: --output requires exactly one folder." to stderr and exit 2).
- Dry run prints "Would create <archive> from <folder>" plus " and delete the folder" when cleanup is set, and returns the archive path without touching anything.
- Real run: strip a trailing .tar.gz, .tar.bz2, or .tar.xz from the archive path to get the make_archive base name (otherwise use the path with its suffix removed); call shutil.make_archive(base_name, fmt, root_dir=folder.parent, base_dir=folder.name); print "Created: <made>"; with cleanup, shutil.rmtree(folder) and print "Removed: <folder>"; return Path(made).
- Non-directory folders print "Error: not a directory: <folder>" to stderr and count as failures; OSError during archiving prints "Error archiving <folder>: <reason>" and counts as a failure. Exit 1 when any folder failed, else 0.

## Constraints
Termux shebang; from __future__ import annotations; stdlib only (argparse, collections.abc.Sequence, pathlib, shutil, sys, typing).
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from pathlib import Path
import shutil
import sys
from typing import TYPE_CHECKING


FORMAT_SUFFIX: dict[str, str] = {
    "tar": ".tar",
    "gztar": ".tar.gz",
    "bztar": ".tar.bz2",
    "xztar": ".tar.xz",
    "zip": ".zip",
}


def create_archive(folder: Path, fmt: str, output: Path | None, cleanup: bool, dry_run: bool) -> Path:

    archive: Path = output or folder.parent / f"{folder.name}{FORMAT_SUFFIX[fmt]}"
    if dry_run:
        print(f"Would create {archive} from {folder}" + (" and delete the folder" if cleanup else ""))
        return archive
    base_name: str = str(archive)
    for suffix in (".tar.gz", ".tar.bz2", ".tar.xz"):
        if base_name.endswith(suffix):
            base_name = base_name[: -len(suffix)]
            break
    else:
        base_name = str(archive.with_suffix(""))
    made: str = shutil.make_archive(base_name, fmt, root_dir=folder.parent, base_dir=folder.name)
    print(f"Created: {made}")
    if cleanup:
        shutil.rmtree(folder)
        print(f"Removed: {folder}")
    return Path(made)


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(
        description="Archive creation and cleanup tool.", epilog="Example: %(prog)s create myfolder -f gztar --cleanup"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create", help="Archive a folder")
    create.add_argument("folders", nargs="+", type=Path, help="Folder(s) to archive")
    create.add_argument(
        "-f", "--format", choices=sorted(FORMAT_SUFFIX), default="tar", help="Archive format (default: tar)"
    )
    create.add_argument("-o", "--output", type=Path, default=None, help="Output archive path (single folder only)")
    create.add_argument(
        "-c", "--cleanup", action="store_true", help="Delete each folder after archiving (default: keep)"
    )
    create.add_argument("-n", "--dry-run", action="store_true", help="Only show what would happen")
    return parser


def main(argv: Sequence[str] | None = None) -> int:

    args: argparse.Namespace = build_parser().parse_args(argv)
    if args.output is not None and len(args.folders) != 1:
        print("Error: --output requires exactly one folder.", file=sys.stderr)
        return 2
    failed: int = 0
    for folder in args.folders:
        if not folder.is_dir():
            print(f"Error: not a directory: {folder}", file=sys.stderr)
            failed += 1
            continue
        try:
            create_archive(folder, args.format, args.output, args.cleanup, args.dry_run)
        except OSError as exc:
            print(f"Error archiving {folder}: {exc}", file=sys.stderr)
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
