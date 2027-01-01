#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a shebang rewriter that replaces Termux-specific Python interpreter lines in .py files with the portable form, processing a directory tree in parallel with a per-file converted/skipped/failed report.

## Goal

Walk a directory (default the current directory, or the first command-line argument) for Python files whose shebang points at Termux's interpreter paths, and rewrite the first line to the generic "#!/usr/bin/env python" or "#!/usr/bin/env python3" form so the scripts also run outside Termux. Termux/Android CLI; importable; parallel over a worker pool.

## Interface

- _RGLIB_SKIP_DIRS: set of heavy directory names (VCS dirs, caches, venvs, node_modules, site-packages, build/dist/target, editor dirs) skipped while scanning.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive fnmatch matcher; skips symlinks and skip_dirs; silently tolerates unreadable directories; patterns containing a slash delegate to pathlib rglob; the root itself is never returned.
- convert_shebang(path: Path) -> tuple[str, bool, str | None]: read the file as UTF-8. Content not starting with the shebang marker returns (path, False, "No shebang found"). The first line must be exactly one of the four Termux patterns: absolute interpreter paths under /data/data/com.termux/files/usr/bin for python or python3, or the env form "/data/data/com.termux/files/usr/bin/env python" or "env python3"; anything else returns (path, False, "Not a Termux shebang"). A match rewrites only line one: "python3" anywhere in the old shebang maps to "#!/usr/bin/env python3", otherwise "#!/usr/bin/env python"; the file is rewritten as UTF-8 text (newline-preserving line join) and the result is (path, True, None). Any exception returns (path, False, str(exception)). The worker never raises.
- find_py_files(directory: Path) -> list: every rglob "*.py" match below directory (note: matches are not filtered to regular files; a directory whose name matches surfaces later as a failed entry).
- main(): target directory from sys.argv[1] when given, else the current directory. A missing or non-directory target prints "Error: {target} is not a valid directory" and exits with status 1. Otherwise print "Searching for Python files in: {absolute target}"; with no matches print "No Python files found." and return. Print "Found {n} Python files", "Converting Termux shebangs...", and a 40-dash rule; distribute the files over a multiprocessing Pool of 8 processes via starmap of convert_shebang. Then a "Results:" section: per result a check-marked line "{path}" for conversions, a skip-marked line "{path} - {reason}" for the two benign skip reasons ("No shebang found", "Not a Termux shebang"), and a cross-marked line "{path} - {error}" for real failures. After a closing 40-dash rule print "Summary:" with lines "  Successfully converted: {n}", "  Skipped: {n}", "  Failed: {n}", "  Total files processed: {n}". Entry point: raise SystemExit(main()) under the main guard; summary runs end with exit status 0.

## Behavior & Invariants

- Only the first line of a file is ever modified; the rest of the content and the line count are byte-identical.
- Only the exact four Termux shebangs are rewritten; system shebangs (for example "#!/usr/bin/python3") and non-Python interpreters are left untouched and reported as skipped.
- Files are UTF-8 text; decode or IO failures count as failures with the exception text, never crashes.
- Every scanned file yields exactly one result tuple; the totals in the summary always add up to the number of found files.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: fnmatch, os, pathlib, sys, multiprocessing (Pool, imported in main).
- No argparse: the single optional positional argument comes from sys.argv directly. No third-party dependencies.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys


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


def convert_shebang(path: Path) -> tuple[str, bool, str | None]:
    try:
        content = path.read_text(encoding="utf-8")
        if not content.startswith("#!"):
            return str(path), False, "No shebang found"
        lines = content.split("\n")
        shebang = lines[0]
        termux_patterns = [
            "#!/data/data/com.termux/files/usr/bin/python",
            "#!/data/data/com.termux/files/usr/bin/python3",
            "#!/data/data/com.termux/files/usr/bin/env python",
            "#!/data/data/com.termux/files/usr/bin/env python3",
        ]
        if shebang not in termux_patterns:
            return str(path), False, "Not a Termux shebang"
        if "python3" in shebang:
            new_shebang = "#!/usr/bin/env python3"
        else:
            new_shebang = "#!/usr/bin/env python"
        lines[0] = new_shebang
        new_content = "\n".join(lines)
        path.write_text(new_content, encoding="utf-8")
        return str(path), True, None
    except Exception as e:
        return str(path), False, str(e)


def find_py_files(directory: Path) -> list:
    return list(rglob(directory, "*.py"))


def main():
    from multiprocessing import Pool

    if len(sys.argv) > 1:
        target_dir = Path(sys.argv[1])
    else:
        target_dir = Path(".")
    if not target_dir.exists() or not target_dir.is_dir():
        print(f"Error: {target_dir} is not a valid directory")
        sys.exit(1)
    print(f"Searching for Python files in: {target_dir.absolute()}")
    py_files = find_py_files(target_dir)
    if not py_files:
        print("No Python files found.")
        return
    print(f"Found {len(py_files)} Python files")
    print("Converting Termux shebangs...")
    print("-" * 40)
    with Pool(processes=8) as pool:
        results = pool.starmap(convert_shebang, [(f,) for f in py_files])
    successful = 0
    skipped = 0
    failed = 0
    print("\nResults:")
    print("-" * 40)
    for path, success, error in results:
        if success:
            successful += 1
            print(f"✅ {path}")
        elif error == "No shebang found" or error == "Not a Termux shebang":
            skipped += 1
            print(f"⏭️  {path} - {error}")
        else:
            failed += 1
            print(f"❌ {path} - {error}")
    print("-" * 40)
    print(f"\nSummary:")
    print(f"  Successfully converted: {successful}")
    print(f"  Skipped: {skipped}")
    print(f"  Failed: {failed}")
    print(f"  Total files processed: {len(py_files)}")


if __name__ == "__main__":
    raise SystemExit(main())
