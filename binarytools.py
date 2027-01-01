#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement binarytools.py, a unified Termux toolkit that sorts binary files into a subfolder, sanity-tests executables and quarantines broken ones, verifies shared objects load via ctypes, and batch-strips .so files with backup-and-restore safety.

## Goal

Four subcommands over binary and shared-object files on Android/Termux: sort moves non-text files into a destination folder; sanity runs every ELF executable under a tree and moves failures aside while writing a text report; verify-so loads each .so with ctypes and reports which ones fail (optionally counting symbols with nm); strip removes unneeded symbols from .so files in several selection modes. Optional external binaries: strip (required by strip) and nm (enriches verify-so); both are probed via subprocess and their absence is reported, never crashing the tool.

## Interface

argparse with prog "binarytoolkit.py", description "Unified toolkit: move, sanity-check, verify and strip binaries.", subparsers on dest "command", not required. main(argv: Optional[Sequence[str]] = None) -> int: no subcommand prints help and returns 0 (note: not an error); KeyboardInterrupt prints "Interrupted by user" in yellow and returns 130; otherwise returns the handler's int.

Subcommand flags, exactly:

- sort: positional directory nargs "?" default "."; --dest default "binary"; --recursive store_true; -v/--verbose store_true.
- sanity: positional directory nargs "?" default "."; --err-dir default "err"; --report default str of the user home joined with tmp and err; --workers int default 0 (0 means CPU count, falling back to 4); --timeout float default 2.0.
- verify-so: positional paths nargs "*" (default: current directory, .so files only, non-recursive); --log-file default home joined tmp, apps, soverify.log; --symbols store_true; --timeout float default 10.0 (nm timeout); -v/--verbose store_true.
- strip: nested subparsers on dest "strip_mode", required, with four modes: size (--min-mb float default 1.0), ext (--extensions nargs "+" default [".so", ".so.1", ".so.6"]), exclude (--patterns nargs "+" default ["test", "debug", "profile"]), retry (--max-retries int default 3). Every mode also takes the shared args: positional directory nargs "?" default ".", --strip-cmd default "strip", -v/--verbose, --no-verify.

Module constants: SKIP_DIR_NAMES (a set of directory names pruned during recursive walks: git/hg/svn metadata, __pycache__, node_modules, venvs, tox, mypy and pytest caches, dist, build); MISSING_LIB_PATTERNS (five lowercase substrings identifying dynamic-loader failures: error while loading shared libraries, cannot open shared object file, no such file, not found, failed to load); PROBE_ARGS = ("--help", "-h", "--version", "-v", "--info"); _ANSI maps color names red, green, yellow, cyan, reset to their ANSI escape sequences (CSI 31 m, CSI 32 m, CSI 33 m, CSI 36 m, CSI 0 m).

Public functions and class:

- cprint(msg: str, color: Optional[str] = None) -> None: prints msg wrapped in the color escape only when stdout is a tty and the color is known; otherwise plain print.
- should_skip(path: Path) -> bool: True when any component of the path is in SKIP_DIR_NAMES.
- unique_path(p: Path) -> Path: returns p when it does not exist, otherwise stem.1suffix, stem.2suffix, ... until free.
- iter_files(root: Path, ext: Optional[Sequence[str]] = None, recursive: bool = False) -> Iterator[Path]: a file root yields itself; a nonexistent root yields nothing; recursive mode walks with os.walk pruning SKIP_DIR_NAMES in place; extension filter is a name suffix test; non-recursive mode yields only direct regular-file children.
- is_binary_file(path: Path, chunk: int = 1024) -> bool: True when the first chunk contains a NUL byte or fails UTF-8 decoding; unreadable files are False (treated as text).
- is_elf_binary(path: Path) -> bool: first four bytes equal the ELF magic (7F then the letters E, L, F); unreadable files are False.
- is_shebang_script(path: Path) -> bool: first two bytes are the hash and bang characters.
- setup_logger(log_path: Path, verbose: bool = False) -> None: creates the parent directory, resets loguru, adds a file handler (write mode, UTF-8, level DEBUG when verbose else INFO, format with timestamp, level, message); in verbose mode also adds a stderr DEBUG handler.
- verify_so_load(path: Path) -> tuple[bool, str]: nonexistent file and non-regular files return specific failure strings; otherwise ctypes.CDLL with use_errno loads the object; success reports "ok" or "ok (errno=N)" when errno is set; OSError and any other exception become failure strings.
- count_symbols(path: Path, timeout: float = 10.0) -> tuple[bool, int, str]: runs nm on the path with capture and timeout; missing binary prints an install-binutils hint (False, 0); timeout reports "nm timed out"; nonzero returncode reports the first 200 characters of stderr; success counts non-empty stdout lines, returning (count > 0, count, "ok").
- SoStripper(strip_cmd: str = "strip", verify_ctypes: bool = True, verbose: bool = False): maintains a stats dict with keys total, success, failed, skipped, verified, bytes_saved. process_file(path) -> dict returns {"path", "success", "reason"} plus "before" and "after" byte sizes on success. strip_by_size(root, min_mb) -> dict, strip_by_extension(root, extensions) -> dict, strip_by_exclude(root, patterns) -> dict, strip_with_retry(root, max_retries) -> dict select candidates and delegate to _run(candidates) which processes each file then prints the summary and returns the stats; _report() prints the STRIP SUMMARY block (total, success, failed, skipped, ctypes-verified count, bytes saved with thousands separators). _restore(backup, target) is a static helper that moves the backup over the target, swallowing OSError.
- Command handlers cmd_sort, cmd_sanity, cmd_verify_so, cmd_strip(args) -> int and build_parser() implement the CLI.

## Behavior & Invariants

- sort: resolves the source, resolves a relative --dest against it, creates the destination, then for every iterated file not already inside the destination, binary detection decides the move; each binary is renamed to a unique name in the destination (never overwriting), verbose mode prints an arrow line per move, and OSError on rename prints a red failure message but continues. Final line reports scanned and moved counts. Always returns 0.
- sanity: candidates are files found recursively (skipping .git components and symlinks) that have any execute bit set, are not shebang scripts, and are ELF. No candidates: print a message, write it into the report file, return 0. Testing runs on a ThreadPoolExecutor with the worker count above; each worker probes the executable with each PROBE_ARGS flag (captured output, per-probe timeout). A probe fails when stderr contains a missing-library pattern or the message is otherwise an error; returncode 0 passes; a timeout counts as a pass (the program is alive but interactive); FileNotFoundError and PermissionError produce specific failure strings; an exec-format OSError reports a wrong-architecture message. If every flag probe was inconclusive, one bare run with a one-second timeout decides. Progress prints "[i/N] OK name" or "[i/N] FAIL name" in completion order. Failures are renamed into err-dir (relative err-dir resolves against the scanned root) with unique names; move failures are reported in red. The report file (path expanded for the user) is overwritten with a structured text report: title, directory, tested and failed counts, separator, then per-failure binary path and error line, or an all-success line. Console summary prints failed and success counts, a bullet per failure with the error truncated to 100 characters, and the report location. Exit code is 1 when any binary failed, else 0.
- verify-so: configures the loguru file first; collects inputs (no inputs means current-directory .so files; directories are searched recursively for .so; missing paths warn in yellow); no files found prints a yellow message and returns 0. Each file prints a check or cross line; the cross line carries the failure message; --symbols appends "[N symbols]" or "[error text]" to valid files. Summary block reports total, valid, and error counts, lists error files, and ends with completion and log-location lines. Exit code 1 when any file failed, else 0.
- strip: SoStripper processes each candidate with a safety protocol that must be preserved: copy the file to a sibling .bak backup first; run strip-cmd with the strip-unneeded flag and a 60-second timeout; any failure (nonzero exit, missing strip binary, timeout, OSError) restores the backup over the target and records a failure reason (strip stderr truncated to 200 characters, or a specific not-found / timed-out message); after a successful strip, when verification is enabled the file must load via ctypes or the backup is restored and the file counted failed (verified counter increments on pass); on success the backup is deleted, bytes saved accumulate as the non-negative size difference, and verbose mode prints a check line with before and after byte counts and the percentage saved. Non-regular files count as skipped. Selection: size mode uses .so files at least min_mb megabytes (threshold in bytes) recursively; ext mode walks each requested extension deduplicating in order; exclude mode takes .so files whose name contains none of the exclusion substrings; retry mode re-attempts each failure up to max-retries times with a one-second pause between attempts (only announced in verbose mode). An unknown strip mode prints a red message and returns 2. cmd_strip returns 1 when any strip attempt failed, else 0.

## Constraints

- ; module starts with from __future__ import annotations.
- Stdlib modules: argparse, ctypes, os, pathlib, shutil, subprocess, sys, time, typing; concurrent.futures imported locally by the sanity handler.
- Third-party: loguru only, imported locally inside setup_logger and cmd_verify_so; every other handler must work without it.
- Keep the probe-args table, the missing-library pattern list, the skip-dir pruning, and the backup-restore-before-delete strip safety flow exactly as specified; these are the tested behaviors of the tool.

## Spec Gaps

- The retry mode's progress line prints the attempt index against max_retries minus one, which slightly mislabels later retries; preserve the one-second pause semantics and the retry loop bounds, exact wording is flexible.
"""

from __future__ import annotations
import argparse
import ctypes
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Iterable, Iterator, Optional, Sequence, Tuple


SKIP_DIR_NAMES = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
    "dist",
    "build",
}

MISSING_LIB_PATTERNS = (
    "error while loading shared libraries",
    "cannot open shared object file",
    "no such file",
    "not found",
    "failed to load",
)

PROBE_ARGS = ("--help", "-h", "--version", "-v", "--info")

_ANSI = {"red": "\033[31m", "green": "\033[32m", "yellow": "\033[33m", "cyan": "\033[36m", "reset": "\033[0m"}


def cprint(msg: str, color: Optional[str] = None) -> None:
    if color and sys.stdout.isatty() and color in _ANSI:
        print(f"{_ANSI[color]}{msg}{_ANSI['reset']}")
    else:
        print(msg)


def should_skip(path: Path) -> bool:
    return any(part in SKIP_DIR_NAMES for part in path.parts)


def unique_path(p: Path) -> Path:
    if not p.exists():
        return p
    i = 1
    while True:
        cand = p.with_name(f"{p.stem}.{i}{p.suffix}")
        if not cand.exists():
            return cand
        i += 1


def iter_files(root: Path, ext: Optional[Sequence[str]] = None, recursive: bool = False) -> Iterator[Path]:
    if root.is_file():
        yield root
        return

    if not root.is_dir():
        return

    if recursive:
        for dirpath, dirnames, filenames in os.walk(root):
            # prune in-place
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIR_NAMES]
            base = Path(dirpath)
            for name in filenames:
                p = base / name
                if ext and not any(name.endswith(e) for e in ext):
                    continue
                yield p
    else:
        for p in root.iterdir():
            if not p.is_file():
                continue
            if ext and not any(p.name.endswith(e) for e in ext):
                continue
            yield p


def is_binary_file(path: Path, chunk: int = 1024) -> bool:
    try:
        with path.open("rb") as fh:
            head = fh.read(chunk)
    except OSError:
        return False
    if b"\x00" in head:
        return True
    try:
        head.decode("utf-8")
        return False
    except UnicodeDecodeError:
        return True


def is_elf_binary(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return fh.read(4) == b"\x7fELF"
    except OSError:
        return False


def is_shebang_script(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return fh.read(2) == b"#!"
    except OSError:
        return False


def setup_logger(log_path: Path, verbose: bool = False) -> None:
    from loguru import logger

    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger.remove()
    logger.add(
        log_path,
        mode="w",
        encoding="utf-8",
        level="DEBUG" if verbose else "INFO",
        format="{time:YYYY-MM-DD HH:mm:ss} [{level}] {message}",
    )
    if verbose:
        logger.add(sys.stderr, level="DEBUG", format="[{level}] {message}")


def verify_so_load(path: Path) -> tuple[bool, str]:
    if not path.exists():
        return False, "File does not exist"
    if not path.is_file():
        return False, "Not a regular file"
    try:
        ctypes.CDLL(str(path), use_errno=True)
        errno = ctypes.get_errno()
        return True, f"ok (errno={errno})" if errno else "ok"
    except OSError as e:
        return False, f"OSError: {e}"
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"


def count_symbols(path: Path, timeout: float = 10.0) -> tuple[bool, int, str]:
    try:
        res = subprocess.run(["nm", str(path)], capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        return False, 0, "'nm' not found — install binutils for symbol analysis"
    except subprocess.TimeoutExpired:
        return False, 0, "nm timed out"
    except Exception as e:  # noqa: BLE001
        return False, 0, f"nm error: {e}"
    if res.returncode != 0:
        return False, 0, res.stderr.strip()[:200]
    lines = [ln for ln in res.stdout.splitlines() if ln.strip()]
    return len(lines) > 0, len(lines), "ok"


def cmd_sort(args: argparse.Namespace) -> int:
    src = Path(args.directory).resolve()
    dst = Path(args.dest)
    if not dst.is_absolute():
        dst = src / dst
    dst.mkdir(parents=True, exist_ok=True)

    moved = 0
    scanned = 0
    for f in iter_files(src, recursive=args.recursive):
        if dst in f.parents or f.parent == dst:
            continue
        scanned += 1
        if is_binary_file(f):
            target = unique_path(dst / f.name)
            try:
                f.rename(target)
                moved += 1
                if args.verbose:
                    print(f"  → {f.name}")
            except OSError as e:
                cprint(f"  ! failed to move {f}: {e}", "red")

    print(f"Scanned {scanned} file(s); moved {moved} binary file(s) to {dst}")
    return 0


def _test_executable(path: Path, timeout: float) -> tuple[Path, Optional[str]]:
    for probe in PROBE_ARGS:
        try:
            res = subprocess.run([str(path), probe], capture_output=True, text=True, timeout=timeout)
            if res.stderr:
                low = res.stderr.lower()
                if any(p in low for p in MISSING_LIB_PATTERNS):
                    return path, res.stderr.strip()[:200]
            if res.returncode == 0:
                return path, None
        except subprocess.TimeoutExpired:
            return path, None
        except FileNotFoundError:
            return path, "File not found"
        except PermissionError:
            return path, "Permission denied"
        except OSError as e:
            if "exec format error" in str(e).lower():
                return path, "Exec format error (wrong architecture)"
            return path, str(e)

    try:
        res = subprocess.run([str(path)], capture_output=True, text=True, timeout=1.0)
        if res.stderr:
            low = res.stderr.lower()
            if any(p in low for p in MISSING_LIB_PATTERNS):
                return path, res.stderr.strip()[:200]
        return path, None
    except subprocess.TimeoutExpired:
        return path, None
    except Exception as e:  # noqa: BLE001
        return path, str(e)[:200]


def _collect_testable_executables(root: Path) -> list[Path]:
    out: list[Path] = []
    for p in iter_files(root, recursive=True):
        if ".git" in p.parts or p.is_symlink():
            continue
        if not p.is_file():
            continue
        try:
            mode = p.stat().st_mode
        except OSError:
            continue
        if not (mode & 0o111):
            continue
        if is_shebang_script(p):
            continue
        if not is_elf_binary(p):
            continue
        out.append(p)
    return out


def cmd_sanity(args: argparse.Namespace) -> int:
    import concurrent.futures as _futures

    root = Path(args.directory).resolve()
    err_dir = Path(args.err_dir)
    if not err_dir.is_absolute():
        err_dir = root / err_dir

    report = Path(args.report).expanduser()
    report.parent.mkdir(parents=True, exist_ok=True)

    candidates = _collect_testable_executables(root)
    if not candidates:
        msg = f"No executable binaries found in {root}"
        print(msg)
        report.write_text(msg + "\n", encoding="utf-8")
        return 0

    print(f"Found {len(candidates)} binaries to test")
    print("Testing binaries in parallel...")

    workers = args.workers or (os.cpu_count() or 4)
    failures: list[tuple[Path, str]] = []

    with _futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(_test_executable, p, args.timeout): p for p in candidates}
        for i, fut in enumerate(_futures.as_completed(futs), 1):
            src = futs[fut]
            try:
                path, err = fut.result()
            except Exception as e:  # noqa: BLE001
                path, err = src, f"Test exception: {str(e)[:100]}"
            if err:
                failures.append((path, err))
                print(f"  [{i}/{len(candidates)}] FAIL {path.name}")
            else:
                print(f"  [{i}/{len(candidates)}] OK   {path.name}")

    if failures:
        err_dir.mkdir(parents=True, exist_ok=True)
        for path, _ in failures:
            target = unique_path(err_dir / path.name)
            try:
                path.rename(target)
            except OSError as e:
                cprint(f"  ! could not move {path}: {e}", "red")

    lines = [
        "Binary Analysis Results",
        f"Directory: {root}",
        f"Total binaries tested: {len(candidates)}",
        f"Failed binaries: {len(failures)}",
        "=" * 40,
    ]
    if failures:
        for path, err in failures:
            lines += [f"Binary: {path}", f"Error: {err}", "-" * 40]
    else:
        lines.append("All binaries tested successfully!")
    report.write_text("\n".join(lines), encoding="utf-8")

    print("\n" + "=" * 35)
    print(f"Failed:  {len(failures)}")
    print(f"Success: {len(candidates) - len(failures)}")
    if failures:
        for path, err in failures:
            print(f"  • {path.name}")
            print(f"    → {err[:100]}")
    else:
        print("\nAll binaries are working correctly!")
    print(f"Report written to: {report}")
    print("-" * 40)
    return 1 if failures else 0


def _collect_so_files(inputs: Sequence[str]) -> list[Path]:
    if not inputs:
        return list(iter_files(Path.cwd(), ext=[".so"]))
    out: list[Path] = []
    for raw in inputs:
        p = Path(raw)
        if p.is_file():
            out.append(p)
        elif p.is_dir():
            out.extend(iter_files(p, ext=[".so"], recursive=True))
        else:
            cprint(f"Warning: {p} does not exist", "yellow")
    return out


def cmd_verify_so(args: argparse.Namespace) -> int:
    from loguru import logger

    log_path = Path(args.log_file).expanduser()
    setup_logger(log_path, verbose=args.verbose)

    files = _collect_so_files(args.paths)
    if not files:
        cprint("No .so files found to verify", "yellow")
        return 0

    print(f"\nVerifying {len(files)} shared object file(s)...\n")
    valid = 0
    bad: list[Path] = []

    for so in files:
        ok, msg = verify_so_load(so)
        if ok:
            valid += 1
            note = ""
            if args.symbols:
                has, count, note = count_symbols(so, timeout=args.timeout)
                note = f" [{count} symbols]" if has else f" [{note}]"
            print(f"  ✓ {so}{note}")
            logger.debug(f"{so}: valid {note}")
        else:
            bad.append(so)
            print(f"  ✗ {so}: {msg}")
            logger.error(f"{so}: {msg}")

    print("\n" + "=" * 40)
    print("VERIFICATION SUMMARY")
    print("=" * 40)
    print(f"Total files checked: {len(files)}")
    print(f"✓ Valid files:       {valid}")
    print(f"✗ Files with errors: {len(bad)}")
    if bad:
        print("\n" + "=" * 40)
        print("FILES WITH ERRORS:")
        print("=" * 40)
        for b in bad:
            print(f"  ✗ {b}")
    print(f"Verification complete: {valid} valid, {len(bad)} errors")
    print(f"Log: {log_path}")
    return 1 if bad else 0


class SoStripper:
    def __init__(self, strip_cmd: str = "strip", verify_ctypes: bool = True, verbose: bool = False) -> None:
        self.strip_cmd = strip_cmd
        self.verify_ctypes = verify_ctypes
        self.verbose = verbose
        self.stats = {"total": 0, "success": 0, "failed": 0, "skipped": 0, "verified": 0, "bytes_saved": 0}

    def process_file(self, path: Path) -> dict:
        self.stats["total"] += 1
        result: dict = {"path": path, "success": False, "reason": ""}

        if not path.is_file():
            self.stats["skipped"] += 1
            result["reason"] = "not a regular file"
            return result

        try:
            before = path.stat().st_size
        except OSError as e:
            self.stats["failed"] += 1
            result["reason"] = str(e)
            return result

        backup = path.with_name(path.name + ".bak")
        try:
            shutil.copy2(path, backup)
        except OSError as e:
            self.stats["failed"] += 1
            result["reason"] = f"backup failed: {e}"
            return result

        try:
            proc = subprocess.run(
                [self.strip_cmd, "--strip-unneeded", str(path)], capture_output=True, text=True, timeout=60
            )
            if proc.returncode != 0:
                self._restore(backup, path)
                self.stats["failed"] += 1
                result["reason"] = (proc.stderr or "strip failed").strip()[:200]
                return result
        except FileNotFoundError:
            self._restore(backup, path)
            self.stats["failed"] += 1
            result["reason"] = f"'{self.strip_cmd}' not found (install binutils)"
            return result
        except subprocess.TimeoutExpired:
            self._restore(backup, path)
            self.stats["failed"] += 1
            result["reason"] = "strip timed out"
            return result
        except OSError as e:
            self._restore(backup, path)
            self.stats["failed"] += 1
            result["reason"] = str(e)
            return result

        if self.verify_ctypes:
            ok, msg = verify_so_load(path)
            if not ok:
                self._restore(backup, path)
                self.stats["failed"] += 1
                result["reason"] = f"ctypes verify failed: {msg}"
                return result
            self.stats["verified"] += 1

        try:
            after = path.stat().st_size
        except OSError:
            after = before

        backup.unlink(missing_ok=True)
        self.stats["success"] += 1
        self.stats["bytes_saved"] += max(0, before - after)

        result.update(success=True, before=before, after=after)
        if self.verbose:
            pct = (before - after) / before * 100 if before else 0.0
            print(f"  ✓ {path.name}  {before} → {after} bytes (-{pct:.1f}%)")
        return result

    @staticmethod
    def _restore(backup: Path, target: Path) -> None:
        try:
            if backup.exists():
                shutil.move(str(backup), str(target))
        except OSError:
            pass

    def strip_by_size(self, root: Path, min_mb: float) -> dict:
        print(f"\nStripping .so files larger than {min_mb} MB under {root} ...")
        threshold = int(min_mb * 1024 * 1024)
        candidates = [f for f in iter_files(root, ext=[".so"], recursive=True) if f.stat().st_size >= threshold]
        return self._run(candidates)

    def strip_by_extension(self, root: Path, extensions: Sequence[str]) -> dict:
        print(f"\nStripping .so files with extensions {list(extensions)} under {root} ...")
        seen: set[Path] = set()
        candidates: list[Path] = []
        for ext in extensions:
            for f in iter_files(root, ext=[ext], recursive=True):
                if f not in seen:
                    seen.add(f)
                    candidates.append(f)
        return self._run(candidates)

    def strip_by_exclude(self, root: Path, patterns: Sequence[str]) -> dict:
        print(f"\nStripping .so files under {root} (excluding {list(patterns)}) ...")
        candidates = [
            f for f in iter_files(root, ext=[".so"], recursive=True) if not any(pat in f.name for pat in patterns)
        ]
        return self._run(candidates)

    def strip_with_retry(self, root: Path, max_retries: int) -> dict:
        print(f"\nStripping with retry logic (max {max_retries} attempts) under {root} ...")
        candidates = list(iter_files(root, ext=[".so"], recursive=True))
        for path in candidates:
            for attempt in range(max_retries):
                res = self.process_file(path)
                if res["success"]:
                    break
                if attempt < max_retries - 1 and self.verbose:
                    print(f"  Retry {attempt + 1}/{max_retries - 1} for {path.name}")
                    time.sleep(1)
        self._report()
        return self.stats

    def _run(self, candidates: Sequence[Path]) -> dict:
        for path in candidates:
            self.process_file(path)
        self._report()
        return self.stats

    def _report(self) -> None:
        s = self.stats
        print("\n" + "=" * 40)
        print("STRIP SUMMARY")
        print("=" * 40)
        print(f"Total:   {s['total']}")
        print(f"Success: {s['success']}")
        print(f"Failed:  {s['failed']}")
        print(f"Skipped: {s['skipped']}")
        print(f"Verified via ctypes: {s['verified']}")
        print(f"Bytes saved: {s['bytes_saved']:,}")


def _strip_common_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("directory", nargs="?", default=".", help="Root directory to scan (default: cwd)")
    p.add_argument("--strip-cmd", default="strip", help="Strip executable to invoke (default: strip)")
    p.add_argument("-v", "--verbose", action="store_true", help="Print per-file progress")
    p.add_argument("--no-verify", action="store_true", help="Skip ctypes verification after stripping")


def cmd_strip(args: argparse.Namespace) -> int:
    root = Path(args.directory).resolve()
    stripper = SoStripper(strip_cmd=args.strip_cmd, verify_ctypes=not args.no_verify, verbose=args.verbose)

    if args.strip_mode == "size":
        stripper.strip_by_size(root, args.min_mb)
    elif args.strip_mode == "ext":
        stripper.strip_by_extension(root, args.extensions)
    elif args.strip_mode == "exclude":
        stripper.strip_by_exclude(root, args.patterns)
    elif args.strip_mode == "retry":
        stripper.strip_with_retry(root, args.max_retries)
    else:
        cprint("Unknown strip mode", "red")
        return 2

    return 1 if stripper.stats["failed"] else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="binarytoolkit.py", description="Unified toolkit: move, sanity-check, verify and strip binaries."
    )
    sub = parser.add_subparsers(dest="command", required=False)

    p_sort = sub.add_parser("sort", help="Move binary files into a subfolder")
    p_sort.add_argument("directory", nargs="?", default=".", help="Directory to scan (default: cwd)")
    p_sort.add_argument("--dest", default="binary", help="Destination subfolder (default: binary)")
    p_sort.add_argument("--recursive", action="store_true", help="Descend into subdirectories")
    p_sort.add_argument("-v", "--verbose", action="store_true")
    p_sort.set_defaults(func=cmd_sort)

    p_sanity = sub.add_parser("sanity", help="Test executables and move broken ones aside")
    p_sanity.add_argument("directory", nargs="?", default=".", help="Directory to scan (default: cwd)")
    p_sanity.add_argument("--err-dir", default="err", help="Folder for failed binaries (default: err)")
    p_sanity.add_argument(
        "--report", default=str(Path.home() / "tmp" / "err"), help="Report file path (default: ~/tmp/err)"
    )
    p_sanity.add_argument("--workers", type=int, default=0, help="Thread pool size (0 = CPU count)")
    p_sanity.add_argument("--timeout", type=float, default=2.0, help="Per-probe timeout in seconds (default: 2.0)")
    p_sanity.set_defaults(func=cmd_sanity)

    p_ver = sub.add_parser("verify-so", help="Verify .so files load via ctypes")
    p_ver.add_argument("paths", nargs="*", help="Files or directories (default: cwd, *.so only)")
    p_ver.add_argument("--log-file", default=str(Path.home() / "tmp" / "apps" / "soverify.log"), help="Log file path")
    p_ver.add_argument("--symbols", action="store_true", help="Also count symbols via nm")
    p_ver.add_argument("--timeout", type=float, default=10.0, help="nm timeout in seconds (default: 10)")
    p_ver.add_argument("-v", "--verbose", action="store_true")
    p_ver.set_defaults(func=cmd_verify_so)

    p_strip = sub.add_parser("strip", help="Batch-strip .so files")
    strip_sub = p_strip.add_subparsers(dest="strip_mode", required=True)

    p_size = strip_sub.add_parser("size", help="Strip by minimum size")
    p_size.add_argument("--min-mb", type=float, default=1.0, help="Minimum size in MB (default: 1.0)")
    _strip_common_args(p_size)

    p_ext = strip_sub.add_parser("ext", help="Strip by extension list")
    p_ext.add_argument("--extensions", nargs="+", default=[".so", ".so.1", ".so.6"], help="Extensions to match")
    _strip_common_args(p_ext)

    p_exc = strip_sub.add_parser("exclude", help="Strip, excluding patterns")
    p_exc.add_argument(
        "--patterns", nargs="+", default=["test", "debug", "profile"], help="Filename substrings to exclude"
    )
    _strip_common_args(p_exc)

    p_ret = strip_sub.add_parser("retry", help="Strip with retry on failure")
    p_ret.add_argument("--max-retries", type=int, default=3, help="Maximum attempts per file (default: 3)")
    _strip_common_args(p_ret)

    p_strip.set_defaults(func=cmd_strip)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    try:
        return args.func(args)
    except KeyboardInterrupt:
        cprint("\nInterrupted by user", color="yellow")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
