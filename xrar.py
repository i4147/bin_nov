#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a RAR extractor that finds .rar archives below a directory (including split multi-part sets), extracts each set into a folder next to the archive in a process pool, deletes the parts on success, and reports a size ratio per archive.

## Goal

Recursively locate RAR archives under a root directory (default the current directory, or the first command-line argument), resolve each archive's split parts, extract them with the rarfile library into a sibling folder named after the archive base, remove the archive parts after success, and print a per-archive report comparing extracted size to input size. Termux/Android CLI; importable module.

## Interface

- _RGLIB_SKIP_DIRS: set of heavy directory names (VCS, caches, venvs, node_modules, site-packages, build/dist/target, editor dirs) skipped while scanning.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive fnmatch matcher; skips symlinks and skip_dirs; silently tolerates unreadable directories; patterns containing a slash delegate to pathlib rglob; the root itself is never returned.
- find_rar_files(root: Path) -> list[Path]: all *.rar matches that are regular files. For split archives (stem containing ".part"), only the first part is kept: the text after ".part" is stripped of leading zeros (empty becomes "0") and must equal "1", otherwise the file is skipped. Single-volume archives pass through. Result is sorted.
- related_parts(rar_path: Path) -> list[Path]: all regular files in the archive's parent directory whose suffix is .rar (case-insensitive) and whose stem truncated at the first ".part" equals the archive's base stem; includes the archive itself.
- extract_one(rar_path: Path) -> tuple[Path, bool, str, int, int]: given one first-part archive path. Base name is the stem up to ".part"; output directory is parent/base. Input size is the byte total of all related parts. Import rarfile lazily (worker-process safe). Create the output directory (parents allowed, existing tolerated), open the archive with rarfile.RarFile and extractall into the output directory, then measure the output directory size with dh.gsz. Any exception returns (rar_path, False, str(exception), input_size, 0) without deleting anything. On success, unlink every related part suppressing per-file OSError, and return (rar_path, True, str(out_dir), input_size, output_size).
- main(root: str = ".") -> None: resolve the root, find archives; none prints "No .rar files found." and returns. Extract all archives in a multiprocessing Pool of cpu_count() processes via pool.map. Report: compute the widest archive name for left-aligned columns; per failed archive print "[FAIL] {name padded}   {message}"; per success print "{name padded}   {ratio:.0f}%" where ratio is input_size divided by output_size times 100 (0.0 when the output directory is empty). Entry point under the main guard: main(sys.argv[1]) when an argument is given, else main("."). No exit codes; returns normally in all cases.

## Behavior & Invariants

- For a split set, extraction happens once per set, driven by its first part; companion parts (.part2, .part3, ...) and .rNN companions are never extracted individually but are accounted in the input size and deleted together with the set on success.
- Extraction failure leaves all parts in place; success is all-or-nothing per set (parts removed only after extraction raised nothing).
- rarfile must be imported inside the worker function so multiprocessing pickling works.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: contextlib, fnmatch, os, pathlib, sys, typing, multiprocessing (imported lazily in main). Third-party: rarfile (RarFile(path) context manager with .extractall(path=...); relies on an unrar/unar binary being installed on the device), dh (gsz(directory) returning the recursive byte size of a directory tree).

## Spec Gaps

- The exact wording of the module docstring is unspecified; a one-paragraph goal plus "xrar [DIRECTORY]" usage line suffices.
"""

from __future__ import annotations
import contextlib
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Iterable

from dh import gsz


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


def find_rar_files(root: Path) -> list[Path]:

    files = [p for p in rglob(root, "*.rar") if p.is_file()]
    result: list[Path] = []
    for p in files:
        name = p.stem
        if ".part" in name:
            _, _, suffix = name.partition(".part")
            num = suffix.lstrip("0") or "0"
            if num != "1":
                continue
        result.append(p)
    return sorted(result)


def related_parts(rar_path: Path) -> list[Path]:

    base = rar_path.stem.split(".part")[0]
    parts: list[Path] = []
    for sibling in rar_path.parent.iterdir():
        if sibling.is_file() and sibling.suffix.lower() == ".rar" and sibling.stem.split(".part")[0] == base:
            parts.append(sibling)
    return parts


def extract_one(rar_path: Path) -> tuple[Path, bool, str, int, int]:

    import rarfile

    base = rar_path.stem.split(".part")[0]
    out_dir = rar_path.parent / base
    parts = related_parts(rar_path)
    input_size = sum(p.stat().st_size for p in parts)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        with rarfile.RarFile(rar_path) as rf:
            rf.extractall(path=out_dir)
        output_size = gsz(out_dir)
    except Exception as e:
        return (rar_path, False, str(e), input_size, 0)
    for f in parts:
        with contextlib.suppress(OSError):
            f.unlink()
    return (rar_path, True, str(out_dir), input_size, output_size)


def main(root: str = ".") -> None:

    import multiprocessing as mp

    root_path = Path(root).resolve()
    rar_files = find_rar_files(root_path)
    if not rar_files:
        print("No .rar files found.")
        return
    with mp.Pool(processes=mp.cpu_count()) as pool:
        results: Iterable[tuple[Path, bool, str, int, int]] = pool.map(extract_one, rar_files)
    results = list(results)
    max_len = max(len(p.name) for p, _, _, _, _ in results)
    for path, ok, msg, in_size, out_size in results:
        if not ok:
            print(f"[FAIL] {path.name:<{max_len}}   {msg}")
            continue
        ratio = (in_size / out_size * 100) if out_size > 0 else 0.0
        print(f"{path.name:<{max_len}}   {ratio:.0f}%")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".")
