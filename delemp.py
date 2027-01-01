#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a parallel in-place cleaner that strips whitespace-only lines from text files selected by CLI args, globs or directory walks, reporting per-file byte deltas and a net total via rich.

## Goal
Given file, directory or glob arguments (default "."), collect non-binary text files, remove every line that contains only whitespace while keeping all other bytes exactly, rewrite atomically, and print an aligned per-file report plus a net space summary. There is no argparse: arguments come from sys.argv[1:].

## Interface
Constants: console = rich Console(); PROBE_BYTES = 8192; GLOB_CHARS = frozenset("*?[").
Functions:
- warn(msg: str) -> None — prints msg as a yellow rich Text.
- get_files(root: Path) -> list[Path] — iterative os.scandir walk skipping symlinks, directory names in dh.SKIP_DIRS and binary files (dh.is_binary); sorted result; per-entry OSError ignored.
- collect_targets(args: list[str]) -> list[Path]
- process_file(path: str) -> tuple[str, int, str | None] — (name, byte delta, error).
- human(n: int) -> str
- _drain(pool, func, paths: list[str], reporter: Reporter) -> None
- run_parallel(func, files: list[Path]) -> None
- main() -> None
Class Reporter: class attribute NUM_W = 12; __init__(self, names: list[str]) -> None; name_width(self) -> int; add(self, key: str, name: str, delta: int, err: str | None) -> None; summary(self) -> None.

## Behavior & Invariants
- collect_targets: each argument (default ["."]) expands through glob.glob(recursive=True, sorted) only when the literal path does not exist and the argument contains any of the characters * ? [; unmatched arguments warn "No match: {arg}"; nonexistent or symlinked matches warn "Skipped: {match}"; directories expand via get_files; files are accepted only when not binary; results are de-duplicated by resolved path preserving first-seen order.
- process_file: split with keepends, drop lines whose strip() is empty, delta = new length minus original length; delta 0 returns (name, 0, None) without writing; otherwise write to a temp file ".{name}.tmp" in the same directory, copy the original mode onto it, then os.replace over the original (atomic swap); OSError removes the temp file and returns (name, 0, str(exc)).
- human: absolute value walked through B, KiB, MiB, GiB dividing by 1024; B renders as an integer plus " B", other units with one decimal.
- Reporter: tracks total, longest name, and index column width from "[{total}/{total}]"; name_width is max(8, min(longest, console width minus index width minus 12 minus 8)). add() prints errors in red as "[{i}/{N}]    {name}    error: {err}"; otherwise a line of "[{i}/{N}]" left-justified, four spaces, the name (truncated with an ellipsis) left-justified, four spaces, then the delta right-justified in 12 columns styled green for positive, yellow for negative, dim for zero (zero prints as "0"). summary(): a rule, then "Total space freed: {n:,} bytes ({human(net)})" bold green when net is negative, "Total space occupied more: {n:,} bytes ({human(net)})" bold red when positive, "No size change." dim otherwise, and a dim "{count} files processed, {errors} errors".
- _drain: submit every path, iterate as_completed feeding reporter.add; on any exception cancel all futures and re-raise.
- run_parallel: no files warns "No text files to process."; otherwise workers = min(cpu_count or 1, file count) and print "Processing {n} files with up to {w} workers" bold. On Python 3.14 or newer try InterpreterPoolExecutor first, warning "Interpreter pool failed ({exc!r}); falling back to process pool" on failure; paths not yet recorded as done are then processed with ProcessPoolExecutor (which is always used below 3.14). Finish with reporter.summary().

## Constraints
Shebang; from __future__ import annotations; stdlib contextlib, glob, os, pathlib, shutil, sys; concurrent.futures and rich.text imported lazily. Third-party rich (Console, Text). dh: SKIP_DIRS (directory names to prune), is_binary(path) -> bool.
"""

from __future__ import annotations
import contextlib
import glob
import os
from pathlib import Path
import shutil
import sys

from dh import SKIP_DIRS, is_binary
from rich.console import Console


console = Console()
PROBE_BYTES = 8192
GLOB_CHARS = frozenset("*?[")


def warn(msg: str) -> None:
    from rich.text import Text

    console.print(Text(msg, style="yellow"))


def get_files(root: Path) -> list[Path]:
    """Walk root iteratively with os.scandir, skipping symlinks, SKIP_DIRS and binaries."""
    found: list[Path] = []
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if entry.name not in SKIP_DIRS:
                                stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            path = Path(entry.path)
                            if not is_binary(path):
                                found.append(path)
                    except OSError:
                        continue
        except OSError:
            continue
    return sorted(found)


def collect_targets(args: list[str]) -> list[Path]:
    """Expand CLI args (files, dirs, globs). No args means recurse into '.'."""
    targets: list[Path] = []
    seen: set[Path] = set()
    for arg in args or ["."]:
        literal = Path(arg)
        if not literal.exists() and GLOB_CHARS & set(arg):
            matches = [Path(m) for m in sorted(glob.glob(arg, recursive=True))]
        else:
            matches = [literal]
        if not matches:
            warn(f"No match: {arg}")
            continue
        for match in matches:
            if not match.exists() or match.is_symlink():
                warn(f"Skipped: {match}")
                continue
            if match.is_dir():
                candidates = get_files(match)
            elif not is_binary(match):
                candidates = [match]
            else:
                candidates = []
            for candidate in candidates:
                key = candidate.resolve()
                if key not in seen:
                    seen.add(key)
                    targets.append(candidate)
    return targets


def process_file(path: str) -> tuple[str, int, str | None]:
    """Remove whitespace-only lines in place. Returns (name, byte_delta, error)."""
    p = Path(path)
    tmp: Path | None = None
    try:
        original = p.read_bytes()
        updated = b"".join(line for line in original.splitlines(keepends=True) if line.strip())
        delta = len(updated) - len(original)
        if delta == 0:
            return p.name, 0, None
        tmp = p.with_name(f".{p.name}.tmp")
        tmp.write_bytes(updated)
        shutil.copymode(p, tmp)
        os.replace(tmp, p)  # atomic swap, never leaves a half-written file
        return p.name, delta, None
    except OSError as exc:
        if tmp is not None:
            with contextlib.suppress(OSError):
                tmp.unlink()
        return p.name, 0, str(exc)


def human(n: int) -> str:
    size = float(abs(n))
    for unit in ("B", "KiB", "MiB", "GiB"):
        if size < 1024 or unit == "GiB":
            return f"{int(size)} B" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GiB"


class Reporter:
    NUM_W = 12

    def __init__(self, names: list[str]) -> None:
        self.total = len(names)
        self.longest = max(len(n) for n in names)
        self.idx_w = len(f"[{self.total}/{self.total}]")
        self.done: set[str] = set()
        self.count = 0
        self.net = 0
        self.errors = 0

    def name_width(self) -> int:
        spare = console.width - self.idx_w - self.NUM_W - 8  # 4 gaps of 4 spaces
        return max(8, min(self.longest, spare))

    def add(self, key: str, name: str, delta: int, err: str | None) -> None:
        from rich.text import Text

        self.done.add(key)
        self.count += 1
        if err is not None:
            self.errors += 1
            console.print(Text(f"[{self.count}/{self.total}]    {name}    error: {err}", style="red"))
            return
        self.net += delta
        width = self.name_width()
        shown = name if len(name) <= width else name[: width - 1] + "…"
        num = f"{delta:+d}" if delta else "0"
        style = "green" if delta > 0 else "yellow" if delta < 0 else "dim"
        line = Text()
        line.append(f"[{self.count}/{self.total}]".ljust(self.idx_w))
        line.append("    ")
        line.append(shown.ljust(width))
        line.append("    ")
        line.append(num.rjust(self.NUM_W), style=style)
        console.print(line)

    def summary(self) -> None:
        from rich.text import Text

        console.rule()
        if self.net < 0:
            msg = f"Total space freed: {-self.net:,} bytes ({human(self.net)})"
            style = "bold green"
        elif self.net > 0:
            msg = f"Total space occupied more: {self.net:,} bytes ({human(self.net)})"
            style = "bold red"
        else:
            msg, style = "No size change.", "dim"
        console.print(Text(msg, style=style))
        console.print(Text(f"{self.count} files processed, {self.errors} errors", style="dim"))


def _drain(pool, func, paths: list[str], reporter: Reporter) -> None:
    from concurrent.futures import as_completed

    futures = {pool.submit(func, p): p for p in paths}
    try:
        for fut in as_completed(futures):
            name, delta, err = fut.result()
            reporter.add(futures[fut], name, delta, err)
    except BaseException:
        for fut in futures:
            fut.cancel()
        raise


def run_parallel(func, files: list[Path]) -> None:
    from concurrent.futures import InterpreterPoolExecutor, ProcessPoolExecutor
    from rich.text import Text

    if not files:
        warn("No text files to process.")
        return
    pending = [str(f) for f in files]
    reporter = Reporter([f.name for f in files])
    workers = min(os.cpu_count() or 1, len(pending))
    console.print(Text(f"Processing {len(pending)} files with up to {workers} workers", style="bold"))
    if sys.version_info >= (3, 14):
        try:
            with InterpreterPoolExecutor(max_workers=workers) as pool:
                _drain(pool, func, pending, reporter)
        except Exception as exc:
            warn(f"Interpreter pool failed ({exc!r}); falling back to process pool")
    remaining = [p for p in pending if p not in reporter.done]
    if remaining:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            _drain(pool, func, remaining, reporter)
    reporter.summary()


def main() -> None:
    files = collect_targets(sys.argv[1:])
    run_parallel(process_file, files)


if __name__ == "__main__":
    main()
