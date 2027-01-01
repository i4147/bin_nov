#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a bytecode-compilation utility that compiles Python files in a directory tree to .pyc via compileall, with optional optimize level, legacy layout, and source removal.

## Goal

Walk the current directory (or given files/directories), compile every Python file to bytecode using compileall, and optionally delete the original .py sources. Intended for Termux/Android where shipping source may be undesired. Runs as a CLI script; importable.

## Interface

Module globals acting as configuration (mutated by main): REMOVE_ORIG = False (delete the .py after compiling), LEGACY_MODE = False (create a .pyc beside the source instead of cache-dir layout), OPTIMIZE_LEVEL = 0 (0, 1, or 2).

- _RGLIB_SKIP_DIRS: set of heavy directory names (VCS, caches, venvs, node_modules, site-packages, build/dist/target, editor dirs) skipped during scans.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive fnmatch matcher; skips symlinks and skip_dirs; silently tolerates unreadable directories; patterns containing a slash delegate to pathlib rglob; the root itself is never returned.
- process_file(path) -> bool | None: given a file or directory. Returns False if the path does not exist, is a symlink, or lies under any .git component. A directory recursively processes every *.py below it via rglob. A file is compiled with compileall.compile_file(path, optimize=OPTIMIZE_LEVEL, legacy=LEGACY_MODE); in legacy mode any pre-existing sibling .pyc with the same stem is removed before compiling; if REMOVE_ORIG the source file is unlinked after successful compilation; returns True. Anything else returns False.
- main() -> int: sets environment variable PYTHONPYCACHEPREFIX to "__pycache__" (redirects bytecode cache into a local __pycache__ tree) before any compilation. Parses sys.argv[1:] manually: -o/--optimize takes the next argument as an int; values outside 0-2 print "Error: Optimize level must be 0, 1, or 2 (got {n})" and return 1; non-numeric prints "Error: Invalid optimize level: {arg}" and returns 1; missing value prints "Error: -o/--optimize requires an argument (0, 1, or 2)" and returns 1. -l/--legacy enables legacy mode. -h/--help prints a usage block (options -o LEVEL, -l legacy, -h help, and files/directories positional) and returns 0. Any other token stops flag parsing, so all options must precede paths. Remaining arguments are paths: existing files are compiled directly; directories are expanded via dh.get_pyfiles into their Python files. With no arguments the current directory is expanded. An empty selection prints "No Python files found to process" and returns 0. A single file is processed inline; multiple files are dispatched through dh.mpf(process_file, files), which runs the callable over the file list in a multiprocessing pool. Returns 0 on success. Entry point: raise SystemExit(main()).

## Behavior & Invariants

- Compilation is delegated to stdlib compileall; the tool adds selection, skip rules, and cleanup only.
- Symlinks are never followed or replaced; .git content is always excluded.
- Directories passed on the command line are expanded to .py files, but process_file itself still re-guards each path (existence, symlink, .git).
- Missing files after expansion (race conditions) degrade to False, never exceptions.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: compileall, fnmatch, os, pathlib, sys. Third-party: dh exposing get_pyfiles(directory) returning the Python files below a directory (respecting common skip dirs) and mpf(func, items) running func over items in a multiprocessing pool.

## Known Issues

- process_file returns False after handling a directory even though its children were processed; callers must not treat the return value as the sole success signal for directories.
"""

from __future__ import annotations
import compileall
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys

from dh import get_pyfiles, mpf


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


REMOVE_ORIG = False
LEGACY_MODE = False
OPTIMIZE_LEVEL = 0


def process_file(path) -> bool | None:
    path = Path(path)
    if not path.exists() or path.is_symlink():
        return False
    if ".git" in path.parts:
        return False
    if path.is_dir():
        for f in rglob(path, "*.py"):
            process_file(f)
    if path.is_file():
        pyc_file = path.with_suffix(".pyc") if LEGACY_MODE else None
        if pyc_file and pyc_file.exists():
            pyc_file.unlink()
        compileall.compile_file(path, optimize=OPTIMIZE_LEVEL, legacy=LEGACY_MODE)
        if REMOVE_ORIG:
            path.unlink()
        return True
    return False


def main():
    global REMOVE_ORIG, LEGACY_MODE, OPTIMIZE_LEVEL
    os.environ["PYTHONPYCACHEPREFIX"] = "__pycache__"
    cwd = Path.cwd()
    args = sys.argv[1:]
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ("-o", "--optimize"):
            if i + 1 < len(args):
                try:
                    OPTIMIZE_LEVEL = int(args[i + 1])
                    if OPTIMIZE_LEVEL not in (0, 1, 2):
                        print(f"Error: Optimize level must be 0, 1, or 2 (got {OPTIMIZE_LEVEL})")
                        return 1
                    i += 2
                    continue
                except ValueError:
                    print(f"Error: Invalid optimize level: {args[i + 1]}")
                    return 1
            else:
                print("Error: -o/--optimize requires an argument (0, 1, or 2)")
                return 1
        elif arg in ("-l", "--legacy"):
            LEGACY_MODE = True
            i += 1
        elif arg in ("-h", "--help"):
            print("Usage: python script.py [options] [files/directories]")
            print("Options:")
            print("  -o, --optimize LEVEL  Set optimization level (0, 1, or 2, default: 0)")
            print("  -l, --legacy        Create legacy .pyc file beside original file")
            print("  -h, --help          Show this help message")
            print("  files/directories   Files or directories to process (default: current directory)")
            return 0
        else:
            break
    files = []
    if i < len(args):
        for arg in args[i:]:
            p = Path(arg)
            if p.is_file():
                files.append(p)
            elif p.is_dir():
                files.extend(get_pyfiles(p))
    else:
        files = get_pyfiles(cwd)
    if not files:
        print("No Python files found to process")
        return 0
    if len(files) == 1:
        process_file(files[0])
        return 0
    mpf(process_file, files)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
