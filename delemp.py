#!/data/data/com.termux/files/usr/bin/env python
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
