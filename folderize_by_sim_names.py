#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Lua file organizer that groups recursively collected .lua files into folders derived from their normalized filenames, with a dry-run by default and an explicit flag to perform the moves.

## Goal

Scan a root directory recursively for Lua files, compute a normalized group key from each filename (extension and numeric suffixes stripped, casing and punctuation collapsed), present the planned moves grouped by destination folder, and with the write flag actually move each file into its group folder under the root, never overwriting existing files. Termux/Android CLI; importable.

## Interface

- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive fnmatch matcher; skips symlinks and the standard heavy skip-dir set (_RGLIB_SKIP_DIRS: VCS dirs, caches, venvs, node_modules, site-packages, build/dist/target, editor dirs); silently tolerates unreadable directories; patterns containing a slash delegate to pathlib rglob; the root itself is never returned.
- normalize_name(path: Path) -> str: derive the group key from the file name only: strip one or more trailing ".lua" extensions (case-insensitive); strip a trailing "_digits" counter; lowercase; convert whitespace runs to single hyphens; replace any run of non-word, non-dot, non-hyphen characters with a single hyphen; collapse consecutive hyphens; strip leading and trailing hyphens, dots, and underscores. An empty result yields "ungrouped".
- unique_destination(destination: Path) -> Path: return the path unchanged when it does not exist; otherwise try "{stem}_{counter}{suffix}" for counter = 1, 2, 3, ... until a non-existing candidate is found.
- find_lua_files(root: Path, script_path: Path) -> list[Path]: all regular files matching "*.lua" below root, excluding the script file itself (compared resolved).
- main() -> None: argparse, description "Group recursively collected Lua files into named folders."; flags: --write, action store_true, help "Actually move files. Without this flag, only show planned moves."; --root, type Path, default Path("."), help "Directory to scan. Defaults to the current directory.". The root is expanduser plus resolved; the script's own resolved path is excluded from grouping. A non-directory root aborts with SystemExit message "Not a directory: {root}". Group the found files by normalized name (defaultdict of lists). With no groups print "No Lua files found." and return. Otherwise iterate groups in sorted key order: print a blank line and "[{group}]"; create destination dir root/group with mkdir(parents=True, exist_ok=True) only in write mode. For each source in sorted order the destination is unique_destination(group dir / source name); print "  {source relative to root} -> {destination relative to root}"; in write mode perform shutil.move(source, destination). In dry-run mode end with a blank line and "Dry run only. Use --apply to perform the moves." Entry point: raise SystemExit(main()) under the main guard.

## Behavior & Invariants

- Dry run is the default: without --write nothing on disk changes, and the printed plan must exactly match what a subsequent write-mode run would do (same grouping, same sorted order, same collision-suffixed destinations).
- Collision policy: when a file with the same name already exists in the destination folder, the mover picks the next free "{stem}_{n}{suffix}" name instead of overwriting.
- The script never groups or moves itself.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib only: argparse, collections (defaultdict), fnmatch, os, pathlib, re, shutil.

## Known Issues

- The dry-run trailer says "Use --apply to perform the moves" but the actual flag is --write (there is no --apply option). The correct trailer must reference --write.
"""

from __future__ import annotations
import argparse
from collections import defaultdict
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import shutil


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


def normalize_name(path: Path) -> str:
    name = path.name
    name = re.sub(r"(?:\.lua)+$", "", name, flags=re.IGNORECASE)
    name = re.sub(r"_\d+$", "", name)
    name = name.strip().lower()
    name = re.sub(r"\s+", "-", name)
    name = re.sub(r"[^\w.-]+", "-", name)
    name = re.sub(r"-+", "-", name)
    return name.strip("-._") or "ungrouped"


def unique_destination(destination: Path) -> Path:
    if not destination.exists():
        return destination
    counter = 1
    while True:
        candidate = destination.with_name(f"{destination.stem}_{counter}{destination.suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


def find_lua_files(root: Path, script_path: Path) -> list[Path]:
    files = []
    for path in rglob(root, "*.lua"):
        if not path.is_file():
            continue
        if path.resolve() == script_path.resolve():
            continue
        files.append(path)
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description="Group recursively collected Lua files into named folders.")
    parser.add_argument(
        "--write", action="store_true", help="Actually move files. Without this flag, only show planned moves."
    )
    parser.add_argument(
        "--root", type=Path, default=Path("."), help="Directory to scan. Defaults to the current directory."
    )
    args = parser.parse_args()
    root = args.root.expanduser().resolve()
    script_path = Path(__file__).resolve()
    if not root.is_dir():
        raise SystemExit(f"Not a directory: {root}")
    groups: defaultdict[str, list[Path]] = defaultdict(list)
    for path in find_lua_files(root, script_path):
        group_name = normalize_name(path)
        groups[group_name].append(path)
    if not groups:
        print("No Lua files found.")
        return
    for group_name, files in sorted(groups.items()):
        destination_dir = root / group_name
        print(f"\n[{group_name}]")
        if args.write:
            destination_dir.mkdir(parents=True, exist_ok=True)
        for source in sorted(files):
            destination = destination_dir / source.name
            destination = unique_destination(destination)
            print(f"  {source.relative_to(root)} -> {destination.relative_to(root)}")
            if args.write:
                shutil.move(str(source), str(destination))
    if not args.write:
        print("\nDry run only. Use --apply to perform the moves.")


if __name__ == "__main__":
    raise SystemExit(main())
