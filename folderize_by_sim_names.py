#!/data/data/com.termux/files/usr/bin/env python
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
