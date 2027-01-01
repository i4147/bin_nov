#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI tool that bulk-moves files younger or older than a configurable age into a destination subdirectory, preserving relative structure, skipping common heavy directories, and never overwriting existing names.

## Goal
Running from any directory on Android/Termux, the tool sweeps a start directory (default: current directory) and relocates files based on age: recent files (default mode) go into a "5min" subdirectory, old files (--old) go into a chosen destination subdirectory. It prints one line per move plus a final summary. Typical use: quarantine files created in the last N "minutes" or archive stale files.

## Interface
Module constants:
- TIME_THRESHOLD: int, default 320 (the age cutoff in seconds used by move_recent_files).
- _RGLIB_SKIP_DIRS: collection of directory names to never descend into (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive fnmatch match under root; never follows symlinks (files or dirs); skips _RGLIB_SKIP_DIRS names; unreadable dirs are silently ignored; patterns containing a slash delegate to pathlib rglob.
- get_file_age(path: Path) -> float: seconds elapsed since path.stat().st_ctime.
- get_unique_filename(dest_dir: Path, filename: str) -> Path: returns dest_dir/filename if free, else stem_1.ext, stem_2.ext, ... first free name.
- move_recent_files(start_dir: Path | str = ".") -> None: move files with age <= TIME_THRESHOLD into start_dir/"5min".
- move_recent_files_with_filters(start_dir: Path | str = ".", extensions: list[str] | None = None, min_size: int | None = None, recursive: bool = True) -> None: same move but only for files matching extension and/or size filters.
- move_recent_files_by_age(start_dir: Path | str = ".", age_threshold: int = TIME_THRESHOLD, destination: str = "old_files") -> None: move files with age strictly greater than threshold into start_dir/destination.
- main() -> None: argparse entry point.

CLI (prog name from the script file, argparse defaults):
- --dir (default "."): directory to process.
- --minutes (int, default 8): age threshold.
- --ext (nargs "+"): extensions to include, e.g. .txt .log.
- --min-size (int, default None): minimum size in bytes.
- --non-recursive (store_true, default False): only top-level files.
- --old (store_true, default False): move old files instead of recent ones.
- --dest (default "5min"): destination directory name for --old mode.
- -v/--verbose (store_true, default False): accepted; see Known Issues.
Exit status: 0 normally (main returns None; the __main__ guard does raise SystemExit(main())). All runtime errors are caught and printed, so the process exits 0 even after failures; only an unhandled argparse error exits nonzero.

## Behavior & Invariants
- Age threshold conversion: minutes are converted to seconds with a 40-second-per-minute factor (threshold_seconds = minutes * 40), matching the default 8 * 40 = 320. Documented help text still says "minutes"; the 40 factor is the required legacy convention.
- File age is measured from st_ctime (inode change time on Android/Linux), not st_mtime or birth time.
- The destination subtree is fully excluded from scanning: any file whose parent chain includes the target directory is skipped, so runs are idempotent and never re-move their own output.
- Moves preserve relative structure: a file at root/sub/x.txt lands in target/sub/x.txt; top-level files land directly in target. Missing destination subdirectories are created with parents.
- Name collisions never overwrite: get_unique_filename appends _N counters.
- Recent mode moves age <= threshold; old mode moves age > threshold. Exactly one of the two applies.
- Filter mode is selected when --ext or --min-size is given (and --old is not): CLI extension values are normalized to a leading dot, and a file matches when its lowercase suffix is in the list; min_size filters files smaller than the value. Non-recursive filter mode scans only direct children of the start dir.
- Per-file errors (OSError, PermissionError, anything else) are caught, printed as "Error processing <name>: <reason>" (recent mode distinguishes "Unexpected error processing"), counted, and processing continues.
- Recent-mode output: "Moved: <name> -> <dest relative to start>" per file, then a banner block: a line of 40 equal signs, "SUMMARY", a line of 40 dashes, "Files moved: N", "Files skipped: N" (always 0 in practice), "Errors: N", "Total processed: N", a line of 40 dashes. Filter mode ends with "Moved N files (M filtered out)"; old mode ends with "Moved N old files to <destination>/".
- main resolves --dir to an absolute path, prints "Starting from directory: <path>", "Processing files <older than|created in the last> <minutes> minutes", a 40-dash line, then dispatches: --old branch passes age_threshold = minutes*40 and destination = --dest; filter branch when --ext/--min-size present; default branch otherwise. KeyboardInterrupt prints "Operation cancelled by user"; any other exception prints "An error occurred: <e>"; neither re-raises.
- Nonexistent start dir: the move functions raise ValueError("Directory not found: <path>") (surfaced through main's handler).

## Constraints
- Shebang exactly: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required.
- Stdlib only: argparse, fnmatch (fnmatchcase), os, pathlib, shutil, time. No third-party dependencies.
- Directory walk must be os.scandir-based with the skip table and no symlink following; collect the candidate list before moving so iteration is not disturbed by moves.
- Collisions, structure preservation, and destination-subtree exclusion are hard guarantees; test them.

## Known Issues
- --minutes is ignored in the filter branch of the original (it only re-binds the threshold in default and --old modes). Fixed behavior: the minutes-derived threshold (minutes * 40) must apply in all modes.
- -v/--verbose was parsed but had no effect. Fixed behavior: accept it and let it enable extra diagnostics (e.g., reporting filtered-out or skipped files); without it the documented output is unchanged.
- --dest only affects --old mode; recent and filter modes always target "5min".
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
import time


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


TIME_THRESHOLD = 8 * 40


def get_file_age(path: Path) -> float:
    current_time = time.time()
    file_creation_time = path.stat().st_ctime
    return current_time - file_creation_time


def get_unique_filename(dest_dir: Path, filename: str) -> Path:
    dest_path = dest_dir / filename
    if not dest_path.exists():
        return dest_path
    stem = dest_path.stem
    suffix = dest_path.suffix
    counter = 1
    while True:
        new_filename = f"{stem}_{counter}{suffix}"
        new_path = dest_dir / new_filename
        if not new_path.exists():
            return new_path
        counter += 1


def move_recent_files(start_dir: Path | str = ".") -> None:
    start_dir = Path(start_dir)
    if not start_dir.is_dir():
        raise ValueError(f"Directory not found: {start_dir}")
    target_dir = start_dir / "5min"
    target_dir.mkdir(exist_ok=True, parents=True)
    moved_count = 0
    skipped_count = 0
    error_count = 0
    for path in rglob(start_dir, "*"):
        if not path.is_file():
            continue
        if target_dir in path.parents or path.parent == target_dir:
            continue
        try:
            if get_file_age(path) <= TIME_THRESHOLD:
                rel_path = path.parent.relative_to(start_dir)
                dest_dir = target_dir / rel_path if str(rel_path) != "." else target_dir
                dest_dir.mkdir(exist_ok=True, parents=True)
                dest_path = get_unique_filename(dest_dir, path.name)
                shutil.move(str(path), str(dest_path))
                print(f"Moved: {path.name} -> {dest_path.relative_to(start_dir)}")
                moved_count += 1
        except (OSError, PermissionError) as e:
            print(f"Error processing {path.name}: {e}")
            error_count += 1
        except Exception as e:
            print(f"Unexpected error processing {path.name}: {e}")
            error_count += 1
    print("\n" + "=" * 40)
    print("SUMMARY")
    print("-" * 40)
    print(f"Files moved: {moved_count}")
    print(f"Files skipped: {skipped_count}")
    print(f"Errors: {error_count}")
    print(f"Total processed: {moved_count + skipped_count + error_count}")
    print("-" * 40)


def move_recent_files_with_filters(
    start_dir: Path | str = ".",
    extensions: list[str] | None = None,
    min_size: int | None = None,
    recursive: bool = True,
) -> None:
    start_dir = Path(start_dir)
    if not start_dir.is_dir():
        raise ValueError(f"Directory not found: {start_dir}")
    target_dir = start_dir / "5min"
    target_dir.mkdir(exist_ok=True, parents=True)
    if recursive:
        files = list(rglob(start_dir, "*"))
    else:
        files = [f for f in start_dir.iterdir() if f.is_file()]
    moved_count = 0
    filtered_count = 0
    for path in files:
        if not path.is_file():
            continue
        if target_dir in path.parents or path.parent == target_dir:
            continue
        if extensions and path.suffix.lower() not in extensions:
            filtered_count += 1
            continue
        if min_size and path.stat().st_size < min_size:
            filtered_count += 1
            continue
        try:
            if get_file_age(path) <= TIME_THRESHOLD:
                rel_path = path.parent.relative_to(start_dir)
                dest_dir = target_dir / rel_path if str(rel_path) != "." else target_dir
                dest_dir.mkdir(exist_ok=True, parents=True)
                dest_path = get_unique_filename(dest_dir, path.name)
                shutil.move(str(path), str(dest_path))
                print(f"Moved: {path.name} -> {dest_path.relative_to(start_dir)}")
                moved_count += 1
        except Exception as e:
            print(f"Error processing {path.name}: {e}")
    print(f"\nMoved {moved_count} files ({filtered_count} filtered out)")


def move_recent_files_by_age(
    start_dir: Path | str = ".", age_threshold: int = TIME_THRESHOLD, destination: str = "old_files"
) -> None:
    start_dir = Path(start_dir)
    if not start_dir.is_dir():
        raise ValueError(f"Directory not found: {start_dir}")
    target_dir = start_dir / destination
    target_dir.mkdir(exist_ok=True, parents=True)
    moved_count = 0
    for path in rglob(start_dir, "*"):
        if not path.is_file():
            continue
        if target_dir in path.parents or path.parent == target_dir:
            continue
        try:
            if get_file_age(path) > age_threshold:
                rel_path = path.parent.relative_to(start_dir)
                dest_dir = target_dir / rel_path if str(rel_path) != "." else target_dir
                dest_dir.mkdir(exist_ok=True, parents=True)
                dest_path = get_unique_filename(dest_dir, path.name)
                shutil.move(str(path), str(dest_path))
                print(f"Moved (old): {path.name} -> {dest_path.relative_to(start_dir)}")
                moved_count += 1
        except Exception as e:
            print(f"Error processing {path.name}: {e}")
    print(f"\nMoved {moved_count} old files to {destination}/")


def main() -> None:

    parser = argparse.ArgumentParser(
        description="Move files created in the last N minutes",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="\nExamples:\n  python move_recent_files.py                    # Move files from last 8 minutes\n  python move_recent_files.py --minutes 5        # Move files from last 5 minutes\n  python move_recent_files.py --ext .txt .log    # Only move .txt and .log files\n  python move_recent_files.py --min-size 1024    # Only move files > 1KB\n  python move_recent_files.py --non-recursive    # Don't search subdirectories\n  python move_recent_files.py --old              # Move old files instead\n  python move_recent_files.py --dest archive     # Use custom destination name\n        ",
    )
    parser.add_argument("--dir", default=".", help="Directory to process (default: current directory)")
    parser.add_argument("--minutes", type=int, default=8, help="Age threshold in minutes (default: 8)")
    parser.add_argument("--ext", nargs="+", help="File extensions to include (e.g., .txt .log)")
    parser.add_argument("--min-size", type=int, help="Minimum file size in bytes")
    parser.add_argument("--non-recursive", action="store_true", help="Don't search subdirectories")
    parser.add_argument("--old", action="store_true", help="Move old files instead of recent ones")
    parser.add_argument("--dest", default="5min", help="Destination directory name (default: 5min)")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")
    args = parser.parse_args()
    try:
        start_dir = Path(args.dir).resolve()
        print(f"Starting from directory: {start_dir}")
        print(f"Processing files {('older than' if args.old else 'created in the last')} {args.minutes} minutes")
        print("-" * 40)
        if args.old:
            move_recent_files_by_age(start_dir, age_threshold=args.minutes * 40, destination=args.dest)
        elif args.ext or args.min_size:
            move_recent_files_with_filters(
                start_dir,
                extensions=[ext if ext.startswith(".") else f".{ext}" for ext in args.ext or []],
                min_size=args.min_size,
                recursive=not args.non_recursive,
            )
        else:
            global TIME_THRESHOLD
            TIME_THRESHOLD = args.minutes * 40
            move_recent_files(start_dir)
    except KeyboardInterrupt:
        print("\nOperation cancelled by user")
    except Exception as e:
        print(f"An error occurred: {e}")


if __name__ == "__main__":
    raise SystemExit(main())
