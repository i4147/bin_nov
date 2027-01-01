#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement minhtml.py, a Termux CLI named minhtml-all that recursively minifies HTML files in place by invoking the min-html binary with safe temp-file replacement, optional filename slugification, per-file progress with savings, dry-run/check modes, and JSON reporting.

## Goal
Walk user-supplied files, directories, and glob patterns (default: current directory recursively), pick HTML files, run min-html on each with CSS/JS minification, and replace files only when the result is smaller, reporting per-file byte savings, a summary (human or JSON), and an optional top-savers list. Runs on Android/Termux via python with a process-pool executor. Exit codes: 0 success or nothing matched; 1 when any file errored, or when --check is set and any file would change or be renamed; 2 for usage/environment failures (missing binary, bad duration).

## Interface
- Dataclasses (frozen, slots): Job(path: str, dry_run: bool, minhtml_bin: str, minhtml_args: tuple[str, ...], timeout: float, strict: bool, backup_suffix: Optional[str], fsync: bool, preserve_mtime: bool); Result(path: str, original: int, new: int, error: Optional[str], skip_reason: Optional[str], duration_ms: float); Rename(src: str, dst: str, status: str). Type aliases JobTuple and ResultTuple are the tuple forms used for process-pool pickling, with converters _job_to_tuple, _tuple_to_job, _result_to_tuple, _tuple_to_result, and pool entry _worker_entry(job_tuple) -> ResultTuple.
- DEFAULT_BASE_ARGS = ("--keep-html-and-head-opening-tags", "--preserve-brace-template-syntax", "--minify-css", "--minify-js"). ANSI color constants GREEN, RED, YELLOW, DIM, RESET (codes 32, 31, 33, 2, 0). MAX_SLUG_LEN = 200. A module-level compiled regex collapsing runs of underscores. A bytes constant listing the UTF-8 BOM followed by space, tab, carriage return, newline, vertical tab, form feed, used as the strip set for the emptiness test.
- _probe_minhtml_version(binary: str) -> str: run binary with --version, capture output, 3 second timeout; "unknown" on failure; otherwise the first line of stdout (or stderr).
- _slugify_stem(stem, lowercase: bool, transliterate: bool) -> str: transliterate non-ASCII when a library is available and requested, NFKD-normalize and drop combining marks, map every character outside alphanumerics, hyphen, underscore to underscore, collapse underscore runs, strip edge underscores, optionally lowercase, truncate to MAX_SLUG_LEN rstripping underscores, and return "file" when empty. _slugify_path(p, lowercase, transliterate) -> Path: slugify only the stem, keep the suffix, return p unchanged when the stem is already clean or the file has no suffix.
- _plan_renames(files, slugify, lowercase, transliterate) -> dict[Path, Path]: identity when not slugifying; otherwise collide-aware (see Behavior). _apply_renames(files, rename_plans, dry_run) -> (files, list[Rename]) with statuses "renamed", "would-rename", "error".
- _worker(job: Job) -> Result: the per-file pipeline (see Behavior). _resolve_minhtml_args(args: argparse.Namespace) -> tuple[str, ...]: base args minus those disabled by flags, plus user extras appended. _parse_duration(s: str) -> timedelta: integer plus one of s, m, h, d, w units; ValueError "bad duration: ..." for malformed or negative input. _matches_any(rel: str, patterns) -> bool via fnmatch; _expand_arg(raw) -> list[Path] via expanduser plus recursive glob, falling back to the literal path when nothing matches. _collect(args, cutoff) -> (files sorted by name, max original size); _apply_renames; _colorize(text, color, enabled); _format_result(r, idx, total, fn_w, bytes_w, cw, use_color) -> one progress line; _print_top(results, n, use_color); _emit_json(results, renames, summary, dry_run); _build_parser() -> argparse.ArgumentParser (prog "minhtml-all"); main(argv: Optional[Sequence[str]] = None) -> int.

## CLI contract
Positional paths (nargs "*", metavar PATH; default "."). Selection: -p/--pattern default "*.html"; -i/--include append GLOB; -e/--exclude append GLOB; -E/--exclude-dir append NAME; -n/--no-default-excludes; -m/--min-size int default 0; -M/--max-size int default 0 (0 unlimited); -N/--newer-than DUR (e.g. 1d, 2h, 30m); -f/--follow-symlinks. Rename: -s/--slugify; -S/--slug-lowercase; -o/--no-transliterate. Writing: -d/--dry-run; -c/--check (dry-run plus exit 1 on pending changes); -t/--strict (growth is an error); -b/--backup optional-value flag (const ".bak", default None, metavar SUFFIX); -F/--fsync; -P/--preserve-mtime; -T/--timeout float default 60.0 seconds. minhtml: -I/--minhtml-bin default "min-html"; -h/--minhtml-arg append ARG (this overrides the default -h binding; help stays reachable via --help); -O/--no-minify-css; -y/--no-minify-js; -r/--no-preserve-braces. Execution: -w/--workers int default 0 (auto); -C/--chunksize int default 4 (0 auto). Output: -j/--json; --top int default 0; -l/--no-color; -L/--log-file Path default None; -q/--quiet; -v/--verbose.

## Behavior & Invariants
- Logging via loguru: stderr sink, level DEBUG when verbose else INFO, padded level format; -L adds a DEBUG file sink with 10 MB rotation. Missing binary (shutil.which) logs an error naming the binary and returns 2. Slugify without unidecode or anyascii (when transliteration requested) warns that non-ASCII will become underscores. Bad -N duration logs the error and returns 2.
- Collection: default excluded directory names come from dh.SKIP_DIRS unless -n, always merged with -E names; explicit file arguments are resolved strictly (unresolvable ones warn "cannot resolve" and are skipped) and bypass pattern/include/exclude filters but still obey size and age limits; directory arguments are walked with os.walk honoring follow-symlinks, pruning excluded dir names, and matching the pattern against the file name plus include/exclude globs against the base-relative path; symlinked files inside a walk are resolved and must stay under the base; dedupe by resolved path; files newer than the -N cutoff only (cutoff = now minus the duration); smallest/largest size filters (-m skip smaller, -M skip larger when nonzero); the collection is sorted by file name.
- Renames (with -s) happen before minification: plans map originals to slugified names; when several files map to the same target name in one directory, all keep their originals after a "slug collision" warning; when a single file's target already exists on disk, the original is kept after a "slug target exists" warning. Dry-run logs "would rename" and records would-rename; real renames use Path.rename, logging "renamed" or "rename failed" (status error, file kept).
- Worker pipeline per file: symlinks error with "unresolved symlink"; content that is empty except for BOM/whitespace bytes is skipped with reason "empty"; a temp file (.minhtml- prefix, .tmp suffix) is created in the same directory and min-html runs as [bin, args..., -o TMP, PATH] with capture and the configured timeout (timeout errors read "timeout after Xs"); a nonzero exit yields "minhtml exit N: <first 400 chars of stderr>"; byte-identical output skips as "unchanged"; larger output is an error "grew A->B" under --strict, otherwise skipped as "grown"; a stat check guards against the file changing mid-run ("modified during run"). Dry-run returns the sizes without writing. Otherwise: optional backup via shutil.copy2 to name + suffix (failure: "backup failed: ..."); optional fsync of the temp file; chmod temp to the original mode then os.replace, falling back to dh.atomic_write(path, new_data) if that fails; --preserve-mtime restores atime/mtime afterward; leftover temp files are always removed. All OSError paths produce error results of the form "TypeName: message"; duration_ms is measured per file.
- Execution: ProcessPoolExecutor.map over job tuples with max_workers (-w or dh.MAX_WORKERS when positive, else cpu count or 4) and chunksize (-C or total divided by four times workers, minimum 1). Results stream in order; errors are logged as "name: message" and counted; a progress line per file prints unless --quiet or --json. SIGTERM is converted to a KeyboardInterrupt-style interrupt (the loop breaks, then logs "interrupted" and returns 130); the previous handler is restored afterward. Executor failure logs with traceback and returns 1.
- Summary: totals over non-error, non-empty results — bytes freed (positive savings only), changed (written smaller), unchanged, grown, skipped empty, errors, pct; per-extension rollup by lowercased suffix or "(none)" with files, original bytes, and freed. JSON mode emits one document with keys dry_run, renames (from/to/status), files (path, original, new, delta or null on error, error, skip_reason, duration_ms rounded to 2), summary (files_total, bytes_original, bytes_freed, ratio_pct rounded to 4, changed, unchanged, grown, skipped_empty, errors, renamed, would_rename, by_extension), dumped with indent 2. Text mode prints a blank line then "freed|would free N bytes (human size, P.PP%) | changed=... unchanged=... grown=... skipped=... errors=..." plus a renamed/would-rename count when slugifying, colored green when something was freed; --verbose adds a "by extension" table; --top adds the top savers with percentages. Progress line format: counter [i/total], truncated file name with ellipsis, right-aligned savings value colored ERR red, 0 dim, dash dim for empty, negative red, positive green.
- Exit: 1 when error_count > 0 (after a warning naming the count); 1 when --check and any change or rename is pending; else 0.

## Constraints
Stdlib: argparse, collections, collections.abc, contextlib, dataclasses, datetime, fnmatch, glob, json, os, pathlib, re, shutil, signal, stat, subprocess, sys, tempfile, time, typing, unicodedata; concurrent.futures and loguru imported lazily. Third parties: unidecode or anyascii (either, for transliteration; absence degrades to underscore replacement with a warning); loguru required. dh device helper contract as used: MAX_WORKERS (int, positive means default worker count), SKIP_DIRS (default excluded directory names), atomic_write(path, data: bytes) (atomic temp-plus-replace fallback writer), fsz(n: int) -> str (human-readable byte size for the summary). Style musts: shebang exactly #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations; module docstring "Recursively minify HTML files in place with the min-html binary."; main guard raising SystemExit with main's value. Invariant: the original file is replaced only by os.replace/atomic_write of a fully written temp file, so a crash never truncates a file; empty and unchanged files are never rewritten.
"""

from __future__ import annotations
import argparse
from collections import defaultdict
from collections.abc import Sequence
import contextlib
from dataclasses import dataclass
from datetime import timedelta
import fnmatch
import glob as _glob
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from typing import TYPE_CHECKING, Any, TypeAlias
import unicodedata

from dh import MAX_WORKERS, SKIP_DIRS, atomic_write, fsz


try:
    from unidecode import unidecode as _translit

    _HAS_TRANSLIT: bool = True
except ImportError:
    try:
        from anyascii import anyascii as _translit

        _HAS_TRANSLIT = True
    except ImportError:
        _HAS_TRANSLIT = False
        _translit: Any = None

JobTuple: TypeAlias = tuple[str, bool, str, tuple[str, ...], float, bool, str | None, bool, bool]
ResultTuple: TypeAlias = tuple[str, int, int, str | None, str | None, float]

DEFAULT_BASE_ARGS: tuple[str, ...] = (
    "--keep-html-and-head-opening-tags",
    "--preserve-brace-template-syntax",
    "--minify-css",
    "--minify-js",
)

GREEN: str = "\x1b[32m"
RED: str = "\x1b[31m"
YELLOW: str = "\x1b[33m"
DIM: str = "\x1b[2m"
RESET: str = "\x1b[0m"

MAX_SLUG_LEN: int = 200
_MULTI_UNDERSCORE_RE: re.Pattern[str] = re.compile(r"_+")
_STRIP_BOM_WS: bytes = b"\xef\xbb\xbf \t\r\n\v\f"


@dataclass(frozen=True, slots=True)
class Job:
    path: str
    dry_run: bool
    minhtml_bin: str
    minhtml_args: tuple[str, ...]
    timeout: float
    strict: bool
    backup_suffix: str | None
    fsync: bool
    preserve_mtime: bool


@dataclass(frozen=True, slots=True)
class Result:
    path: str
    original: int
    new: int
    error: str | None
    skip_reason: str | None
    duration_ms: float


@dataclass(frozen=True, slots=True)
class Rename:
    src: str
    dst: str
    status: str


def _job_to_tuple(j: Job) -> JobTuple:
    return (
        j.path,
        j.dry_run,
        j.minhtml_bin,
        j.minhtml_args,
        j.timeout,
        j.strict,
        j.backup_suffix,
        j.fsync,
        j.preserve_mtime,
    )


def _tuple_to_job(t: JobTuple) -> Job:
    return Job(*t)


def _result_to_tuple(r: Result) -> ResultTuple:
    return (r.path, r.original, r.new, r.error, r.skip_reason, r.duration_ms)


def _tuple_to_result(t: ResultTuple) -> Result:
    return Result(*t)


def _worker_entry(job_tuple: JobTuple) -> ResultTuple:
    return _result_to_tuple(_worker(_tuple_to_job(job_tuple)))


def _probe_minhtml_version(binary: str) -> str:

    try:
        proc = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=3.0, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    out = (proc.stdout or proc.stderr or "").strip()
    return out.splitlines()[0] if out else "unknown"


def _slugify_stem(stem: str, lowercase: bool, transliterate: bool) -> str:

    if transliterate and _HAS_TRANSLIT and _translit is not None:
        with contextlib.suppress(Exception):
            stem = _translit(stem)
    stem = unicodedata.normalize("NFKD", stem)
    stem = "".join(c for c in stem if not unicodedata.combining(c))
    out = [ch if (ch.isalnum() or ch in "-_") else "_" for ch in stem]
    s = _MULTI_UNDERSCORE_RE.sub("_", "".join(out)).strip("_")
    if lowercase:
        s = s.lower()
    if len(s) > MAX_SLUG_LEN:
        s = s[:MAX_SLUG_LEN].rstrip("_")
    return s or "file"


def _slugify_path(p: Path, lowercase: bool, transliterate: bool) -> Path:
    if not p.suffix:
        return p
    new_stem = _slugify_stem(p.stem, lowercase, transliterate)
    if new_stem == p.stem:
        return p
    return p.with_name(new_stem + p.suffix)


def _plan_renames(files: list[Path], slugify: bool, lowercase: bool, transliterate: bool) -> dict[Path, Path]:

    from loguru import logger

    if not slugify:
        return {f: f for f in files}
    plans: dict[Path, Path] = {f: _slugify_path(f, lowercase, transliterate) for f in files}
    groups: dict[tuple[Path, str], list[Path]] = defaultdict(list)
    for f, t in plans.items():
        groups[(f.parent, t.name)].append(f)
    collisions: set[Path] = set()
    for (parent, name), srcs in groups.items():
        target = parent / name
        if len(srcs) > 1:
            names = ", ".join(sorted(s.name for s in srcs))
            logger.warning(f"slug collision -> {name}: {names}")
            collisions.update(srcs)
            continue
        src = srcs[0]
        if src != target and target.exists():
            logger.warning(f"slug target exists, skipping: {src.name} -> {name}")
            collisions.add(src)
    return {f: (f if f in collisions else plans[f]) for f in files}


def _worker(job: Job) -> Result:

    path = Path(job.path)
    t0 = time.perf_counter()

    def done(err: str | None = None, skip: str | None = None, orig: int = 0, new: int = 0) -> Result:

        return Result(str(path), orig, new, err, skip, (time.perf_counter() - t0) * 1000.0)

    try:
        if path.is_symlink():
            return done(err="unresolved symlink")
        st = path.stat()
        orig_data = path.read_bytes()
        orig_size = len(orig_data)
        if not orig_data.lstrip(_STRIP_BOM_WS):
            return done(skip="empty", orig=orig_size, new=orig_size)

        mtime_before = st.st_mtime_ns
        fd, tmp_name = tempfile.mkstemp(prefix=".minhtml-", suffix=".tmp", dir=str(path.parent))
        os.close(fd)
        tmp_file: Path | None = Path(tmp_name)
        try:
            try:
                proc = subprocess.run(
                    [job.minhtml_bin, *job.minhtml_args, "-o", str(tmp_file), str(path)],
                    capture_output=True,
                    timeout=job.timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return done(err=f"timeout after {job.timeout:g}s", orig=orig_size, new=orig_size)

            if proc.returncode != 0:
                err = proc.stderr.decode("utf-8", "replace").strip()[:400]
                return done(err=f"minhtml exit {proc.returncode}: {err}", orig=orig_size, new=orig_size)

            new_data = tmp_file.read_bytes()
            new_size = len(new_data)
            if new_data == orig_data:
                return done(skip="unchanged", orig=orig_size, new=orig_size)
            if new_size > orig_size:
                if job.strict:
                    return done(err=f"grew {orig_size}->{new_size}", orig=orig_size, new=new_size)
                return done(skip="grown", orig=orig_size, new=new_size)

            st2 = path.stat()
            if st2.st_mtime_ns != mtime_before or st2.st_size != orig_size:
                return done(err="modified during run", orig=orig_size, new=orig_size)

            if job.dry_run:
                return done(orig=orig_size, new=new_size)

            if job.backup_suffix:
                backup = path.with_name(path.name + job.backup_suffix)
                try:
                    shutil.copy2(path, backup)
                except OSError as e:
                    return done(err=f"backup failed: {e}", orig=orig_size, new=orig_size)

            if job.fsync:
                with open(tmp_file, "rb") as f:
                    os.fsync(f.fileno())

            try:
                os.chmod(tmp_file, stat.S_IMODE(st.st_mode))
                os.replace(tmp_file, path)
            except OSError:
                atomic_write(path, new_data)
                tmp_file.unlink(missing_ok=True)
            tmp_file = None

            if job.preserve_mtime:
                with contextlib.suppress(OSError):
                    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))

            return done(orig=orig_size, new=new_size)
        finally:
            if tmp_file is not None:
                with contextlib.suppress(OSError):
                    tmp_file.unlink(missing_ok=True)
    except OSError as e:
        return done(err=f"{type(e).__name__}: {e}")


def _resolve_minhtml_args(args: argparse.Namespace) -> tuple[str, ...]:
    base = list(DEFAULT_BASE_ARGS)
    if args.no_preserve_braces:
        base.remove("--preserve-brace-template-syntax")
    if args.no_minify_css:
        base.remove("--minify-css")
    if args.no_minify_js:
        base.remove("--minify-js")
    return tuple(base + list(args.minhtml_arg))


def _parse_duration(s: str) -> timedelta:

    s = s.strip().lower()
    units = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
    if len(s) < 2 or s[-1] not in units:
        msg = f"bad duration: {s!r} (expected e.g. 30m, 2h, 1d)"
        raise ValueError(msg)
    try:
        n = int(s[:-1])
    except ValueError:
        msg = f"bad duration: {s!r}"
        raise ValueError(msg) from None
    if n < 0:
        msg = f"bad duration: {s!r}"
        raise ValueError(msg)
    return timedelta(seconds=n * units[s[-1]])


def _matches_any(rel: str, patterns: Sequence[str]) -> bool:

    return any(fnmatch.fnmatch(rel, p) for p in patterns)


def _expand_arg(raw: str | os.PathLike[str]) -> list[Path]:

    expanded = os.path.expanduser(os.fspath(raw))
    matches = _glob.glob(expanded, recursive=True)
    if matches:
        return [Path(x) for x in matches]
    return [Path(expanded)]


def _collect(args: argparse.Namespace, cutoff: float | None) -> tuple[list[Path], int]:

    from loguru import logger

    exclude_dirs: set[str] = set()
    if not args.no_default_excludes:
        exclude_dirs.update(SKIP_DIRS)
    exclude_dirs.update(args.exclude_dir)
    seen: set[Path] = set()
    out: list[Path] = []
    max_orig = 0

    def accept(p: Path, base: Path, explicit: bool) -> os.stat_result | None:
        if not p.is_file():
            return None
        if not explicit:
            if not p.match(args.pattern):
                return None
            try:
                rel = str(p.relative_to(base))
            except ValueError:
                rel = p.name
            if args.include and not _matches_any(rel, args.include):
                return None
            if args.exclude and _matches_any(rel, args.exclude):
                return None
        try:
            st = p.stat()
        except OSError:
            return None
        if st.st_size < args.min_size:
            return None
        if args.max_size and st.st_size > args.max_size:
            return None
        if cutoff is not None and st.st_mtime < cutoff:
            return None
        return st

    for raw in args.paths:
        for entry in _expand_arg(raw):
            if entry.is_file():
                try:
                    rp = entry.resolve(strict=True)
                except (OSError, RuntimeError):
                    logger.warning(f"cannot resolve: {entry}")
                    continue
                if rp in seen:
                    continue
                st = accept(rp, rp.parent, explicit=True)
                if st is not None:
                    seen.add(rp)
                    out.append(rp)
                    max_orig = max(max_orig, st.st_size)
            elif entry.is_dir():
                base = entry.resolve()
                for dirpath, dirnames, filenames in os.walk(base, followlinks=args.follow_symlinks):
                    dirnames[:] = [d for d in dirnames if d not in exclude_dirs]
                    dp = Path(dirpath)
                    for fn in filenames:
                        p = dp / fn
                        if p.is_symlink():
                            try:
                                rp = p.resolve(strict=True)
                                rp.relative_to(base)
                            except (OSError, RuntimeError, ValueError):
                                continue
                            p = rp
                        key = p.resolve(strict=False)
                        if key in seen:
                            continue
                        st = accept(p, base, explicit=False)
                        if st is not None:
                            seen.add(key)
                            out.append(p)
                            max_orig = max(max_orig, st.st_size)
            else:
                logger.warning(f"input not found: {raw}")

    out.sort(key=lambda x: x.name)
    return out, max_orig


def _apply_renames(files: list[Path], rename_plans: dict[Path, Path], dry_run: bool) -> tuple[list[Path], list[Rename]]:

    from loguru import logger

    final: list[Path] = []
    log: list[Rename] = []
    for src in files:
        dst = rename_plans.get(src, src)
        if src == dst:
            final.append(src)
            continue
        if dry_run:
            logger.info(f"would rename: {src.name} -> {dst.name}")
            log.append(Rename(str(src), str(dst), "would-rename"))
            final.append(src)
            continue
        try:
            src.rename(dst)
            logger.info(f"renamed: {src.name} -> {dst.name}")
            log.append(Rename(str(src), str(dst), "renamed"))
            final.append(dst)
        except OSError as e:
            logger.error(f"rename failed: {src.name} -> {dst.name}: {e}")
            log.append(Rename(str(src), str(dst), "error"))
            final.append(src)
    return final, log


def _colorize(text: str, color: str, enabled: bool) -> str:
    return f"{color}{text}{RESET}" if enabled else text


def _format_result(r: Result, idx: int, total: int, fn_w: int, bytes_w: int, cw: int, use_color: bool) -> str:

    name = Path(r.path).name
    if len(name) > fn_w:
        name = name[: max(1, fn_w - 1)] + "\u2026"
    counter = f"[{idx:>{cw}}/{total}]"
    if r.error is not None:
        value, color = "ERR", RED
    elif r.skip_reason == "unchanged":
        value, color = "0", DIM
    elif r.skip_reason == "empty":
        value, color = "-", DIM
    elif r.skip_reason == "grown":
        value, color = str(r.original - r.new), RED
    elif r.skip_reason is not None:
        value, color = r.skip_reason[:bytes_w], DIM
    else:
        delta = r.original - r.new
        if delta > 0:
            value, color = str(delta), GREEN
        elif delta < 0:
            value, color = str(delta), RED
        else:
            value, color = "0", DIM
    value_col = _colorize(value, color, use_color)
    pad = " " * max(0, bytes_w - len(value))
    return f"{counter}   {name:<{fn_w}}  {pad}{value_col}"


def _print_top(results: list[Result], n: int, use_color: bool) -> None:

    changed = [r for r in results if r.error is None and r.skip_reason is None and r.new < r.original]
    if not changed:
        return
    changed.sort(key=lambda r: r.original - r.new, reverse=True)
    print()
    print(f"Top {min(n, len(changed))} by savings:")
    for r in changed[:n]:
        delta = r.original - r.new
        pct = (delta / r.original * 100.0) if r.original else 0.0
        d = _colorize(f"{delta}", GREEN, use_color)
        print(f"  {Path(r.path).name:<40}  {d:>10}  ({pct:.1f}%)")


def _emit_json(results: list[Result], renames: list[Rename], summary: dict[str, Any], dry_run: bool) -> None:

    payload: dict[str, Any] = {
        "dry_run": dry_run,
        "renames": [{"from": r.src, "to": r.dst, "status": r.status} for r in renames],
        "files": [
            {
                "path": r.path,
                "original": r.original,
                "new": r.new,
                "delta": (r.original - r.new) if r.error is None else None,
                "error": r.error,
                "skip_reason": r.skip_reason,
                "duration_ms": round(r.duration_ms, 2),
            }
            for r in results
        ],
        "summary": summary,
    }
    json.dump(payload, sys.stdout, indent=2)
    sys.stdout.write("\n")
    sys.stdout.flush()


def _build_parser() -> argparse.ArgumentParser:

    p = argparse.ArgumentParser(
        prog="minhtml-all",
        description=(
            "Recursively minify HTML files in-place with min-html. "
            "Accepts any mix of files, directories, and globs; "
            "with no arguments, processes '.' recursively."
        ),
    )
    p.add_argument("paths", nargs="*", metavar="PATH", help="files, directories, or globs (default: .)")

    g = p.add_argument_group("selection")
    g.add_argument("-p", "--pattern", default="*.html", help="glob pattern (default: *.html)")
    g.add_argument(
        "-i", "--include", action="append", default=[], metavar="GLOB", help="only relpaths matching GLOB (repeatable)"
    )
    g.add_argument(
        "-e",
        "--exclude",
        action="append",
        default=[],
        metavar="GLOB",
        help="exclude relpaths matching GLOB (repeatable)",
    )
    g.add_argument(
        "-E",
        "--exclude-dir",
        action="append",
        default=[],
        metavar="NAME",
        help="exclude dirs with this name (repeatable)",
    )
    g.add_argument("-n", "--no-default-excludes", action="store_true", help="disable built-in dir excludes")
    g.add_argument(
        "-m", "--min-size", type=int, default=0, metavar="BYTES", help="skip files smaller than this (default: 0)"
    )
    g.add_argument(
        "-M", "--max-size", type=int, default=0, metavar="BYTES", help="skip files larger than this (0=unlimited)"
    )
    g.add_argument(
        "-N", "--newer-than", metavar="DUR", default=None, help="only files newer than this, e.g. 1d, 2h, 30m"
    )
    g.add_argument("-f", "--follow-symlinks", action="store_true", help="follow directory symlinks during walk")

    g = p.add_argument_group("rename / slugify")
    g.add_argument(
        "-s",
        "--slugify",
        action="store_true",
        help="normalize filenames: transliterate non-ASCII (fa/ar/ko/ja/zh), collapse punctuation/spaces to '_'",
    )
    g.add_argument("-S", "--slug-lowercase", action="store_true", help="lowercase slugified stems")
    g.add_argument(
        "-o", "--no-transliterate", action="store_true", help="do not transliterate non-ASCII chars (replace with '_')"
    )

    g = p.add_argument_group("writing")
    g.add_argument("-d", "--dry-run", action="store_true", help="do not write changes")
    g.add_argument("-c", "--check", action="store_true", help="like --dry-run, exit 1 if any file would change")
    g.add_argument("-t", "--strict", action="store_true", help="treat size growth as error")
    g.add_argument(
        "-b",
        "--backup",
        nargs="?",
        const=".bak",
        default=None,
        metavar="SUFFIX",
        help="write backup before replace (default suffix: .bak)",
    )
    g.add_argument("-F", "--fsync", action="store_true", help="fsync temp file before rename")
    g.add_argument("-P", "--preserve-mtime", action="store_true", help="restore original mtime after replace")
    g.add_argument(
        "-T", "--timeout", type=float, default=60.0, metavar="SEC", help="per-file minhtml timeout (default: 60)"
    )

    g = p.add_argument_group("minhtml")
    g.add_argument("-I", "--minhtml-bin", default="min-html", help="minhtml binary name/path (default: min-html)")
    g.add_argument(
        "-h",
        "--minhtml-arg",
        action="append",
        default=[],
        metavar="ARG",
        help="extra argument passed to minhtml (repeatable)",
    )
    g.add_argument("-O", "--no-minify-css", action="store_true")
    g.add_argument("-y", "--no-minify-js", action="store_true")
    g.add_argument("-r", "--no-preserve-braces", action="store_true")

    g = p.add_argument_group("execution")
    g.add_argument("-w", "--workers", type=int, default=0, metavar="N", help="worker count (0=auto)")
    g.add_argument("-C", "--chunksize", type=int, default=4, help="executor chunksize (0=auto, default: 4)")

    g = p.add_argument_group("output")
    g.add_argument("-j", "--json", action="store_true", help="emit JSON to stdout")
    g.add_argument("--top", type=int, default=0, metavar="N", help="show top N savings (0=off)")
    g.add_argument("-l", "--no-color", action="store_true")
    g.add_argument("-L", "--log-file", type=Path, default=None)
    g.add_argument("-q", "--quiet", action="store_true", help="suppress per-file lines")
    g.add_argument("-v", "--verbose", action="store_true")
    return p


def main(argv: Sequence[str] | None = None) -> int:

    from concurrent.futures import ProcessPoolExecutor
    from loguru import logger

    args = _build_parser().parse_args(argv)
    logger.remove()
    logger.add(sys.stderr, level="DEBUG" if args.verbose else "INFO", format="<level>{level: <8}</level> | {message}")
    if args.log_file is not None:
        logger.add(args.log_file, level="DEBUG", rotation="10 MB")

    if not args.paths:
        args.paths = [Path.cwd()]

    if shutil.which(args.minhtml_bin) is None:
        logger.error(f"minhtml binary not found on PATH: {args.minhtml_bin!r}")
        return 2

    if args.slugify and not args.no_transliterate and not _HAS_TRANSLIT:
        logger.warning(
            "neither 'unidecode' nor 'anyascii' is installed; "
            "non-ASCII chars will be replaced with '_'. "
            "Install one: pip install unidecode"
        )

    cutoff: float | None = None
    if args.newer_than is not None:
        try:
            cutoff = time.time() - _parse_duration(args.newer_than).total_seconds()
        except ValueError as e:
            logger.error(str(e))
            return 2

    files, max_orig = _collect(args, cutoff)
    if not files:
        logger.warning(f"no files matched inputs: {args.paths}")
        return 0

    default_workers = MAX_WORKERS if MAX_WORKERS > 0 else (os.cpu_count() or 4)
    workers = args.workers if args.workers > 0 else default_workers
    total = len(files)
    chunksize = args.chunksize if args.chunksize > 0 else max(1, total // (workers * 4))
    dry_run = args.dry_run or args.check
    minhtml_args = _resolve_minhtml_args(args)
    use_color = (
        not args.no_color
        and "NO_COLOR" not in os.environ
        and (os.environ.get("CLICOLOR_FORCE", "") not in ("", "0") or sys.stdout.isatty())
    )

    renames: list[Rename]
    if args.slugify:
        rename_plans = _plan_renames(
            files, slugify=True, lowercase=args.slug_lowercase, transliterate=not args.no_transliterate
        )
        files, renames = _apply_renames(files, rename_plans, dry_run)
        if renames:
            max_orig = max((p.stat().st_size for p in files if p.exists()), default=0)
    else:
        renames = []

    minhtml_ver = _probe_minhtml_version(args.minhtml_bin)
    logger.info(
        f"minhtml={args.minhtml_bin} ({minhtml_ver}) | files={total} "
        f"executor=process workers={workers} chunksize={chunksize} "
        f"dry_run={dry_run} slugify={args.slugify} "
        f"renames={sum(1 for r in renames if r.status in ('renamed', 'would-rename'))} "
        f"backup={args.backup} strict={args.strict} timeout={args.timeout:g}s"
    )

    job_tuples: list[JobTuple] = [
        _job_to_tuple(
            Job(
                path=str(p),
                dry_run=dry_run,
                minhtml_bin=args.minhtml_bin,
                minhtml_args=minhtml_args,
                timeout=args.timeout,
                strict=args.strict,
                backup_suffix=args.backup,
                fsync=args.fsync,
                preserve_mtime=args.preserve_mtime,
            )
        )
        for p in files
    ]

    term_w = shutil.get_terminal_size(fallback=(120, 24)).columns
    cw = len(str(total))
    counter_w = len(f"[{total}/{total}]")
    bytes_w = max(3, len(str(max_orig)))
    fn_w = min(max(len(p.name) for p in files), max(20, term_w - counter_w - 3 - 2 - bytes_w))

    interrupted = False

    def _on_sigterm(signum: int, frame: object) -> None:
        nonlocal interrupted
        interrupted = True
        raise KeyboardInterrupt

    prev_handler = None
    if hasattr(signal, "SIGTERM"):
        try:
            prev_handler = signal.signal(signal.SIGTERM, _on_sigterm)
        except (ValueError, OSError):
            prev_handler = None

    results: list[Result] = []
    error_count = 0
    exit_code = 0

    try:
        with ProcessPoolExecutor(max_workers=workers) as executor:
            it = executor.map(_worker_entry, job_tuples, chunksize=chunksize)
            for idx, r_raw in enumerate(it, start=1):
                r = _tuple_to_result(r_raw)
                results.append(r)
                if r.error is not None:
                    error_count += 1
                    logger.error(f"{Path(r.path).name}: {r.error}")
                if not args.quiet and not args.json:
                    print(_format_result(r, idx, total, fn_w, bytes_w, cw, use_color), file=sys.stdout, flush=True)
                if interrupted:
                    break
    except KeyboardInterrupt:
        logger.warning("interrupted")
        return 130
    except Exception as e:
        logger.exception(f"executor failed: {e}")
        return 1
    finally:
        if prev_handler is not None:
            with contextlib.suppress(ValueError, OSError):
                signal.signal(signal.SIGTERM, prev_handler)

    ok = [r for r in results if r.error is None and r.skip_reason != "empty"]
    total_orig = sum(r.original for r in ok)
    freed = sum(max(0, r.original - r.new) for r in ok if r.new <= r.original)
    changed = sum(1 for r in ok if r.skip_reason is None and r.new < r.original)
    grown = sum(1 for r in ok if r.new > r.original)
    unchanged = sum(1 for r in ok if r.skip_reason == "unchanged")
    skipped = sum(1 for r in results if r.error is None and r.skip_reason == "empty")
    pct = (freed / total_orig * 100.0) if total_orig else 0.0
    renamed = sum(1 for r in renames if r.status == "renamed")
    would_rename = sum(1 for r in renames if r.status == "would-rename")

    ext_rollup: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for r in ok:
        ext = Path(r.path).suffix.lower() or "(none)"
        entry_stat = ext_rollup[ext]
        entry_stat[0] += 1
        entry_stat[1] += r.original
        if r.new < r.original:
            entry_stat[2] += r.original - r.new

    if args.json:
        _emit_json(
            results,
            renames,
            {
                "files_total": total,
                "bytes_original": total_orig,
                "bytes_freed": freed,
                "ratio_pct": round(pct, 4),
                "changed": changed,
                "unchanged": unchanged,
                "grown": grown,
                "skipped_empty": skipped,
                "errors": error_count,
                "renamed": renamed,
                "would_rename": would_rename,
                "by_extension": {
                    k: {"files": v[0], "original": v[1], "freed": v[2]} for k, v in sorted(ext_rollup.items())
                },
            },
            dry_run,
        )
    else:
        verb = "would free" if dry_run else "freed"
        summary = (
            f"{verb} {freed} bytes ({fsz(freed)}, {pct:.2f}%) | "
            f"changed={changed} unchanged={unchanged} grown={grown} "
            f"skipped={skipped} errors={error_count}"
        )
        if args.slugify:
            rlabel = "would-rename" if dry_run else "renamed"
            summary += f" {rlabel}={would_rename if dry_run else renamed}"
        if freed > 0 and use_color:
            summary = f"{GREEN}{summary}{RESET}"
        print(file=sys.stdout)
        print(summary, file=sys.stdout)
        if args.verbose and ext_rollup:
            print("by extension:", file=sys.stdout)
            for ext, (cnt, orig, fr) in sorted(ext_rollup.items()):
                print(f"  {ext:<10}  files={cnt:<4}  orig={orig:<10}  freed={fr}", file=sys.stdout)
        if args.top > 0:
            _print_top(results, args.top, use_color)

    if error_count:
        logger.warning(f"{error_count} file(s) failed; see errors above")
        exit_code = 1
    if args.check and (changed > 0 or would_rename > 0):
        exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
