#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a parallel log-file cleaner that strips terminal escape artifacts and control residues from every .log file under the current directory, choosing a line-buffered or memory-mapped strategy by file size.

## Goal

Find all .log files recursively below the current directory, remove embedded terminal escape junk (ANSI color/style codes, escape key codes, carriage-return artifacts, charset designators, shift-in/shift-out bytes) and collapse runs of multiple spaces, rewriting each file in place. Small files are handled with line reads; files above 1 MiB are handled via mmap. Processing runs in a worker pool with a per-file success/error report. Termux/Android CLI; importable.

## Interface

Constants: LOG_EXT = ".log"; MMAP_THRESHOLD = 1 MiB (1024 * 1024); NUM_WORKERS = 4; PATTERNS = ordered list of regex source strings covering: a literal escape-caret sequence, bracket style/color parameter sequences ending in m, bracket sequences ending in a digit-letter command, bracket parameter sequences generally, a caret-M literal, "(B" and "(0" charset designators, real ESC CSI sequences (ESC, bracket, optional parameters, final letter), real ESC-plus-parenthesis charset sequences, bare carriage returns, and the shift-in and shift-out control bytes. COMPILED_PATTERNS: those patterns compiled once at import, in order.

- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive fnmatch matcher; skips symlinks and the standard heavy skip-dir set (_RGLIB_SKIP_DIRS: VCS dirs, caches, venvs, node_modules, site-packages, build/dist/target, editor dirs); silently tolerates unreadable directories; patterns containing a slash delegate to pathlib rglob; the root itself is never returned.
- clean_line(line: str) -> str: apply every compiled pattern in order to the line, then replace runs of two or more spaces with a single space.
- clean_file_small(path: Path) -> tuple: read all lines as UTF-8 with errors ignored, clean each, rewrite the file with writelines; return (path, True, "small file"). Any exception returns (path, False, str(exception)).
- clean_file_large(path: Path) -> tuple: open the file read-write binary, determine size by seeking to the end; an empty file returns (path, True, "empty file") without writing. Otherwise mmap the whole file, read and decode it as UTF-8 with errors ignored, split into lines keeping line endings, clean each line, join, and write the cleaned content back with write_text (UTF-8); return (path, True, "large file (mmap)"). Any exception returns (path, False, str(exception)).
- clean_file_worker(path: Path) -> tuple: stat the file; larger than MMAP_THRESHOLD dispatches to clean_file_large, otherwise clean_file_small; a stat failure returns (path, False, str(exception)).
- main() -> None: collect rglob(cwd, "*.log") results; none prints "No .log files found." and returns. Otherwise print "Found {n} log file(s).", dispatch all files through dh.mpf(clean_file_worker, files) (the helper runs the callable over the list in a multiprocessing pool), then report: per success print a check-marked line "Cleaned: {path} ({message})", per failure print a cross-marked line "Error: {path} - {message}"; finish with a blank line, "Done. Successfully processed {ok}/{total} file(s).", and, when failures occurred, "Failed: {n} file(s).". Entry point: raise SystemExit(main()) under the main guard; the process exits 0 even when some files failed.

## Behavior & Invariants

- Cleaning is destructive and in place; decoded bytes that are not valid UTF-8 are silently dropped (errors="ignore") in both strategies.
- Line count and line endings survive cleaning (splitlines with keepends / readlines preserve them; only pattern substitutions and space collapsing alter content).
- Worker results are arbitrary-order tuples (path, success, message); every file yields exactly one result; worker functions never raise.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: fnmatch, mmap, os, pathlib, re. Third-party: dh (mpf(func, items) running func over items in a multiprocessing pool and returning the collected results).
- No argparse; scanning and reporting use print/sys only.

## Known Issues

- NUM_WORKERS is declared but never wired into dh.mpf; parallelism is governed by the helper's own defaults. Keep the constant but do not invent new plumbing for it.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import mmap
import os
from pathlib import Path
import re

from dh import mpf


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


LOG_EXT = ".log"
MMAP_THRESHOLD = 1 * 1024 * 1024
NUM_WORKERS = 4
PATTERNS = [
    r"\^\[",
    r"\[[\dA-Z;]+m",
    r"\[\d+[A-Z]",
    r"\[[\dA-Z;]+",
    r"\^M",
    r"\(B",
    r"\(0",
    r"\x1b\[[0-9;]*[A-Za-z]",
    r"\x1b\([0-9AB]",
    r"\r",
    r"\x0f",
    r"\x0e",
]
COMPILED_PATTERNS = [re.compile(pattern) for pattern in PATTERNS]


def clean_line(line: str) -> str:
    cleaned = line
    for pattern in COMPILED_PATTERNS:
        cleaned = pattern.sub("", cleaned)
    return re.sub(" {2,}", " ", cleaned)


def clean_file_small(path: Path) -> tuple:
    try:
        with path.open(encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()
        cleaned_lines = [clean_line(line) for line in lines]
        with path.open("w", encoding="utf-8") as f:
            f.writelines(cleaned_lines)
        return (path, True, "small file")
    except Exception as e:
        return (path, False, str(e))


def clean_file_large(path: Path) -> tuple:
    try:
        with path.open("r+b") as f:
            get_size = f.seek(0, 2)
            f.seek(0)
            if get_size == 0:
                return (path, True, "empty file")
            with mmap.mmap(f.fileno(), 0) as mmapped_file:
                content = mmapped_file.read().decode("utf-8", errors="ignore")
        lines = content.splitlines(keepends=True)
        cleaned_lines = [clean_line(line) for line in lines]
        cleaned_content = "".join(cleaned_lines)
        Path(path).write_text(cleaned_content, encoding="utf-8")
        return (path, True, "large file (mmap)")
    except Exception as e:
        return (path, False, str(e))


def clean_file_worker(path: Path) -> tuple:
    try:
        get_size = path.stat().st_size
        if get_size > MMAP_THRESHOLD:
            return clean_file_large(path)
        return clean_file_small(path)
    except Exception as e:
        return (path, False, str(e))


def main() -> None:
    cwd = Path.cwd()
    log_files = list(rglob(cwd, f"*{LOG_EXT}"))
    if not log_files:
        print(f"No {LOG_EXT} files found.")
        return
    print(f"Found {len(log_files)} log file(s).")
    results = mpf(clean_file_worker, log_files)
    success_count = 0
    error_count = 0
    for path, success, message in results:
        if success:
            print(f"✓ Cleaned: {path} ({message})")
            success_count += 1
        else:
            print(f"✗ Error: {path} - {message}")
            error_count += 1
    print(f"\nDone. Successfully processed {success_count}/{len(log_files)} file(s).")
    if error_count > 0:
        print(f"Failed: {error_count} file(s).")


if __name__ == "__main__":
    raise SystemExit(main())
