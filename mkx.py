#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a one-pass chmod helper that marks candidate files — shebang scripts, bin-directory entries, shared objects, and extensionless binaries — executable across the current tree.

## Goal
Walk the current directory recursively (skipping .git paths, symlinks, and heavy directories), decide which files deserve the executable bit, and add it in place using a fixed 8-worker multiprocessing pool. Plain Python 3 with no __future__ import.

## Interface
_RGLIB_SKIP_DIRS: heavy directory set matching the rglob family: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle. SUFFIXES = {".py", ".sh", ".bash", ".pl", ".rb", ".pyw", ".txt"}. BIN_DIRS = {"sbin", "bin", ".bin"}. SO_RE matches names ending in .so optionally followed by dot-separated numeric groups (libfoo.so, libfoo.so.1.2). WORKERS = 8.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir walk, skip symlinks and skip dirs, fnmatchcase name matching, slash-containing patterns delegate to Path.rglob; identical contract to the other rglib-family scripts.
- has_shebang(p) -> bool: the first two bytes are the pair "#!"; OSError returns False.
- is_binary(p) -> bool: a NUL byte appears within the first 8192 bytes; OSError returns False.
- is_executable(p) -> bool: the owner execute bit (mode and 0o100) is set; OSError returns False.
- chmod_x(p) -> bool: chmod to the existing mode with all three execute bits OR-ed in; True on success, False on OSError.
- should_execute(p) -> bool: True when the file has a shebang, or its parent directory name is in BIN_DIRS, or its name matches SO_RE, or it has no suffix and is_binary(p) holds; otherwise False.
- process(path_str) -> (path_str, changed, error): a non-file, an already-executable file, a non-candidate, or a non-POSIX OS yields (path, False, None); a successful chmod yields (path, True, None); a chmod failure yields (path, False, "chmod failed"); unexpected exceptions yield (path, False, str(e)).
- main() -> int. Entry: raise SystemExit(main()).

## Behavior & Invariants
- Discovery: rglob(cwd, "*"), dropping any path with .git among its parts, any symlink, and the script itself (resolved-path comparison, tolerating OSError); files only.
- With no files: print "No files found." and return 0.
- Pool of WORKERS with apply_async per file; results are collected in submission order. Errors print "ERROR {path}: {err}"; changes print "[+] Made executable: {path}". Summary "Done. changed={n} errors={n}" plus, on non-POSIX systems, a note that executable bits were not applied. Return 1 when any errors occurred, otherwise 0.

## Known Issues
SUFFIXES is declared but never consulted: candidate selection does not filter by extension, so a shebang alone qualifies any file. Keep the implemented rule; the constant remains only for compatibility with the merged originals.

## Constraints
; no from __future__ import; stdlib only: fnmatch, os, pathlib, re, multiprocessing (imported inside main).
"""

from fnmatch import fnmatchcase
import os
from pathlib import Path
import re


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


SUFFIXES = {".py", ".sh", ".bash", ".pl", ".rb", ".pyw", ".txt"}
BIN_DIRS = {"sbin", "bin", ".bin"}
SO_RE = re.compile(r".*\.so(?:\.\d+)*$")
WORKERS = 8


def has_shebang(p):
    try:
        with p.open("rb") as f:
            return f.read(2) == b"#!"
    except OSError:
        return False


def is_binary(p):
    try:
        with p.open("rb") as f:
            return b"\x00" in f.read(8192)
    except OSError:
        return False


def is_executable(p):
    try:
        return bool(p.stat().st_mode & 0o100)
    except OSError:
        return False


def chmod_x(p):
    try:
        p.chmod(p.stat().st_mode | 0o111)
        return True
    except OSError:
        return False


def should_execute(p):

    if has_shebang(p):
        return True

    if p.parent.name in BIN_DIRS:
        return True
    if SO_RE.match(p.name):
        return True
    if not p.suffix and is_binary(p):
        return True
    return False


def process(path_str):
    p = Path(path_str)
    try:
        if not p.is_file():
            return path_str, False, None
        if is_executable(p):
            return path_str, False, None
        if not should_execute(p):
            return path_str, False, None
        if os.name != "posix":
            return path_str, False, None
        if chmod_x(p):
            return path_str, True, None
        return path_str, False, "chmod failed"
    except Exception as e:
        return path_str, False, str(e)


def main():
    import multiprocessing as mp

    root = Path.cwd()
    self_path = Path(__file__).resolve()

    files = []
    for p in rglob(root, "*"):
        if ".git" in p.parts:
            continue
        if p.is_symlink():
            continue
        try:
            if p.resolve() == self_path:
                continue
        except OSError:
            pass
        if p.is_file():
            files.append(str(p))

    if not files:
        print("No files found.")
        return 0

    changed = errors = 0
    with mp.Pool(processes=WORKERS) as pool:
        results = [pool.apply_async(process, (f,)) for f in files]
        for r in results:
            path_str, did_change, err = r.get()
            if err:
                errors += 1
                print(f"ERROR {path_str}: {err}")
                continue
            if did_change:
                changed += 1
                print(f"[+] Made executable: {path_str}")

    print(f"Done. changed={changed} errors={errors}")
    if os.name != "posix":
        print("Note: non-POSIX system — executable bits not applied.")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
