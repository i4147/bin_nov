#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement check_path_dups.py, a CLI that finds name collisions among executables across every directory listed in PATH by hashing file contents.

## Goal
Enumerate the files in each PATH directory, hash each with sha256, group by file name, and print every name that exists in more than one PATH directory so duplicates can be pruned.

## Interface
- CHUNK_SIZE = 1024 * 1024 (module constant, streaming hash chunk size).
- get_sha256(path: str | Path) -> str: hex digest, or empty string for missing, empty, or unreadable files.
- get_path_dirs() -> list[Path]: existing directories from the PATH environment variable.
- get_executables_in_dir(d: Path) -> list[Path]: file entries of d excluding the name .gitignore.
- main() -> None: driver.
Script entry: run main() and exit with its return.

## Behavior and Invariants
- get_sha256 hashes in 1 MiB chunks; OSError yields the empty string. The walrus-guarded existence and size check treats a zero-byte file as empty result too.
- get_path_dirs splits the PATH value on the platform path separator, drops empty entries and the hardcoded nvim mason bin directory /data/data/com.termux/files/home/.local/share/nvim/mason/bin, expands each entry with expanduser, and keeps only existing paths.
- get_executables_in_dir tolerates PermissionError by printing Permission denied: <dir> and returning an empty list.
- main keeps only directory entries from get_path_dirs, indexes every collected file by its name storing (path, hash) pairs; per-file PermissionError prints Permission denied: <file> and other exceptions print Error processing <file>: <reason>, both non-fatal.
- No names with multiple entries: print No duplicates found. and return. Otherwise, for each duplicate name in sorted order print the name via dh.cprint, then for each occurrence sorted by full path print two lines: the name in <grandparent dir>/<parent dir> form and the full path.

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib: collections, hashlib, os, pathlib. External: dh.cprint (colored print). Keep the constant name and four-function split.

## Known Issues
The source split PATH on the slash character instead of the OS path separator, yielding path fragments rather than directories; the specified behavior splits on os.pathsep.
"""

from __future__ import annotations
from collections import defaultdict
from hashlib import sha256
import os
from pathlib import Path

from dh import cprint


CHUNK_SIZE = 1024 * 1024


def get_sha256(path: str | Path) -> str:

    path = Path(path)
    if not path.exists() or not (size := path.stat().st_size):
        return ""
    h = sha256()
    try:
        with path.open("rb") as f:
            while chunk := f.read(CHUNK_SIZE):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def get_path_dirs() -> list[Path]:
    path_env = os.environ.get("PATH", "").split("/")
    masonbin = "/data/data/com.termux/files/home/.local/share/nvim/mason/bin"
    found = [Path(p).expanduser() for p in path_env if p and p != masonbin]
    return [p for p in found if p.exists()]


def get_executables_in_dir(d: Path) -> list[Path]:
    try:
        return [f for f in d.iterdir() if f.is_file() and f.name != ".gitignore"]
    except PermissionError:
        print(f"Permission denied: {d}")
        return []


def main() -> None:
    dirs = [d for d in get_path_dirs() if d.is_dir()]
    executables: defaultdict[str, list[tuple[Path, str]]] = defaultdict(list)
    for d in dirs:
        for f in get_executables_in_dir(d):
            try:
                hash_ = get_sha256(f)
                executables[f.name].append((f, hash_))
            except PermissionError:
                print(f"Permission denied: {f}")
            except Exception as e:
                print(f"Error processing {f}: {e}")
    duplicates = {k: v for k, v in executables.items() if len(v) > 1}
    if not duplicates:
        print("No duplicates found.")
        return
    for name, items in sorted(duplicates.items()):
        cprint(f"Duplicate: {name}")
        for path, _ in sorted(items, key=lambda x: str(x[0])):
            print(f"  {path.name} in {path.parent.parent.name}/{path.parent.name}")
            print(f"  {path}")


if __name__ == "__main__":
    raise SystemExit(main())
