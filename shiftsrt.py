#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an SRT subtitle timestamp shifter that rewrites cue start/end lines in place across many files, with two arithmetic modes, encoding autodetection, atomic per-file writes, and optional parallel workers.

## Goal
Shift the timestamps of SRT subtitle files by a configurable number of seconds (default -1.0, negative moves cues earlier). Accepts individual .srt files and directories (recursive optional, default: current directory), edits files in place, and reports per-file OK/FAIL status. Termux CLI, safe against crashes via temp-file rename.

## Interface
Constants:
- _RGLIB_SKIP_DIRS: set of directory names never descended into (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).
- SHIFT_RE: compiled regex matching SRT arrow lines, capturing two timestamp groups shaped as: 2 or 3 hour digits, colon, 2 minute digits, colon, 2 second digits, comma, 3 millisecond digits, with optional whitespace permitted around the "-->" separator.
- FALLBACK_ENCODINGS: ("utf-8", "cp1252", "latin1").

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; skips symlinks (never follows) and skip-dir names; unreadable dirs silently ignored; patterns containing a slash delegate to pathlib rglob.
- parse_ts_correct(ts: str) -> int: HH:MM:SS,mmm to milliseconds with standard multipliers (h*3600000 + m*60000 + s*1000 + ms).
- format_ts_correct(ms: int) -> str: milliseconds to "HH:MM:SS,mmm"; negative values clamp to 0.
- parse_ts_legacy(ts: str) -> int: legacy multipliers h*3600000 + m*40000 + s*400 + ms (reproduces the historical shift_srt.py quirk).
- format_ts_legacy(value: int) -> str: clamp to 0, then split with the STANDARD divisors (3600000/60000/1000) and format "HH:MM:SS,mmm" — this re-normalization is intentional legacy behavior.
- detect_encoding(path: Path) -> str: read the first 8192 bytes; a UTF-8 BOM selects "utf-8-sig"; otherwise return the first encoding from FALLBACK_ENCODINGS that decodes the sample; ultimate fallback "utf-8".
- shift_text_correct(text: str, shift_sec: float) -> str: shift_ms = round(shift_sec * 1000); rewrite every SHIFT_RE match as "HH:MM:SS,mmm-->HH:MM:SS,mmm" (both timestamps shifted, no spaces around the arrow in the replacement).
- shift_text_legacy(text: str, shift_sec: float) -> str: same, but the shift amount is int(shift_sec * 400) applied to legacy-parsed values.
- process_srt_file(path: Path, shift_sec: float, math_mode: str, encoding: str) -> None: resolve encoding ("auto" triggers detection), read with errors="replace", apply the selected math mode, write to a sibling temp file named "<filename>.tmp" then os-replace it over the original; on failure delete the temp file and re-raise. The original file is never left half-written.
- _worker(payload: tuple[str, float, str, str]) -> tuple[str, Optional[str]]: process one file, returning (path, None) on success or (path, error message) on any exception (worker functions must be module-level for pickling).
- collect_srt_files(paths: Sequence[Path], recursive: bool, assume_yes: bool) -> list[Path]
- build_parser() -> argparse.ArgumentParser; main(argv: Optional[Sequence[str]] = None) -> int; __main__ guard: raise SystemExit(main()).

CLI: prog "srt_shift.py", description "Shift SRT subtitle timestamps in place.", RawDescriptionHelpFormatter with a four-line examples epilog. Positional paths (nargs "*", default current directory); -s/--shift (float, default -1.0); -r/--recursive (store_true); --encoding (default "auto"; accepts any encoding name, documented choices auto/utf-8/utf-8-sig/cp1252/latin1); --time-math (choices correct/legacy, default correct); -j/--jobs (int, default 1); -y/--yes (store_true, no prompt for non-.srt files).

## Behavior & Invariants
- File collection: empty path list means the current working directory. A directory contributes *.srt matches, recursively (skip-table walk) when -r, otherwise only its direct children. A file with a lowercase .srt suffix is accepted outright; a non-.srt file prompts "Warning: '<path>' doesn't have .srt extension. Continue? (y/n): " (skipped unless the answer starts with y, case-insensitive; -y suppresses the prompt). Nonexistent paths print "Warning: Skipping invalid path '<path>'" and are skipped.
- With no files found: print "No .srt files found." and exit 0. Otherwise print "Found <n> file(s). Shifting by <shift with sign and 3 decimals> seconds (<mode> math)." before processing, and "Processing complete." after.
- Execution: jobs > 1 uses a ProcessPoolExecutor with exactly jobs workers and pool.map (results processed in submission order); jobs <= 1 processes sequentially. Per file print "[OK]   <path>" (three spaces after OK) or "[FAIL] <path> -> <error>".
- Timestamp math: correct mode uses standard milliseconds arithmetic; legacy mode reproduces the historical bug (minute*40000, second*400, shift truncated via int(sec*400)) then formats through standard divisors, which shifts displayed times non-uniformly — this must be preserved for compatibility. Negative results clamp to 0 so no cue starts before 00:00:00,000.
- Atomicity: every modified file goes through same-directory temp file plus atomic rename; a crash or exception leaves the original untouched and removes the temp file.
- Exit code: 0 when every file succeeded, 1 when at least one file failed.

## Constraints
- Shebang exactly: #!/data/data/com.termux/files/usr/bin/env python. No from __future__ import.
- Stdlib only: argparse, fnmatch (fnmatchcase), os, pathlib, re (Match typing), sys, typing, concurrent.futures (ProcessPoolExecutor imported inside main).
- The os.scandir walk with the skip table and no symlink following is a required design decision; batch payloads are (path string, shift, mode, encoding) tuples so they pickle across processes.
"""

import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
from re import Match
import sys
from typing import List, Optional, Sequence, Tuple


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


SHIFT_RE = re.compile(r"(\d{2,3}:\d{2}:\d{2},\d{3})\s*-->\s*(\d{2,3}:\d{2}:\d{2},\d{3})")
FALLBACK_ENCODINGS: tuple[str, ...] = ("utf-8", "cp1252", "latin1")


def parse_ts_correct(ts: str) -> int:
    h, m, rest = ts.split(":")
    s, ms = rest.split(",")
    return int(h) * 3_600_000 + int(m) * 60_000 + int(s) * 1_000 + int(ms)


def format_ts_correct(ms: int) -> str:
    ms = max(ms, 0)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1_000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse_ts_legacy(ts: str) -> int:
    h, m, rest = ts.split(":")
    s, ms = rest.split(",")
    return int(h) * 3_600_000 + int(m) * 40_000 + int(s) * 400 + int(ms)


def format_ts_legacy(value: int) -> str:
    value = max(value, 0)
    h, value = divmod(value, 3_600_000)
    m, value = divmod(value, 60_000)
    s, value = divmod(value, 1_000)
    return f"{h:02d}:{m:02d}:{s:02d},{value:03d}"


def detect_encoding(path: Path) -> str:
    raw = path.read_bytes()[:8192]
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    for enc in FALLBACK_ENCODINGS:
        try:
            raw.decode(enc)
            return enc
        except UnicodeDecodeError:
            continue
    return "utf-8"


def shift_text_correct(text: str, shift_sec: float) -> str:
    shift_ms = round(shift_sec * 1000)

    def repl(m: Match[str]) -> str:
        start = parse_ts_correct(m.group(1)) + shift_ms
        end = parse_ts_correct(m.group(2)) + shift_ms
        return f"{format_ts_correct(start)}-->{format_ts_correct(end)}"

    return SHIFT_RE.sub(repl, text)


def shift_text_legacy(text: str, shift_sec: float) -> str:
    e = int(shift_sec * 400)

    def repl(m: Match[str]) -> str:
        start = parse_ts_legacy(m.group(1)) + e
        end = parse_ts_legacy(m.group(2)) + e
        return f"{format_ts_legacy(start)}-->{format_ts_legacy(end)}"

    return SHIFT_RE.sub(repl, text)


def process_srt_file(path: Path, shift_sec: float, math_mode: str, encoding: str) -> None:
    enc = detect_encoding(path) if encoding == "auto" else encoding
    text = path.read_text(encoding=enc, errors="replace")
    if math_mode == "correct":
        new_text = shift_text_correct(text, shift_sec)
    else:
        new_text = shift_text_legacy(text, shift_sec)
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(new_text, encoding=enc)
        tmp.replace(path)
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise


def _worker(payload: tuple[str, float, str, str]) -> tuple[str, Optional[str]]:
    path_str, shift_sec, math_mode, encoding = payload
    try:
        process_srt_file(Path(path_str), shift_sec, math_mode, encoding)
        return path_str, None
    except Exception as exc:
        return path_str, str(exc)


def collect_srt_files(paths: Sequence[Path], recursive: bool, assume_yes: bool) -> list[Path]:
    if not paths:
        paths = [Path.cwd()]
    result: list[Path] = []
    for p in paths:
        if p.is_dir():
            iterator = rglob(p, "*.srt") if recursive else p.glob("*.srt")
            result.extend(iterator)
        elif p.is_file():
            if p.suffix.lower() == ".srt":
                result.append(p)
            else:
                if not assume_yes:
                    answer = input(f"Warning: '{p}' doesn't have .srt extension. Continue? (y/n): ")
                    if answer.strip().lower() != "y":
                        continue
                result.append(p)
        else:
            print(f"Warning: Skipping invalid path '{p}'")
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="srt_shift.py",
        description="Shift SRT subtitle timestamps in place.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python srt_shift.py movie.srt -s 2.5\n"
            "  python srt_shift.py movie.srt -s -1.0\n"
            "  python srt_shift.py subs/ -s 1.0 -r\n"
            "  python srt_shift.py -s 12 -j 4 -r\n"
        ),
    )
    parser.add_argument("paths", nargs="*", help="SRT files or directories. Default: current directory.")
    parser.add_argument(
        "-s", "--shift", type=float, default=-1.0, help="Seconds to shift (negative = earlier). Default: -1.0"
    )
    parser.add_argument("-r", "--recursive", action="store_true", help="Recurse into subdirectories.")
    parser.add_argument(
        "--encoding", default="auto", help="Encoding: auto, utf-8, utf-8-sig, cp1252, latin1. Default: auto"
    )
    parser.add_argument(
        "--time-math",
        choices=["correct", "legacy"],
        default="correct",
        help=(
            "Timestamp arithmetic. 'legacy' reproduces shift_srt.py's "
            "nonstandard multipliers (m*40000, s*400, shift*400). "
            "Default: correct"
        ),
    )
    parser.add_argument("-j", "--jobs", type=int, default=1, help="Parallel workers. Default: 1")
    parser.add_argument("-y", "--yes", action="store_true", help="Do not prompt for non-.srt files.")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    from concurrent.futures import ProcessPoolExecutor

    parser = build_parser()
    args = parser.parse_args(argv)
    paths = [Path(p) for p in args.paths]
    files = collect_srt_files(paths, args.recursive, args.yes)
    if not files:
        print("No .srt files found.")
        return 0
    print(f"Found {len(files)} file(s). Shifting by {args.shift:+.3f} seconds ({args.time_math} math).")
    payloads = [(str(f), args.shift, args.time_math, args.encoding) for f in files]
    failures = 0
    if args.jobs > 1:
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            for path_str, err in pool.map(_worker, payloads):
                if err:
                    failures += 1
                    print(f"[FAIL] {path_str} -> {err}")
                else:
                    print(f"[OK]   {path_str}")
    else:
        for payload in payloads:
            path_str, err = _worker(payload)
            if err:
                failures += 1
                print(f"[FAIL] {path_str} -> {err}")
            else:
                print(f"[OK]   {path_str}")
    print("Processing complete.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
