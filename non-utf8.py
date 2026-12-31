#!/data/data/com.termux/files/usr/bin/env python
"""
Recursively scan '.' for text-based files not in UTF-8 encoding.

Uses:
  * pathlib               – recursive file discovery
  * binaryornot           – binary-file detection
  * ThreadPoolExecutor    – parallel processing
  * rich.progress         – progress reporting
  * charset_normalizer    – encoding detection (only needed with --convert)

Example:
    python scan_utf8.py              # report only
    python scan_utf8.py --convert    # report + convert in place
    python scan_utf8.py -c -j 8      # 8 workers
"""

from __future__ import annotations

import argparse
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import NamedTuple

from binaryornot.check import is_binary
from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)

try:
    from charset_normalizer import from_bytes as _detect_from_bytes
except ImportError:  # pragma: no cover - optional
    _detect_from_bytes = None


console = Console()


# --------------------------------------------------------------------------- #
# Result type
# --------------------------------------------------------------------------- #
class FileResult(NamedTuple):
    path: Path
    status: str          # ok | not_utf8 | converted | binary | error
    detail: str = ""


# --------------------------------------------------------------------------- #
# Worker
# --------------------------------------------------------------------------- #
def _is_utf8(path: Path) -> bool:
    """True if the file's bytes decode cleanly as UTF-8."""
    data = path.read_bytes()
    try:
        data.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def _detect_encoding(data: bytes) -> str | None:
    """Detect the encoding of raw bytes, or None if it cannot be determined."""
    if _detect_from_bytes is None:
        return None
    best = _detect_from_bytes(data).best()
    return best.encoding if best is not None else None


def process_file(path: Path, convert: bool) -> FileResult:
    """Inspect (and optionally convert) a single file."""
    try:
        if is_binary(str(path)):
            return FileResult(path, "binary")

        if _is_utf8(path):
            return FileResult(path, "ok")

        if not convert:
            return FileResult(path, "not_utf8")

        # Convert non-UTF-8 file to UTF-8 in place.
        raw = path.read_bytes()
        encoding = _detect_encoding(raw)
        if encoding is None:
            return FileResult(path, "error", "encoding could not be detected")

        try:
            text = raw.decode(encoding)
        except (UnicodeDecodeError, LookupError) as exc:
            return FileResult(path, "error", f"decode failed ({encoding}): {exc}")

        path.write_text(text, encoding="utf-8")
        return FileResult(path, "converted", f"from {encoding}")

    except OSError as exc:
        return FileResult(path, "error", str(exc))


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> int:
    parser = argparse.ArgumentParser(
        description="Report (and optionally convert) text files not in UTF-8.",
    )
    parser.add_argument(
        "-c", "--convert",
        action="store_true",
        help="Convert non-UTF-8 text files to UTF-8 in place.",
    )
    parser.add_argument(
        "-j", "--jobs",
        type=int,
        default=os.cpu_count() or 4,
        help="Number of parallel worker threads (default: CPU count).",
    )
    args = parser.parse_args()

    if args.convert and _detect_from_bytes is None:
        console.print(
            "[red]charset_normalizer is required for --convert "
            "(pip install charset-normalizer).[/red]"
        )
        return 2

    root = Path(".")
    files = [p for p in root.rglob("*") if p.is_file()]

    console.print(f"[bold]Scanning[/bold] {len(files)} files under "
                  f"[cyan]{root.resolve()}[/cyan] "
                  f"with [bold]{args.jobs}[/bold] worker(s)…")

    results: list[FileResult] = []

    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        TimeRemainingColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Processing", total=len(files))

        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            futures = {pool.submit(process_file, f, args.convert): f for f in files}
            for fut in as_completed(futures):
                try:
                    results.append(fut.result())
                except Exception as exc:  # noqa: BLE001
                    results.append(FileResult(futures[fut], "error", str(exc)))
                progress.advance(task)

    # ------------------------------------------------------------------ #
    # Summary
    # ------------------------------------------------------------------ #
    buckets: dict[str, list[FileResult]] = {
        "ok": [], "not_utf8": [], "converted": [], "binary": [], "error": [],
    }
    for r in results:
        buckets.setdefault(r.status, []).append(r)

    console.print()
    console.print(f"[bold]Scanned:[/bold] {len(results)} files")
    console.print(f"  [green]UTF-8 OK       :[/green] {len(buckets['ok'])}")
    console.print(f"  [yellow]Non-UTF-8      :[/yellow] {len(buckets['not_utf8'])}")
    console.print(f"  [cyan]Converted      :[/cyan] {len(buckets['converted'])}")
    console.print(f"  [magenta]Binary skipped :[/magenta] {len(buckets['binary'])}")
    console.print(f"  [red]Errors         :[/red] {len(buckets['error'])}")

    def _show(title: str, colour: str, items: list[FileResult]) -> None:
        if not items:
            return
        console.print(f"\n[bold {colour}]{title}:[/bold {colour}]")
        for r in sorted(items, key=lambda x: str(x.path)):
            suffix = f"  [dim]({r.detail})[/dim]" if r.detail else ""
            console.print(f"  {r.path}{suffix}")

    _show("Non-UTF-8 files", "yellow", buckets["not_utf8"])
    _show("Converted files", "cyan", buckets["converted"])
    _show("Errors", "red", buckets["error"])

    return 1 if (buckets["not_utf8"] or buckets["error"]) else 0


if __name__ == "__main__":
    sys.exit(main())
