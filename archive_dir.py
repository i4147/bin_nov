#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a folder archiving CLI with tar and tgz subcommands that writes an archive next to the source folder and optionally deletes the archived data.

## Goal
A Termux CLI. The tar subcommand packs a folder uncompressed; the tgz subcommand packs it gzip-compressed. Each subcommand takes a folder and writes the archive beside it (or to a given output path); --keep preserves the source, and for tgz a --cleanup-scope option controls whether the folder itself or only its contents are removed afterwards.

## Interface
argparse with prog "folder_archiver.py"; subparsers dest "command", required:
- tar: positional folder (type Path, required); -o/--output (type Path, default None); -k/--keep (store_true); -q/--quiet (store_true); handler run_tar.
- tgz: positional folder (type Path, nargs "?", default Path.cwd()); -O/--output (type Path, default None); -K/--keep (store_true); -c/--cleanup-scope (choices "contents", "folder", "none"; default "contents"); handler run_tgz.
- main(argv: Sequence[str] | None = None) -> int.

Helpers:
- positive_int(value: str) -> int: argparse type; values below 1 raise argparse.ArgumentTypeError("value must be >= 1").
- resolve_directory(path: Path) -> Path: expanduser plus resolve; FileNotFoundError("Error: Folder '<p>' not found.") when missing; NotADirectoryError("Error: '<p>' is not a directory.") otherwise.
- default_tar_output(source) -> source.parent with name plus ".tar"; default_tgz_output -> ".tar.gz".
- create_archive(source: Path, output: Path, mode: str) -> None: tarfile.open(output, mode) then tar.add(source, arcname=source.name).
- remove_path(path: Path, *, safe_symlinks: bool = False, quiet: bool = False) -> None: files are unlinked with message "Removed file:<p>"; symlinks are unlinked when safe_symlinks is set ("Removed symlink:<p>"); directories are removed with shutil.rmtree ("Removed directory:<p>"); messages are suppressed when quiet; any exception prints "Error removing '<p>':<e>" to stderr.
- _remove_path_worker(path_str: str) -> None: remove_path with safe_symlinks True and quiet True.
- cleanup_entries_parallel(entries: Sequence[Path], workers: int) -> None: a multiprocessing Pool of the given size, one apply_async per stringified entry, all results collected.
- cleanup_contents(source: Path, output: Path, workers: int) -> None: every child of source except the one whose resolved path equals the resolved archive path.
- run_tar(args) -> int; run_tgz(args) -> int; build_parser() -> argparse.ArgumentParser.

## Behavior & Invariants
- tar: prints "Creating archive:<output>" then "Archive created."; without --keep it prints "Removing original folder..." and removes the source folder itself.
- tgz: mode "w:gz"; prints "Archive created. Removing original files..."; without --keep: scope "folder" removes the folder quietly; scope "contents" removes the children in parallel using dh.MAX_WORKERS workers (the archive file itself is never a removal candidate); scope "none" does nothing; "Cleanup complete." is printed afterwards in all cases.
- Output paths are expanduser'd and resolved before use. Both handlers return 0.
- main catches any exception from the handler, prints "Error:<e>" to stderr and returns 1.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: argparse, pathlib, shutil, sys, typing (Sequence); tarfile and multiprocessing are imported inside the functions that use them. External: dh.MAX_WORKERS (an int worker count) used as the tgz contents-cleanup pool size.
"""

from __future__ import annotations
import argparse
from pathlib import Path
import shutil
import sys
from typing import Sequence

from dh import MAX_WORKERS


def positive_int(value: str) -> int:

    ivalue = int(value)
    if ivalue < 1:
        msg = "value must be >= 1"
        raise argparse.ArgumentTypeError(msg)
    return ivalue


def resolve_directory(path: Path) -> Path:
    resolved = path.expanduser().resolve()
    if not resolved.exists():
        msg = f"Error: Folder '{resolved}' not found."
        raise FileNotFoundError(msg)
    if not resolved.is_dir():
        msg = f"Error: '{resolved}' is not a directory."
        raise NotADirectoryError(msg)
    return resolved


def default_tar_output(source: Path) -> Path:
    return source.parent / f"{source.name}.tar"


def default_tgz_output(source: Path) -> Path:
    return source.parent / f"{source.name}.tar.gz"


def create_archive(source: Path, output: Path, mode: str) -> None:

    import tarfile

    with tarfile.open(output, mode) as tar:  # ty: ignore[no-matching-overload]
        tar.add(source, arcname=source.name)


def remove_path(path: Path, *, safe_symlinks: bool = False, quiet: bool = False) -> None:

    try:
        if path.is_file():
            path.unlink()
            if not quiet:
                print(f"Removed file:{path}")
        elif path.is_dir():
            if safe_symlinks and path.is_symlink():
                path.unlink()
                if not quiet:
                    print(f"Removed symlink:{path}")
            else:
                shutil.rmtree(path)
                if not quiet:
                    print(f"Removed directory:{path}")
    except Exception as e:
        print(f"Error removing '{path}':{e}", file=sys.stderr)


def _remove_path_worker(path_str: str) -> None:

    remove_path(Path(path_str), safe_symlinks=True, quiet=True)


def cleanup_entries_parallel(entries: Sequence[Path], workers: int) -> None:

    import multiprocessing as mp

    if not entries:
        return
    with mp.Pool(processes=workers) as pool:
        results = [pool.apply_async(_remove_path_worker, (str(p),)) for p in entries]
        for result in results:
            result.get()


def cleanup_contents(source: Path, output: Path, workers: int) -> None:
    output_resolved = output.resolve()
    entries = [p for p in source.iterdir() if p.resolve() != output_resolved]
    cleanup_entries_parallel(entries, workers)


def run_tar(args: argparse.Namespace) -> int:
    source = resolve_directory(args.folder)
    output = args.output or default_tar_output(source)
    output = output.expanduser().resolve()
    print(f"Creating archive:{output}")
    create_archive(source, output, "w")
    print("Archive created.")
    if not args.keep:
        print("Removing original folder...")
        remove_path(source, safe_symlinks=False, quiet=args.quiet)
    return 0


def run_tgz(args: argparse.Namespace) -> int:

    source = resolve_directory(args.folder)
    output = args.output or default_tgz_output(source)
    output = output.expanduser().resolve()
    print(f"Creating archive:{output}")
    create_archive(source, output, "w:gz")
    print("Archive created. Removing original files...")
    if not args.keep:
        if args.cleanup_scope == "folder":
            remove_path(source, safe_symlinks=False, quiet=True)
        elif args.cleanup_scope == "contents":
            cleanup_contents(source, output, MAX_WORKERS)
    print("Cleanup complete.")
    return 0


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(prog="folder_archiver.py")
    subparsers = parser.add_subparsers(dest="command", required=True)
    tar_parser = subparsers.add_parser("tar")
    tar_parser.add_argument("folder", type=Path)
    tar_parser.add_argument("-o", "--output", type=Path, default=None)
    tar_parser.add_argument("-k", "--keep", action="store_true")
    tar_parser.add_argument("-q", "--quiet", action="store_true")
    tar_parser.set_defaults(func=run_tar)
    tgz_parser = subparsers.add_parser("tgz")
    tgz_parser.add_argument("folder", type=Path, nargs="?", default=Path.cwd())
    tgz_parser.add_argument("-O", "--output", type=Path, default=None)
    tgz_parser.add_argument("-K", "--keep", action="store_true")
    tgz_parser.add_argument("-c", "--cleanup-scope", choices=("contents", "folder", "none"), default="contents")
    tgz_parser.set_defaults(func=run_tgz)
    return parser


def main(argv: Sequence[str] | None = None) -> int:

    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as e:
        print(f"Error:{e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
