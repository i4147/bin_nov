#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement pysearch.py, a unified Termux file-search CLI (prog merged_search.py) with seven subcommands: names, fast, find, grep, info, regex, and strings, combining filename, content, archive, and binary-string searching over Android storage trees.

## Goal
Search files and filenames under one or more roots (default: current directory), including inside common archives, with parallel workers and graceful degradation when optional libraries are missing. Inputs are patterns, name lists, directories, and globs; outputs are stdout matches and, for strings, an appended report file. Exit codes: 0 success or matches found; 1 when a required file or tool is missing, a search found nothing, or loading failed; 2 for usage errors such as a missing pattern or invalid regex; 130 on interrupt during grep.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive walk, never follows symlinks, skips heavy dirs (default _RGLIB_SKIP_DIRS), fnmatchcase name matching, slash-containing patterns delegate to Path.rglob.
- is_binary(path: Path, sample: int = 1024) -> bool: true when the first sample bytes contain a NUL byte or the file cannot be opened.
- walk_files(roots, *, hidden=False, follow_symlinks=False, skip_dirs=None (default SKIP_DIRS), max_size=None, include_globs=None, exclude_globs=None, allowed_exts=None, blocked_exts=None (default BIN_EXT_DEFAULT)) -> Iterator[Path]: resolves each root; file roots pass through the same predicate; directory roots are os.walked with skip-dir pruning and (unless hidden) dot-directory pruning; the per-file predicate requires a regular file, skips symlinks unless follow_symlinks, skips dot-named files unless hidden, enforces max_size via stat, extension allow/block lists, and include/exclude globs matched (fnmatch) against either the full path string or the file name.
- highlight(line: str, spans, enabled: bool) -> str: wraps each span in the red ANSI code with a reset after, leaving the rest untouched; disabled or empty spans return the line unchanged.
- _load_names(path: Path) -> list of (name, compiled case-insensitive regex); cmd_names, cmd_fast, cmd_find, cmd_grep, cmd_info, cmd_regex, cmd_strings (each takes argparse.Namespace and returns int); build_parser() -> argparse.ArgumentParser; main(argv: Optional[Sequence[str]] = None) -> int dispatching to args.func(args).
- Constants: TEXT_EXT_DEFAULT (.txt, .md, .log, .py, .html, .css, .js, .json, .xml, .yml, .yaml); BIN_EXT_DEFAULT (.pyc, .bak); ARCHIVE_SUFFIXES (.tar.gz, .tar.xz, .tar.bz2, .tar.zst, .tar.7z, .tar.br, .tar, .zip, .whl, .apk); SKIP_DIRS (.git, .hg, .svn, node_modules, __pycache__, .ruff_cache, .pytest_cache, .mypy_cache); ANSI constants RESET (0), CYAN (5;96), RED (91); module-level _pause_event threading event for the pause hotkey.

## CLI contract
prog "merged_search.py", description equal to the module docstring (RawDescriptionHelpFormatter), subparsers dest "command" required.
- names: positional names_file, positional directory (nargs "?", default "."), --extensions nargs "*" default sorted(TEXT_EXT_DEFAULT).
- fast: positional search_string; -c/--content; -d/--directory default "."; -o/--output default "output" (accepted, unused); --exclude append (dir name or glob, repeatable); -w/--workers int default 8; --no-pause.
- find: positional pattern; positional directories (nargs "*", default ["."]); -w/--workers int default 8.
- grep: positional pattern (nargs "?"); positional paths (nargs "*", default ["."]); -e/--regexp dest pattern_e; -i/--ignore-case; -F/--fixed-strings; -n/--line-number default True and --no-line-number store_false; -l/--files-with-matches; -c/--count; -w/--workers int default 8; --hidden; -g/--glob append (include glob); -x/--exclude append (exclude glob); -m/--max-filesize int default 10000000; --extensions nargs "*"; --no-color.
- info: positional directory (nargs "?", default "."); -t/--top int default 100; --min-count int default 2; -r/--ratio float default 0.8.
- regex: positional filename. strings: positional files (nargs "*"); -o/--output default "all_strings.txt"; -w/--workers int default 8.

## Behavior & Invariants
- names: load the names file (one name per line; missing file errors to stderr and returns 1; load errors return 1; empty list returns 0). Each name compiles to a case-insensitive matcher anchored on the uppercased initials of the first and last words followed by runs of word characters, whitespace, hyphens, and apostrophes (single-word names anchor only the first initial). Scan rglob of the root for files whose suffix is in --extensions, read as utf-8 with errors ignored (unreadable files print a notice and are skipped); a match counts only when its stripped text splits into at least two words and the first and last word initials match the target name's; results are deduplicated per name and reported grouped as "- name:" with "  - File: relative-path, Match: 'text'" lines; nothing found prints "No target names found in the specified files.".
- fast: prints a header (Root, Mode content or filename, sorted excluded dir names, sorted excluded glob patterns, a 40-dash separator) and "Files queued: N". With the keyboard library present and not --no-pause, SPACE or p pauses the sequential search ("PAUSED - press 'c' to continue...") and c resumes ("RESUMED - searching..."); without the library it prints "'keyboard' not installed. Pause disabled.". Excludes split into plain dir names (replacing SKIP_DIRS entirely when any plain name is given) and glob patterns (passed as exclude_globs); the walk runs with hidden enabled. Filename mode matches case-insensitive substring against path names; content mode scans utf-8 lines for the literal substring and reports line numbers. Workers: ProcessPoolExecutor.map with chunksize 16 when workers > 1 and more than one file, else sequential (paused between jobs). Each hit prints "[FOUND] path" or "[FOUND] path (Line: N)"; final line "Total results: N"; always returns 0. -o is accepted but ignored.
- find: walks all roots with hidden enabled and no blocked extensions; each file with an ARCHIVE_SUFFIXES ending has its entries scanned for a case-insensitive substring of the pattern (zip/whl/apk via zipfile namelist, .tar.gz and .tar via tarfile r:any, .tar.bz2 r:bz2, .tar.xz r:xz, .tar.zst via zstandard decompression into a temp tar that is deleted afterward, .tar.7z via py7zr names, .tar.br via brotli decompression into a temp tar); missing libraries simply skip those archive types and every archive error is swallowed; a name substring hit appends the file itself. Output lines are "path" for name hits and "archive:entry" for archive hits; returns 0 when anything matched else 1. Workers use chunksize 32.
- grep: missing pattern (neither positional nor -e) errors with "No pattern provided. Use positional PATTERN or -e PATTERN." and returns 2; non-fixed patterns are compiled up front (MULTILINE, plus IGNORECASE with -i) with "Invalid regex: ..." and return 2 on failure. Files come from walk_files with hidden/extension/glob/max-size options and no blocked extensions. Workers skip binary files; each text file is read as utf-8 with errors replaced; regex mode collects match spans per line; fixed-string mode finds case-adjusted substring spans (advancing past each hit); per-line read errors are swallowed. Output: -l prints only matching paths; -c prints "path:matchcount"; otherwise per match, a cyan path, optional line number, and the line with spans highlighted in red (color only when --no-color is absent and stdout is a tty). Interrupt prints "Search cancelled." to stderr and returns 130. Returns 0 when any match was found else 1. Workers use chunksize 16.
- info: iteratively scandir-walks the directory (skipping only .git directories, permission errors ignored) collecting file stems; prints the top N stems ("stem: count") whose count exceeds min-count; then prints a blank line, "=== Similar Filename Groups ===", and clusters stems whose edit distance (banded, bound of 20 percent of the longer length, early cutoff) is within bound and whose lengths fall in a fixed window of 0.8 to 1.25 times the seed length; groups with more than one member print as "Group N: a, b, c"; none prints "No similar groups found.". Always returns 0.
- regex: missing file errors to stderr and returns 1; reads utf-8 lines and prints one line consisting of the caret, a non-capturing group opening, the pipe-joined re.escape of every line, the group closing, and the dollar sign (an anchored alternation matching any listed line).
- strings: with positional files uses existing regular files from that list, otherwise all files under the current directory via rglob; none prints "No files to process." and returns 0; a missing strings binary errors "'strings' command not found in PATH." and returns 1. Workers (chunksize 4) run the external strings command on binary files only (is_binary), returning the file name and its stdout. Results are appended to -o as a blank line, a "# filename :NAME" header, then the raw strings output, with progress "[i/total] name" on stdout; returns 0.
- Parallelism rule shared by all subcommands: ProcessPoolExecutor(max_workers=workers) with pool.map and the per-subcommand chunksize when workers > 1 and there is more than one job, otherwise a plain sequential loop; results are consumed in submission order.

## Constraints
Stdlib: argparse, collections (Counter), fnmatch, os, pathlib, re, shutil, subprocess, sys, tempfile, threading, typing; tarfile, zipfile, and concurrent.futures imported lazily inside functions. Optional third parties feature-detected at import and degrading gracefully: py7zr (.tar.7z scanning), brotli (.tar.br scanning), zstandard (.tar.zst scanning), keyboard (pause hotkey). Style musts: shebang exactly #!/data/data/com.termux/files/usr/bin/env python; starts with from __future__ import annotations; module docstring documents the merged-script mapping; main guard raising SystemExit with main's value.

## Known Issues
- info's -r/--ratio is accepted but ineffective: the similarity length window is hard-coded to 0.8 to 1.25 times the seed length because a later assignment overwrites the ratio-derived bound. Keep the flag accepted; implementing the window from the ratio (lower bound 0.9 times ratio times length, fallback to the hard-coded 0.8 when it computes to zero) restores the intended behavior.
- The names matcher's first character class contains a redundant literal r alongside word characters; the effective class is word characters, whitespace, hyphen, and apostrophe.
"""

from __future__ import annotations
import argparse
from collections import Counter
import fnmatch
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from typing import Iterator, Optional, Sequence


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
            if fnmatch.fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


try:
    import py7zr
except ImportError:
    py7zr = None

try:
    import brotli
except ImportError:
    brotli = None

try:
    import zstandard
except ImportError:
    zstandard = None

try:
    import keyboard
except ImportError:
    keyboard = None

TEXT_EXT_DEFAULT: set[str] = {".txt", ".md", ".log", ".py", ".html", ".css", ".js", ".json", ".xml", ".yml", ".yaml"}
BIN_EXT_DEFAULT: set[str] = {".pyc", ".bak"}
ARCHIVE_SUFFIXES: tuple[str, ...] = (
    ".tar.gz",
    ".tar.xz",
    ".tar.bz2",
    ".tar.zst",
    ".tar.7z",
    ".tar.br",
    ".tar",
    ".zip",
    ".whl",
    ".apk",
)
SKIP_DIRS: set[str] = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "__pycache__",
    ".ruff_cache",
    ".pytest_cache",
    ".mypy_cache",
}

RESET = "\x1b[0m"
CYAN = "\x1b[5;96m"
RED = "\x1b[91m"


def is_binary(path: Path, sample: int = 1024) -> bool:
    try:
        with path.open("rb") as f:
            return b"\x00" in f.read(sample)
    except OSError:
        return True


def walk_files(
    roots: Sequence[Path],
    *,
    hidden: bool = False,
    follow_symlinks: bool = False,
    skip_dirs: Optional[set[str]] = None,
    max_size: Optional[int] = None,
    include_globs: Optional[Sequence[str]] = None,
    exclude_globs: Optional[Sequence[str]] = None,
    allowed_exts: Optional[set[str]] = None,
    blocked_exts: Optional[set[str]] = None,
) -> Iterator[Path]:
    skip = SKIP_DIRS if skip_dirs is None else skip_dirs
    blocked = BIN_EXT_DEFAULT if blocked_exts is None else blocked_exts

    def ok(p: Path) -> bool:
        try:
            if not p.is_file():
                return False
            if p.is_symlink() and not follow_symlinks:
                return False
        except OSError:
            return False
        if not hidden and p.name.startswith("."):
            return False
        if max_size is not None:
            try:
                if p.stat().st_size > max_size:
                    return False
            except OSError:
                return False
        if allowed_exts is not None and p.suffix not in allowed_exts:
            return False
        if blocked and p.suffix in blocked:
            return False
        s = str(p)
        if include_globs and not any(fnmatch.fnmatch(s, g) or fnmatch.fnmatch(p.name, g) for g in include_globs):
            return False
        if exclude_globs and any(fnmatch.fnmatch(s, g) or fnmatch.fnmatch(p.name, g) for g in exclude_globs):
            return False
        return True

    for root in roots:
        root = root.resolve()
        if root.is_file():
            if ok(root):
                yield root
            continue
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root, followlinks=follow_symlinks):
            dirnames[:] = [d for d in dirnames if d not in skip]
            if not hidden:
                dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            dp = Path(dirpath)
            for name in filenames:
                fp = dp / name
                if ok(fp):
                    yield fp


def highlight(line: str, spans: Sequence[tuple[int, int]], enabled: bool) -> str:
    if not enabled or not spans:
        return line
    parts: list[str] = []
    last = 0
    for s, e in sorted(spans):
        parts.append(line[last:s])
        parts.append(f"{RED}{line[s:e]}{RESET}")
        last = e
    parts.append(line[last:])
    return "".join(parts)


def _load_names(path: Path) -> list[tuple[str, re.Pattern[str]]]:
    out: list[tuple[str, re.Pattern[str]]] = []
    with path.open("r", encoding="utf-8") as f:
        for raw in f:
            name = raw.strip()
            if not name:
                continue
            parts = name.split()
            if len(parts) >= 2:
                a = re.escape(parts[0][0].upper())
                b = re.escape(parts[-1][0].upper())
                pat = rf"{a}[\w\s\-r']+\s+{b}[\w\s\-']+"
            else:
                pat = re.escape(name[0].upper()) + r"[\w\s\-']+"
            out.append((name, re.compile(pat, re.IGNORECASE)))
    return out


def cmd_names(args: argparse.Namespace) -> int:
    names_file = Path(args.names_file)
    root = Path(args.directory)
    if not names_file.exists():
        print(f"Error: Names file not found at {names_file}", file=sys.stderr)
        return 1
    try:
        names = _load_names(names_file)
    except Exception as e:  # noqa: BLE001
        print(f"Error loading names file: {e}", file=sys.stderr)
        return 1
    if not names:
        return 0

    exts = set(args.extensions) if args.extensions else TEXT_EXT_DEFAULT
    results: dict[str, list[dict]] = {}

    for path in rglob(root, "*"):
        if not path.is_file() or path.suffix not in exts:
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except Exception as e:  # noqa: BLE001
            print(f"Could not read file {path}: {e}")
            continue
        for orig, rx in names:
            for m in rx.finditer(content):
                text = m.group(0).strip()
                parts = text.split()
                if len(parts) < 2:
                    continue
                want = orig.split()
                if parts[0][0].upper() != want[0][0].upper():
                    continue
                if parts[-1][0].upper() != want[-1][0].upper():
                    continue
                entry = {"file": str(path.relative_to(root)), "match": text}
                bucket = results.setdefault(orig, [])
                if entry not in bucket:
                    bucket.append(entry)

    if not results:
        print("No target names found in the specified files.")
        return 0

    print(f"Found names (from {names_file}):")
    for name, items in results.items():
        print(f"\n- {name}:")
        for it in items:
            print(f"  - File: {it['file']}, Match: '{it['match']}'")
    return 0


_pause_event: Optional[threading.Event] = None


def _fast_worker(job: tuple[str, str, bool]) -> list[tuple[str, Optional[int]]]:
    path_str, query, content_mode = job
    path = Path(path_str)
    out: list[tuple[str, Optional[int]]] = []
    if content_mode:
        try:
            with path.open(encoding="utf-8", errors="ignore") as f:
                for ln, line in enumerate(f, 1):
                    if query in line:
                        out.append((str(path), ln))
        except Exception:  # noqa: BLE001
            pass
    else:
        if query.lower() in path.name.lower():
            out.append((str(path), None))
    return out


def _install_pause_hotkey() -> bool:
    if keyboard is None:
        print("'keyboard' not installed. Pause disabled.")
        return False
    global _pause_event
    _pause_event = threading.Event()
    _pause_event.set()

    def handler(ev):  # noqa: ANN001
        if ev.name in {"space", "p"} and _pause_event.is_set():
            _pause_event.clear()
            print("PAUSED - press 'c' to continue...")
        elif ev.name == "c" and not _pause_event.is_set():
            _pause_event.set()
            print("RESUMED - searching...")

    keyboard.on_press(handler)
    return True


def cmd_fast(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor

    root = Path(args.directory).resolve()
    if not args.no_pause:
        _install_pause_hotkey()

    dir_excludes = {e for e in args.exclude if not any(c in e for c in "*?[]")}
    glob_excludes = {e for e in args.exclude if any(c in e for c in "*?[]")}

    print(f"Root: {root}")
    print(f"Mode: {'content' if args.content else 'filename'}")
    print(f"Excluded dirs: {sorted(dir_excludes)}")
    print(f"Excluded patterns: {sorted(glob_excludes)}")
    print("-" * 40)

    files = list(
        walk_files([root], hidden=True, skip_dirs=(dir_excludes or SKIP_DIRS), exclude_globs=list(glob_excludes))
    )
    print(f"Files queued: {len(files)}")

    total = 0
    jobs = [(str(f), args.search_string, args.content) for f in files]

    if args.workers > 1 and len(jobs) > 1:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            for res in pool.map(_fast_worker, jobs, chunksize=16):
                for path_str, line in res:
                    if line is not None:
                        print(f"[FOUND] {path_str} (Line: {line})")
                    else:
                        print(f"[FOUND] {path_str}")
                    total += 1
    else:
        for job in jobs:
            if _pause_event is not None:
                _pause_event.wait()
            for path_str, line in _fast_worker(job):
                if line is not None:
                    print(f"[FOUND] {path_str} (Line: {line})")
                else:
                    print(f"[FOUND] {path_str}")
                total += 1

    print(f"Total results: {total}")
    return 0


def _scan_archive(archive: Path, pattern: str) -> list[tuple[str, str]]:
    import tarfile
    import zipfile

    out: list[tuple[str, str]] = []
    needle = pattern.lower()
    name = archive.name.lower()
    try:
        if archive.suffix in (".zip", ".whl", ".apk"):
            with zipfile.ZipFile(archive) as zf:
                for entry in zf.namelist():
                    if needle in entry.lower():
                        out.append((str(archive), entry))
        elif name.endswith(".tar.gz") or name.endswith(".tar"):
            with tarfile.open(archive, "r:*") as tf:
                for m in tf.getmembers():
                    if needle in m.name.lower():
                        out.append((str(archive), m.name))
        elif name.endswith(".tar.bz2"):
            with tarfile.open(archive, "r:bz2") as tf:
                for m in tf.getmembers():
                    if needle in m.name.lower():
                        out.append((str(archive), m.name))
        elif name.endswith(".tar.xz"):
            with tarfile.open(archive, "r:xz") as tf:
                for m in tf.getmembers():
                    if needle in m.name.lower():
                        out.append((str(archive), m.name))
        elif name.endswith(".tar.zst") and zstandard is not None:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".tar") as tmp:
                d = zstandard.ZstdDecompressor()
                with archive.open("rb") as f:
                    tmp.write(d.stream_reader(f).read())
                tmp_path = tmp.name
            try:
                with tarfile.open(tmp_path, "r") as tf:
                    for m in tf.getmembers():
                        if needle in m.name.lower():
                            out.append((str(archive), m.name))
            finally:
                Path(tmp_path).unlink(missing_ok=True)
        elif name.endswith(".tar.7z") and py7zr is not None:
            with py7zr.SevenZipFile(archive, "r") as sz:
                for entry in sz.getnames():
                    if needle in entry.lower():
                        out.append((str(archive), entry))
        elif name.endswith(".tar.br") and brotli is not None:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".tar") as tmp:
                tmp.write(brotli.decompress(archive.read_bytes()))
                tmp_path = tmp.name
            try:
                with tarfile.open(tmp_path, "r") as tf:
                    for m in tf.getmembers():
                        if needle in m.name.lower():
                            out.append((str(archive), m.name))
            finally:
                Path(tmp_path).unlink(missing_ok=True)
    except Exception:  # noqa: BLE001
        pass
    return out


def _find_worker(job: tuple[str, str]) -> list[tuple[str, Optional[str]]]:
    path_str, pattern = job
    p = Path(path_str)
    results: list[tuple[str, Optional[str]]] = []
    if any(p.name.endswith(s) for s in ARCHIVE_SUFFIXES):
        for arc, entry in _scan_archive(p, pattern):
            results.append((arc, entry))
    if pattern.lower() in p.name.lower():
        results.append((str(p), None))
    return results


def cmd_find(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor

    roots = [Path(d) for d in args.directories]
    files = list(walk_files(roots, hidden=True, allowed_exts=None, blocked_exts=set()))
    jobs = [(str(p), args.pattern) for p in files]
    total = 0

    def iter_results():
        if args.workers > 1 and len(jobs) > 1:
            with ProcessPoolExecutor(max_workers=args.workers) as pool:
                yield from pool.map(_find_worker, jobs, chunksize=32)
        else:
            for j in jobs:
                yield _find_worker(j)

    for res in iter_results():
        for path_str, entry in res:
            print(f"{path_str}:{entry}" if entry else path_str)
            total += 1

    return 0 if total else 1


def _grep_worker(job: tuple[str, str, bool, bool, bool]) -> tuple[str, list[tuple[int, str, list[tuple[int, int]]]]]:
    path_str, pattern, ignore_case, fixed_strings, skip_binary = job
    path = Path(path_str)
    if skip_binary and is_binary(path):
        return str(path), []

    rx: Optional[re.Pattern[str]] = None
    if not fixed_strings:
        flags = re.MULTILINE
        if ignore_case:
            flags |= re.IGNORECASE
        try:
            rx = re.compile(pattern, flags)
        except re.error:
            return str(path), []

    results: list[tuple[int, str, list[tuple[int, int]]]] = []
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            for ln, raw in enumerate(f, 1):
                line = raw.rstrip("\n\r")
                spans: list[tuple[int, int]] = []
                if rx is not None:
                    spans = [m.span() for m in rx.finditer(line)]
                else:
                    hay = line.lower() if ignore_case else line
                    needle = pattern.lower() if ignore_case else pattern
                    pos = 0
                    while needle:
                        idx = hay.find(needle, pos)
                        if idx < 0:
                            break
                        spans.append((idx, idx + len(needle)))
                        pos = idx + max(1, len(needle))
                if spans:
                    results.append((ln, line, spans))
    except Exception:  # noqa: BLE001
        pass
    return str(path), results


def cmd_grep(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor

    pattern = args.pattern_e or args.pattern
    if not pattern:
        print("No pattern provided. Use positional PATTERN or -e PATTERN.", file=sys.stderr)
        return 2

    if not args.fixed_strings:
        try:
            flags = re.MULTILINE | (re.IGNORECASE if args.ignore_case else 0)
            re.compile(pattern, flags)
        except re.error as e:
            print(f"Invalid regex: {e}", file=sys.stderr)
            return 2

    allowed = set(args.extensions) if args.extensions else None
    roots = [Path(p) for p in (args.paths or ["."])]
    files = list(
        walk_files(
            roots,
            hidden=args.hidden,
            max_size=args.max_filesize,
            include_globs=args.glob,
            exclude_globs=args.exclude,
            allowed_exts=allowed,
            blocked_exts=set(),
        )
    )
    use_color = (not args.no_color) and sys.stdout.isatty()
    jobs = [(str(p), pattern, args.ignore_case, args.fixed_strings, True) for p in files]

    def iter_results():
        if args.workers > 1 and len(jobs) > 1:
            with ProcessPoolExecutor(max_workers=args.workers) as pool:
                yield from pool.map(_grep_worker, jobs, chunksize=16)
        else:
            for j in jobs:
                yield _grep_worker(j)

    found_any = False
    try:
        for path_str, matches in iter_results():
            if not matches:
                continue
            found_any = True
            if args.files_with_matches:
                print(path_str)
            elif args.count:
                print(f"{path_str}:{len(matches)}")
            else:
                for ln, line, spans in matches:
                    shown = highlight(line, spans, use_color)
                    if args.line_number:
                        print(f"{CYAN}{path_str}{RESET}:{ln}:{shown}")
                    else:
                        print(f"{CYAN}{path_str}{RESET}:{shown}")
    except KeyboardInterrupt:
        print("\nSearch cancelled.", file=sys.stderr)
        return 130
    return 0 if found_any else 1


def _collect_stems(root: Path) -> Iterator[str]:
    stack = [root]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name != ".git":
                            stack.append(Path(entry.path))
                    elif entry.is_file(follow_symlinks=False):
                        yield Path(entry.name).stem
        except (PermissionError, OSError):
            continue


def _edit_distance_bounded(a: str, b: str, bound: int) -> int:
    n, m = len(a), len(b)
    if abs(n - m) > bound:
        return bound + 1
    if n < m:
        a, b = b, a
        n, m = m, n
    INF = bound + 1
    prev = [INF] * (m + 1)
    for j in range(min(m, bound) + 1):
        prev[j] = j
    for i in range(1, n + 1):
        cur = [INF] * (m + 1)
        lo = max(0, i - bound)
        hi = min(m, i + bound)
        if lo == 0 and i <= bound:
            cur[0] = i
        for j in range(max(lo, 1), hi + 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] != b[j - 1]))
        if min(cur[lo : hi + 1]) > bound:
            return bound + 1
        prev = cur
    return prev[m] if prev[m] <= bound else bound + 1


def _similar_groups(names: list[str], ratio: float = 0.8) -> list[list[str]]:
    n = len(names)
    used = [False] * n
    by_len: dict[int, list[int]] = {}
    for i, s in enumerate(names):
        by_len.setdefault(len(s), []).append(i)

    groups: list[list[str]] = []
    for i, a in enumerate(names):
        if used[i]:
            continue
        used[i] = True
        group = [a]
        la = len(a)
        lo = int(la * ratio * 0.9) or la
        lo = max(1, int(la * 0.8))
        hi = int(la * 1.25)
        cands: list[int] = []
        for L in range(lo, hi + 1):
            for j in by_len.get(L, ()):
                if not used[j]:
                    cands.append(j)
        for j in cands:
            b = names[j]
            bound = max(la, len(b)) * 2 // 10
            if _edit_distance_bounded(a, b, bound) <= bound:
                group.append(b)
                used[j] = True
        if len(group) > 1:
            groups.append(group)
    return groups


def cmd_info(args: argparse.Namespace) -> int:
    root = Path(args.directory)
    counts = Counter(_collect_stems(root))
    for stem, c in counts.most_common(args.top):
        if c > args.min_count:
            print(f"{stem}: {c}")

    print("\n=== Similar Filename Groups ===")
    groups = _similar_groups(list(counts.keys()), ratio=args.ratio)
    if not groups:
        print("No similar groups found.")
    else:
        for i, g in enumerate(groups, 1):
            print(f"Group {i}: {', '.join(g)}")
    return 0


def cmd_regex(args: argparse.Namespace) -> int:
    src = Path(args.filename)
    if not src.exists():
        print(f"File not found: {src}", file=sys.stderr)
        return 1
    with src.open(encoding="utf-8") as f:
        lines = [ln.rstrip("\n") for ln in f]
    print("^(?:{})$".format("|".join(re.escape(l) for l in lines)))
    return 0


def _strings_worker(job: tuple[str, str]) -> Optional[tuple[str, str]]:
    path_str, _ = job
    path = Path(path_str)
    if not path.exists() or not is_binary(path):
        return None
    exe = shutil.which("strings")
    if exe is None:
        return None
    try:
        out = subprocess.run([exe, str(path)], capture_output=True, text=True, check=False).stdout
    except Exception:  # noqa: BLE001
        return None
    return path.name, out


def cmd_strings(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor

    output = Path(args.output)
    if args.files:
        files = [Path(f) for f in args.files if Path(f).is_file()]
    else:
        files = [f for f in rglob(Path.cwd(), "*") if f.is_file()]

    total = len(files)
    if not total:
        print("No files to process.")
        return 0
    if shutil.which("strings") is None:
        print("'strings' command not found in PATH.", file=sys.stderr)
        return 1

    jobs = [(str(f), str(output)) for f in files]

    def iter_results():
        if args.workers > 1 and len(jobs) > 1:
            with ProcessPoolExecutor(max_workers=args.workers) as pool:
                yield from pool.map(_strings_worker, jobs, chunksize=4)
        else:
            for j in jobs:
                yield _strings_worker(j)

    with output.open("a", encoding="utf-8") as fh:
        for i, res in enumerate(iter_results(), 1):
            if res is None:
                continue
            name, text = res
            print(f"[{i}/{total}] {name}")
            fh.write(f"\n# filename :{name}\n{text}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="merged_search.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("names", help="Search person names inside files (exnames.py)")
    p.add_argument("names_file", help="File with one name per line")
    p.add_argument("directory", nargs="?", default=".", help="Root directory")
    p.add_argument("--extensions", nargs="*", default=sorted(TEXT_EXT_DEFAULT), help="File extensions to scan")
    p.set_defaults(func=cmd_names)

    p = sub.add_parser("fast", help="Fast recursive search (fdrg.py)")
    p.add_argument("search_string")
    p.add_argument("-c", "--content", action="store_true", help="Search file contents instead of names")
    p.add_argument("-d", "--directory", default=".")
    p.add_argument("-o", "--output", default="output", help="(kept for compatibility; unused)")
    p.add_argument("--exclude", action="append", default=[], help="Exclude a dir name or glob (repeatable)")
    p.add_argument("-w", "--workers", type=int, default=8)
    p.add_argument("--no-pause", action="store_true", help="Disable SPACE/p pause hotkey")
    p.set_defaults(func=cmd_fast)

    p = sub.add_parser("find", help="Search filenames incl. archives (pfind.py)")
    p.add_argument("pattern")
    p.add_argument("directories", nargs="*", default=["."])
    p.add_argument("-w", "--workers", type=int, default=8)
    p.set_defaults(func=cmd_find)

    p = sub.add_parser("grep", help="ripgrep-like content search")
    p.add_argument("pattern", nargs="?")
    p.add_argument("paths", nargs="*", default=["."])
    p.add_argument("-e", "--regexp", dest="pattern_e", help="Pattern (alternative to positional)")
    p.add_argument("-i", "--ignore-case", action="store_true")
    p.add_argument("-F", "--fixed-strings", action="store_true")
    p.add_argument("-n", "--line-number", dest="line_number", action="store_true", default=True)
    p.add_argument("--no-line-number", dest="line_number", action="store_false")
    p.add_argument("-l", "--files-with-matches", action="store_true")
    p.add_argument("-c", "--count", action="store_true")
    p.add_argument("-w", "--workers", type=int, default=8)
    p.add_argument("--hidden", action="store_true")
    p.add_argument("-g", "--glob", action="append", help="Include glob (repeatable)")
    p.add_argument("-x", "--exclude", action="append", help="Exclude glob (repeatable)")
    p.add_argument("-m", "--max-filesize", type=int, default=10_000_000)
    p.add_argument("--extensions", nargs="*", help="Only scan these extensions (e.g. .txt .md)")
    p.add_argument("--no-color", action="store_true")
    p.set_defaults(func=cmd_grep)

    p = sub.add_parser("info", help="Filename stats + similar groups (pyfinfo.py)")
    p.add_argument("directory", nargs="?", default=".")
    p.add_argument("-t", "--top", type=int, default=100)
    p.add_argument("--min-count", type=int, default=2)
    p.add_argument("-r", "--ratio", type=float, default=0.8)
    p.set_defaults(func=cmd_info)

    p = sub.add_parser("regex", help="Emit regex from filename list (pygrex.py)")
    p.add_argument("filename")
    p.set_defaults(func=cmd_regex)

    p = sub.add_parser("strings", help="Extract strings from binaries (stringr.py)")
    p.add_argument("files", nargs="*")
    p.add_argument("-o", "--output", default="all_strings.txt")
    p.add_argument("-w", "--workers", type=int, default=8)
    p.set_defaults(func=cmd_strings)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
