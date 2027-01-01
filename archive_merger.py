#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI archiver that creates plain tar or gzip-compressed tar.gz archives of a folder and optionally deletes the source afterwards.

## Goal
Single-shot Termux/Android command-line tool that archives one folder next to itself. Subcommand "tar" writes an uncompressed tarball via shutil.make_archive; subcommand "tgz" writes a gzip-compressed tarball via tarfile and, by default, deletes the folder's contents with a multiprocessing pool. Exit code 0 on success, 1 on validation failure, unknown mode, or archive failure.

## Interface
argparse description "Archive creation and cleanup tool"; prog is the script name; two required subcommands stored in dest "mode".
- tar FOLDER [-o/--output PATH] [-c/--cleanup]
  - FOLDER positional, type Path, help "Folder to archive".
  - -o/--output: type Path, default None, help "Output archive path"; the value is the base name handed to shutil.make_archive, which appends the ".tar" suffix itself.
  - -c/--cleanup: store_true, default False, help "Remove folder after compression".
- tgz FOLDER [-n/--no-cleanup]
  - FOLDER positional, type Path; -n/--no-cleanup: store_true, help "Keep original files"; when the flag is absent the folder's contents are removed, using dh.MAX_WORKERS workers.
Public functions:
- compress_tar(folder: Path, output: Path | None = None, cleanup: bool = False) -> bool
- compress_tgz_parallel(folder: Path, num_workers: int = 8, cleanup: bool = True) -> bool
- _remove_item(path: Path) -> None
- _remove_items_fast(items: list[Path], num_workers: int) -> None
- main() -> int

## Behavior & Invariants
- main validates first: the folder must exist (else print "Error: Folder '{folder}' not found." and return 1) and be a directory (else print "Error: '{folder}' is not a directory." and return 1). tar calls compress_tar(folder, output, cleanup); tgz calls compress_tgz_parallel(folder, MAX_WORKERS, not no_cleanup); any other mode returns 1. The boolean result maps to exit code 0 or 1.
- compress_tar: default archive path is folder.parent / folder.name + ".tar". Build with root_dir = folder.parent and base_dir = folder.name, so the folder itself is the archive's top-level entry. With cleanup: rmtree the folder if it is still a directory, then always print "Cleaned up: {folder}". Any exception prints "Error compressing: {e}" and returns False; otherwise True.
- compress_tgz_parallel: resolve the folder; archive_path = folder.parent / folder.name + ".tar.gz"; print "Creating archive: {archive_path}"; open in gzip write mode and add the folder with arcname equal to its name. With cleanup: print "Removing original files...", delete every direct child of the folder in parallel (a child whose resolved path equals the archive path is never deleted), then print "Cleanup complete.". The folder itself survives; only its contents go. Any exception prints "Error: {e}" and returns False.
- Parallel deletion: multiprocessing Pool of num_workers processes, one apply_async per item, then get() every result so worker exceptions propagate to the caller. Each item: rmtree if it is a directory and not a symlink, otherwise unlink; an empty list is a no-op. All messages go to stdout via print; no logging framework.

## Known Issues
In the original, the tar subcommand's default output already ended in ".tar" before make_archive appended its own suffix, producing NAME.tar.tar. The corrected default must yield exactly folder.parent / folder.name + ".tar": derive the base name without an extension and let make_archive add the suffix.

## Constraints
- stdlib only, plus dh.MAX_WORKERS (int constant giving a sensible worker count for the cleanup pool). Deferred imports allowed inside functions: tarfile in compress_tgz_parallel, multiprocessing in _remove_items_fast.
- ; from __future__ import annotations; pathlib for all path handling; entry guard raising SystemExit(main()).
"""

from __future__ import annotations
import argparse
from pathlib import Path
import shutil

from dh import MAX_WORKERS


def compress_tar(folder: Path, output: Path | None = None, cleanup: bool = False) -> bool:

    try:
        if output is None:
            output = folder.parent / f"{folder.name}.tar"
        shutil.make_archive(str(output), "tar", folder.parent, folder.name)
        if cleanup:
            if folder.is_dir():
                shutil.rmtree(folder)
            print(f"Cleaned up: {folder}")
        return True
    except Exception as e:
        print(f"Error compressing: {e}")
        return False


def compress_tgz_parallel(folder: Path, num_workers: int = 8, cleanup: bool = True) -> bool:

    import tarfile

    try:
        folder = folder.resolve()
        archive_name = f"{folder.name}.tar.gz"
        archive_path = folder.parent / archive_name
        print(f"Creating archive: {archive_path}")
        with tarfile.open(archive_path, "w:gz") as tar:
            tar.add(folder, arcname=folder.name)
        if cleanup:
            print("Removing original files...")
            items = [item for item in folder.iterdir() if item.resolve() != archive_path]
            _remove_items_fast(items, num_workers)
            print("Cleanup complete.")
        return True
    except Exception as e:
        print(f"Error: {e}")
        return False


def _remove_item(path: Path) -> None:

    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()


def _remove_items_fast(items: list[Path], num_workers: int) -> None:

    import multiprocessing as mp

    if not items:
        return
    with mp.Pool(processes=num_workers) as pool:
        results = [pool.apply_async(_remove_item, (item,)) for item in items]
        for result in results:
            result.get()


def main() -> int:

    parser = argparse.ArgumentParser(description="Archive creation and cleanup tool")
    subparsers = parser.add_subparsers(dest="mode", required=True)
    tar_parser = subparsers.add_parser("tar", help="Create TAR archive and optionally remove folder")
    tar_parser.add_argument("folder", type=Path, help="Folder to archive")
    tar_parser.add_argument("-o", "--output", type=Path, default=None, help="Output archive path")
    tar_parser.add_argument(
        "-c", "--cleanup", action="store_true", default=False, help="Remove folder after compression"
    )
    tgz_parser = subparsers.add_parser("tgz", help="Create TAR.GZ archive and cleanup contents")
    tgz_parser.add_argument("folder", type=Path, help="Folder to archive")
    tgz_parser.add_argument("-n", "--no-cleanup", action="store_true", help="Keep original files")
    args = parser.parse_args()
    folder = Path(args.folder)
    if not folder.exists():
        print(f"Error: Folder '{folder}' not found.")
        return 1
    if not folder.is_dir():
        print(f"Error: '{folder}' is not a directory.")
        return 1
    if args.mode == "tar":
        success = compress_tar(folder, args.output, args.cleanup)
    elif args.mode == "tgz":
        success = compress_tgz_parallel(folder, MAX_WORKERS, not args.no_cleanup)
    else:
        return 1
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
