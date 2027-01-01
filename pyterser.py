#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement pyterser (prog name terser-optimize), a Termux CLI that minifies JavaScript files (.js, .mjs, .cjs, case-insensitive) in place by shelling out to the terser CLI through a bounded 8-process pool, replacing an original only when terser's output is valid, non-empty, not byte-identical, and smaller by at least 2 bytes, with atomic temp-file swap, per-file timeout, dry-run mode, verbatim forwarding of terser output, and a tagged status line plus summary report.

## Goal
Runs on Termux/Android where the terser Node CLI is installed. Input: zero or more paths (files or directories; default the current directory, walked recursively). Each discovered file is processed in a worker process: terser writes to a sibling temp file, the result is validated, and only a genuinely smaller, non-identical output replaces the original via os.replace (permissions preserved). On any terser error the original is never touched. The parent prints one status line per file (tagged OK, DRY-RUN, NOCHG, SKIP, or ERROR) and a final summary; exit 0 when nothing errored, 1 when at least one file errored, 130 on Ctrl-C (message "Interrupted." on stderr).

## Interface
Constants (all Final): SKIP_DIRS frozenset (.git, .hg, .svn, .tox, .nox, .venv, venv, env, __pycache__, .cache, .idea, .vscode, build, dist, target, .mypy_cache, .pytest_cache, .ruff_cache); JS_SUFFIXES frozenset (.js, .mjs, .cjs); WALK_CHUNK = 512; DEFAULT_WORKERS = 8; IMAP_CHUNKSIZE = 4; DEFAULT_TIMEOUT = 300.0 (float); COMPARE_CHUNK = 1 shifted left by 16 (64 KiB); TERSER_SUCCESS = 0; MIN_SAVINGS_BYTES = 2.
NamedTuple ProcessResult with fields in order: path: Path, original_size: int, new_size: int, stdout: str, stderr: str, skipped: bool, no_change: bool, error: str | None.
Functions:
- format_bytes(n: int) -> str: signed human-readable size; integer bytes rendered "{sign}{int} B"; larger units KiB, MiB, GiB, TiB with two decimals, 1024-step.
- display_path(path: Path) -> str: os.path.relpath against the current working directory, falling back to str(path) on OSError or ValueError.
- _dedupe(path: Path, seen: set[Path]) -> bool: resolved path is the dedupe key (unresolvable falls back to the raw path); returns False for repeats.
- _iter_directory(root: Path, seen: set[Path]) -> Iterator[Path]: calls fastwalk.walk_files(str(root)) and consumes the returned list in WALK_CHUNK batches; a walk failure prints "warning: walk_files failed for {root}: {exc}" to stderr and yields nothing. Filters in order: lowercase suffix in JS_SUFFIXES; no directory component (relative to root, excluding the final part) in SKIP_DIRS; not a symlink (OSError counts as skip); deduped.
- iter_js_files(roots: Sequence[Path]) -> Iterator[Path]: per root, warnings to stderr and continue on failure: missing path ("path does not exist: {root}"); a file root yields itself only if not a symlink, suffix matches and dedupe passes (symlink warns "skipping symlink: {root}"); a directory root is resolved (failure warns "cannot resolve {root}: {exc}") and delegated to _iter_directory; anything else warns "not a file or directory: {root}"; unexpected OSError warns "cannot inspect {root}: {exc}".
- _files_identical(a: Path, b: Path, a_size: int, b_size: int) -> bool: false on size mismatch, else COMPARE_CHUNK-wise byte comparison.
- _run_terser(cmd: Sequence[str], timeout: float) -> tuple[subprocess.CompletedProcess[bytes] | None, str | None]: subprocess.run with capture_output, check=False; TimeoutExpired yields (None, "terser timed out after {timeout:g}s"); FileNotFoundError (None, "terser executable not found: {cmd[0]!r}"); OSError (None, "failed to run terser: {exc}").
- _build_terser_cmd(terser: str, target: Path, tmp_path: Path, *, mangle: bool, compress: bool, toplevel: bool, module: bool, ecma: int | None, extra_args: Sequence[str]) -> list[str]: [terser, optional --mangle, optional --compress, --toplevel only when toplevel and at least one of mangle/compress, optional --module, optional --ecma N, extra_args..., -o, tmp_path, target].
- process_file(path: Path, *, terser: str, mangle: bool, compress: bool, toplevel: bool, module: bool, ecma: int | None, extra_args: Sequence[str], timeout: float, dry_run: bool) -> ProcessResult: keyword-only options after path.
- _classify(result: ProcessResult, dry_run: bool) -> str: ERROR when error set, else NOCHG when no_change, else SKIP when skipped, else DRY-RUN in dry-run, else OK.
- _emit_terser_output(result: ProcessResult) -> None: writes the worker's captured terser stdout to stdout and stderr to stderr, appending a newline when missing and flushing both.
- _print_status(result: ProcessResult, tag: str) -> None: tagged status lines (shapes below). _print_summary(counters: dict[str, int], total_before: int, total_after: int) -> None: final report (shape below). _build_parser() -> argparse.ArgumentParser. main(argv: Sequence[str] | None = None) -> int.
CLI (prog terser-optimize, description "Minify .js / .mjs / .cjs files in place using terser. With no paths, the current directory is walked recursively."):
- positional paths (nargs "*", metavar PATH): files or directories, default current directory.
- -q/--quiet (store_true): suppress terser's own output; summary lines remain.
- --dry-run (store_true): validate without modifying.
- --mangle and --compress: argparse.BooleanOptionalAction, default True (--no-mangle / --no-compress disable).
- --toplevel (store_true): pass --toplevel; needs --mangle or --compress to matter.
- --module (store_true); --ecma (int, default None, metavar N); --terser (default "terser", metavar PATH); --terser-arg (append, default [], metavar ARG, repeatable); --timeout (float, default 300.0, metavar SECONDS).
Entry: if __name__ == "__main__": raise SystemExit(main()).

## Behavior & Invariants
process_file pipeline (all failures leave the original untouched and come back as ProcessResult with an error string):
- Resolve strict (failure "cannot resolve: {exc}"); stat (failure "cannot stat: {exc}"); record size and permission bits.
- Create a sibling temp file via tempfile.mkstemp with prefix stem + dot and suffix original suffix + ".tmp" in the target's directory ("cannot create temp file: {exc}" on failure); the descriptor is closed immediately.
- Run terser via _run_terser; a run error aborts with that message; a non-zero exit aborts with "terser exited with status {rc}" (captured stdout/stderr still carried in the result). stdout/stderr are decoded utf-8 with errors replaced.
- Missing temp output ("terser produced no output: {exc}") or zero-byte output ("terser produced an empty file") abort.
- Byte-identical output (chunked compare) is a no_change result reporting original size as the new size.
- Larger output is reported with skipped True (tag SKIP); savings below MIN_SAVINGS_BYTES are a no_change result (tag NOCHG) so a 0-or-1-byte win never rewrites the file.
- Dry run stops here with the measured new size (tag DRY-RUN). Otherwise the temp file is chmod-ed to the original mode and os.replace swaps it in atomically ("failed to replace original: {exc}" on failure); after a successful replace the finally block must not unlink the (now moved) temp path; any other exit path unlinks the leftover temp file, swallowing OSError.
- Terser exit 0 is trusted as proof the input parsed and output was written; no syntax probing beyond the non-empty check is performed.
Status lines (path shown via display_path, sizes via format_bytes):
- OK: "[OK]      {path}  {orig} -> {new}  (-{saved}, -{pct:.1f}%)" with pct = saved/original*100.
- DRY-RUN: "[DRY-RUN] {path}  {orig} -> {new}  (would save {saved}, {pct:.1f}%)".
- NOCHG: "[NOCHG]   {path}  {orig}  (no meaningful change)".
- SKIP: "[SKIP]    {path}  {orig} -> {new}  (larger by {growth})".
- ERROR: "[ERROR]   {path}  {error}" written to stderr.
Summary: a blank line, then 66 dashes, "Summary", 66 dashes, and indented lines "Processed", "Changed" (OK count), "Dry-run" only when non-zero, "Unchanged" (NOCHG), "Skipped" (SKIP) with an extra indented note when non-zero, "Errored" (ERROR); then a "Bytes" line showing before -> after with saved amount and percentage when any OK/DRY-RUN occurred, otherwise "Bytes     : no size changes".
Orchestration (main): roots default to [Path(".")]; a partial of process_file binds every CLI option (terser-args become a tuple); multiprocessing.Pool with DEFAULT_WORKERS processes runs imap_unordered(worker, files, chunksize=IMAP_CHUNKSIZE) over iter_js_files lazily, so discovery streams while workers run. Per result: unless quiet, emit terser's captured output first (never interleaved, since each worker captured its own), then classify, count, accumulate sizes for OK/DRY-RUN only, and print the status line. KeyboardInterrupt inside the consume loop prints "Interrupted." to stderr and returns 130. After the pool closes: summary, then return 1 if any ERROR else 0.

## Constraints

- Stdlib: argparse, functools.partial, os, pathlib.Path, stat (S_IMODE), subprocess, sys, tempfile, typing (Final, Iterator, NamedTuple, Sequence), multiprocessing.Pool (imported inside main).
- Third-party as used: fastwalk.walk_files(root: str) returning a materialized recursive list of file paths (the code relies on len and slicing); dh exports cprint and rrs which this module imports but never calls.
- Keep: the fastwalk discovery with Python-side filtering (no pruning hooks assumed), temp-file-in-target-directory plus os.replace atomic swap, chunked byte comparison, the 2-byte minimum savings rule, imap_unordered with chunksize 4, and the lazy streaming generator feeding the pool.
- The summary and status line shapes above are part of the contract; keep the exact tag widths and wording.

## Known Issues
- cprint and rrs are imported from dh but never used; an implementation should not depend on them (keep the imports only if dh compatibility matters).
"""

from __future__ import annotations
import argparse
from functools import partial
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
from typing import Final, Iterator, NamedTuple, Sequence

from dh import cprint, rrs
from fastwalk import walk_files


SKIP_DIRS: Final[frozenset[str]] = frozenset({
    ".git",
    ".hg",
    ".svn",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".cache",
    ".idea",
    ".vscode",
    "build",
    "dist",
    "target",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
})

JS_SUFFIXES: Final[frozenset[str]] = frozenset({".js", ".mjs", ".cjs"})

WALK_CHUNK: Final[int] = 512

DEFAULT_WORKERS: Final[int] = 8

IMAP_CHUNKSIZE: Final[int] = 4

DEFAULT_TIMEOUT: Final[float] = 300.0

COMPARE_CHUNK: Final[int] = 1 << 16

TERSER_SUCCESS: Final[int] = 0

MIN_SAVINGS_BYTES: Final[int] = 2


class ProcessResult(NamedTuple):
    path: Path
    original_size: int
    new_size: int
    stdout: str
    stderr: str
    skipped: bool
    no_change: bool
    error: str | None


def format_bytes(n: int) -> str:
    sign = "-" if n < 0 else ""
    value = float(abs(n))
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024.0 or unit == "TiB":
            if unit == "B":
                return f"{sign}{int(value)} B"
            return f"{sign}{value:.2f} {unit}"
        value /= 1024.0

    return f"{sign}{value:.2f} TiB"


def display_path(path: Path) -> str:
    try:
        return os.path.relpath(path, Path.cwd())
    except (OSError, ValueError):
        return str(path)


def _dedupe(path: Path, seen: set[Path]) -> bool:
    try:
        key = path.resolve()
    except OSError:
        key = path
    if key in seen:
        return False
    seen.add(key)
    return True


def _iter_directory(root: Path, seen: set[Path]) -> Iterator[Path]:
    try:
        found = walk_files(str(root))
    except Exception as exc:  # noqa: BLE001 - surface as a warning, keep going
        print(f"warning: walk_files failed for {root}: {exc}", file=sys.stderr)
        return

    for start in range(0, len(found), WALK_CHUNK):
        for entry in found[start : start + WALK_CHUNK]:
            path = Path(entry)

            if path.suffix.lower() not in JS_SUFFIXES:
                continue

            try:
                rel = path.relative_to(root)
            except ValueError:
                rel = path
            if any(part in SKIP_DIRS for part in rel.parts[:-1]):
                continue

            try:
                if path.is_symlink():
                    continue
            except OSError:
                continue

            if not _dedupe(path, seen):
                continue

            yield path


def iter_js_files(roots: Sequence[Path]) -> Iterator[Path]:
    seen: set[Path] = set()

    for raw_root in roots:
        try:
            if not raw_root.exists():
                print(f"warning: path does not exist: {raw_root}", file=sys.stderr)
                continue

            if raw_root.is_file():
                if raw_root.is_symlink():
                    print(f"warning: skipping symlink: {raw_root}", file=sys.stderr)
                    continue
                if raw_root.suffix.lower() in JS_SUFFIXES and _dedupe(raw_root, seen):
                    yield raw_root
                continue

            if raw_root.is_dir():
                try:
                    root = raw_root.resolve()
                except OSError as exc:
                    print(f"warning: cannot resolve {raw_root}: {exc}", file=sys.stderr)
                    continue
                yield from _iter_directory(root, seen)
                continue

            print(f"warning: not a file or directory: {raw_root}", file=sys.stderr)
        except OSError as exc:
            print(f"warning: cannot inspect {raw_root}: {exc}", file=sys.stderr)


def _files_identical(a: Path, b: Path, a_size: int, b_size: int) -> bool:
    if a_size != b_size:
        return False
    with a.open("rb") as fa, b.open("rb") as fb:
        while True:
            chunk_a = fa.read(COMPARE_CHUNK)
            chunk_b = fb.read(COMPARE_CHUNK)
            if chunk_a != chunk_b:
                return False
            if not chunk_a:
                return True


def _run_terser(cmd: Sequence[str], timeout: float) -> tuple[subprocess.CompletedProcess[bytes] | None, str | None]:
    try:
        completed = subprocess.run(list(cmd), capture_output=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return None, f"terser timed out after {timeout:g}s"
    except FileNotFoundError:
        return None, f"terser executable not found: {cmd[0]!r}"
    except OSError as exc:
        return None, f"failed to run terser: {exc}"
    return completed, None


def _build_terser_cmd(
    terser: str,
    target: Path,
    tmp_path: Path,
    *,
    mangle: bool,
    compress: bool,
    toplevel: bool,
    module: bool,
    ecma: int | None,
    extra_args: Sequence[str],
) -> list[str]:
    cmd: list[str] = [terser]
    if mangle:
        cmd.append("--mangle")
    if compress:
        cmd.append("--compress")

    if toplevel and (mangle or compress):
        cmd.append("--toplevel")
    if module:
        cmd.append("--module")
    if ecma is not None:
        cmd += ["--ecma", str(ecma)]
    cmd.extend(extra_args)
    cmd += ["-o", str(tmp_path), str(target)]
    return cmd


def process_file(
    path: Path,
    *,
    terser: str,
    mangle: bool,
    compress: bool,
    toplevel: bool,
    module: bool,
    ecma: int | None,
    extra_args: Sequence[str],
    timeout: float,
    dry_run: bool,
) -> ProcessResult:

    try:
        target = path.resolve(strict=True)
    except OSError as exc:
        return ProcessResult(path, 0, 0, "", "", False, False, f"cannot resolve: {exc}")

    try:
        st = target.stat()
    except OSError as exc:
        return ProcessResult(path, 0, 0, "", "", False, False, f"cannot stat: {exc}")
    original_size = st.st_size
    original_mode = stat.S_IMODE(st.st_mode)

    tmp_path: Path | None = None
    try:
        try:
            fd, tmp_name = tempfile.mkstemp(
                prefix=target.stem + ".", suffix=target.suffix + ".tmp", dir=str(target.parent)
            )
            try:
                os.close(fd)
            except OSError:
                pass
            tmp_path = Path(tmp_name)
        except OSError as exc:
            return ProcessResult(path, original_size, 0, "", "", False, False, f"cannot create temp file: {exc}")

        cmd = _build_terser_cmd(
            terser,
            target,
            tmp_path,
            mangle=mangle,
            compress=compress,
            toplevel=toplevel,
            module=module,
            ecma=ecma,
            extra_args=extra_args,
        )
        completed, run_error = _run_terser(cmd, timeout)
        if completed is None:
            return ProcessResult(path, original_size, 0, "", "", False, False, run_error)

        stdout = completed.stdout.decode("utf-8", errors="replace")
        stderr = completed.stderr.decode("utf-8", errors="replace")

        if completed.returncode != TERSER_SUCCESS:
            return ProcessResult(
                path,
                original_size,
                0,
                stdout,
                stderr,
                False,
                False,
                f"terser exited with status {completed.returncode}",
            )

        try:
            new_size = tmp_path.stat().st_size
        except OSError as exc:
            return ProcessResult(
                path, original_size, 0, stdout, stderr, False, False, f"terser produced no output: {exc}"
            )

        if new_size == 0:
            return ProcessResult(path, original_size, 0, stdout, stderr, False, False, "terser produced an empty file")

        try:
            identical = _files_identical(target, tmp_path, original_size, new_size)
        except OSError as exc:
            return ProcessResult(
                path, original_size, new_size, stdout, stderr, False, False, f"cannot compare files: {exc}"
            )

        if identical:
            return ProcessResult(path, original_size, original_size, stdout, stderr, False, True, None)

        if new_size > original_size:
            return ProcessResult(path, original_size, new_size, stdout, stderr, True, False, None)

        if original_size - new_size < MIN_SAVINGS_BYTES:
            return ProcessResult(path, original_size, original_size, stdout, stderr, False, True, None)

        if dry_run:
            return ProcessResult(path, original_size, new_size, stdout, stderr, False, False, None)

        try:
            os.chmod(tmp_path, original_mode)
            os.replace(tmp_path, target)
        except OSError as exc:
            return ProcessResult(
                path, original_size, new_size, stdout, stderr, False, False, f"failed to replace original: {exc}"
            )

        tmp_path = None
        return ProcessResult(path, original_size, new_size, stdout, stderr, False, False, None)

    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _classify(result: ProcessResult, dry_run: bool) -> str:
    if result.error is not None:
        return "ERROR"
    if result.no_change:
        return "NOCHG"
    if result.skipped:
        return "SKIP"
    if dry_run:
        return "DRY-RUN"
    return "OK"


def _emit_terser_output(result: ProcessResult) -> None:
    if result.stdout:
        sys.stdout.write(result.stdout)
        if not result.stdout.endswith("\n"):
            sys.stdout.write("\n")
        sys.stdout.flush()
    if result.stderr:
        sys.stderr.write(result.stderr)
        if not result.stderr.endswith("\n"):
            sys.stderr.write("\n")
        sys.stderr.flush()


def _print_status(result: ProcessResult, tag: str) -> None:
    shown = display_path(result.path)
    orig = result.original_size
    new = result.new_size

    if tag == "OK":
        saved = orig - new
        pct = (saved / orig * 100.0) if orig else 0.0
        print(f"[OK]      {shown}  {format_bytes(orig)} -> {format_bytes(new)}  (-{format_bytes(saved)}, -{pct:.1f}%)")
    elif tag == "DRY-RUN":
        saved = orig - new
        pct = (saved / orig * 100.0) if orig else 0.0
        print(
            f"[DRY-RUN] {shown}  "
            f"{format_bytes(orig)} -> {format_bytes(new)}  "
            f"(would save {format_bytes(saved)}, {pct:.1f}%)"
        )
    elif tag == "NOCHG":
        print(f"[NOCHG]   {shown}  {format_bytes(orig)}  (no meaningful change)")
    elif tag == "SKIP":
        growth = new - orig
        print(f"[SKIP]    {shown}  {format_bytes(orig)} -> {format_bytes(new)}  (larger by {format_bytes(growth)})")
    else:  # ERROR
        print(f"[ERROR]   {shown}  {result.error}", file=sys.stderr)


def _print_summary(counters: dict[str, int], total_before: int, total_after: int) -> None:
    total = sum(counters.values())

    print()
    print("-" * 66)
    print("Summary")
    print("-" * 66)
    print(f"  Processed : {total}")
    print(f"  Changed   : {counters['OK']}")
    if counters["DRY-RUN"]:
        print(f"  Dry-run   : {counters['DRY-RUN']}")
    print(f"  Unchanged : {counters['NOCHG']}")
    print(f"  Skipped   : {counters['SKIP']}")
    if counters["SKIP"]:
        print(f"      (output was larger than input)")
    print(f"  Errored   : {counters['ERROR']}")

    if total_before:
        saved = total_before - total_after
        pct = (saved / total_before * 100.0) if total_before else 0.0
        print()
        print(
            f"  Bytes     : {format_bytes(total_before)} -> "
            f"{format_bytes(total_after)}  "
            f"(saved {format_bytes(saved)}, {pct:.1f}%)"
        )
    else:
        print()
        print("  Bytes     : no size changes")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="terser-optimize",
        description=(
            "Minify .js / .mjs / .cjs files in place using terser. "
            "With no paths, the current directory is walked recursively."
        ),
    )
    parser.add_argument(
        "paths", nargs="*", metavar="PATH", help="Files or directories to process (default: current directory)."
    )
    parser.add_argument(
        "-q", "--quiet", action="store_true", help="Do not print terser's own stdout/stderr; only summary lines."
    )
    parser.add_argument("--dry-run", action="store_true", help="Run and validate, but do not modify any files.")

    parser.add_argument(
        "--mangle",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Pass --mangle to terser (default: on). Use --no-mangle to skip.",
    )
    parser.add_argument(
        "--compress",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=("Pass --compress to terser (default: on). Use --no-compress to skip."),
    )
    parser.add_argument(
        "--toplevel",
        action="store_true",
        help=(
            "Pass --toplevel to terser (mangle/compress top-level names). "
            "Requires --mangle or --compress to have any effect."
        ),
    )
    parser.add_argument("--module", action="store_true", help="Pass --module to terser (treat input as an ES module).")
    parser.add_argument(
        "--ecma",
        type=int,
        default=None,
        metavar="N",
        help=(
            "Pass --ecma N to terser (target ECMAScript version, e.g. 5, "
            "2015, 2020). Omitted by default so terser picks its own."
        ),
    )
    parser.add_argument(
        "--terser", default="terser", metavar="PATH", help="Path to the terser executable (default: search PATH)."
    )
    parser.add_argument(
        "--terser-arg",
        action="append",
        default=[],
        metavar="ARG",
        help="Extra argument to pass to terser; may be repeated.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        metavar="SECONDS",
        help=f"Per-file terser timeout (default: {DEFAULT_TIMEOUT:g}s).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    from multiprocessing import Pool

    args = _build_parser().parse_args(argv)

    roots = [Path(p) for p in args.paths] if args.paths else [Path(".")]

    worker = partial(
        process_file,
        terser=args.terser,
        mangle=args.mangle,
        compress=args.compress,
        toplevel=args.toplevel,
        module=args.module,
        ecma=args.ecma,
        extra_args=tuple(args.terser_arg),
        timeout=args.timeout,
        dry_run=args.dry_run,
    )

    counters: dict[str, int] = {"OK": 0, "DRY-RUN": 0, "NOCHG": 0, "SKIP": 0, "ERROR": 0}
    total_before = 0
    total_after = 0

    files = iter_js_files(roots)

    try:
        with Pool(processes=DEFAULT_WORKERS) as pool:
            for result in pool.imap_unordered(worker, files, chunksize=IMAP_CHUNKSIZE):
                if not args.quiet:
                    _emit_terser_output(result)

                tag = _classify(result, args.dry_run)
                counters[tag] += 1

                if tag in ("OK", "DRY-RUN"):
                    total_before += result.original_size
                    total_after += result.new_size

                _print_status(result, tag)
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130

    _print_summary(counters, total_before, total_after)

    return 1 if counters["ERROR"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
