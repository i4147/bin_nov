#!/data/data/com.termux/files/usr/bin/env python

"""Report files larger than a threshold, showing paths relative to the scan root.

Usage:
    python big_files.py [THRESHOLD] [ROOT]

THRESHOLD examples: 5MB (default), 500k, 1.5GB, 1048576 (plain bytes)
ROOT defaults to the current working directory.
"""

from __future__ import annotations
from multiprocessing import cpu_count
from pathlib import Path
import re
from typing import Any

from rich.console import Console


console = Console()

DEFAULT_THRESHOLD: str = "5MB"
UNITS: dict[str, int] = {
    "": 1,
    "b": 1,
    "k": 1024,
    "kb": 1024,
    "m": 1024**2,
    "mb": 1024**2,
    "g": 1024**3,
    "gb": 1024**3,
    "t": 1024**4,
    "tb": 1024**4,
}
SIZE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]*)\s*$")


def parse_size(text: str) -> int:
    """Convert strings like '5MB', '500k', '1.5GB' or '1024' into bytes."""
    match = SIZE_RE.match(text)
    if not match or match.group(2).lower() not in UNITS:
        raise ValueError(f"Invalid size: {text!r} (examples: 5MB, 500k, 1.5GB)")
    number, unit = match.groups()
    return int(float(number) * UNITS[unit.lower()])


def human_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{num_bytes} B"


def iter_files(root: Path):
    """Generator walker: yields regular files under root without following symlinks."""
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            entries = list(current.iterdir())
        except OSError:
            continue  # permission denied, vanished directory, etc.
        for entry in entries:
            try:
                if entry.is_symlink():
                    continue
                if entry.is_dir():
                    stack.append(entry)
                elif entry.is_file():
                    yield entry
            except OSError:
                continue


def check_file(args: list[Any]) -> tuple[Path,] | None:
    """Worker: return (relative_path, size) if the file exceeds the threshold."""
    path, root, threshold = args
    try:
        size = path.stat().st_size
    except OSError:
        return None
    if size > threshold:
        return path.relative_to(root), size
    return None


def main() -> None:
    from multiprocessing import Pool
    import sys
    from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
    from rich.table import Table

    threshold_text = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_THRESHOLD
    try:
        threshold = parse_size(threshold_text)
    except ValueError as exc:
        console.print(f"[bold red]{exc}[/bold red]")
        sys.exit(1)

    root = Path(sys.argv[2]) if len(sys.argv) > 2 else Path.cwd()
    root = root.resolve()
    if not root.is_dir():
        console.print(f"[bold red]Not a directory: {root}[/bold red]")
        sys.exit(1)

    results = []
    scanned = 0
    tasks = ((path, root, threshold) for path in iter_files(root))

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        TextColumn("{task.completed} files checked"),
        TimeElapsedColumn(),
        console=console,
        transient=True,
    ) as progress:
        task = progress.add_task(f"Scanning {root}", total=None)
        with Pool(processes=cpu_count()) as pool:
            for hit in pool.imap_unordered(check_file, tasks, chunksize=64):
                scanned += 1
                progress.update(task, completed=scanned)
                if hit is not None:
                    results.append(hit)

    results.sort(key=lambda item: item[1], reverse=True)

    table = Table(title=f"Files larger than {human_size(threshold)}", show_lines=False)
    table.add_column("#", justify="right", style="dim")
    table.add_column("Size", justify="right", style="cyan")
    table.add_column("Relative path", style="green", overflow="fold")

    for index, (rel_path, size) in enumerate(results, start=1):
        table.add_row(str(index), human_size(size), str(rel_path))

    if results:
        console.print(table)
    else:
        console.print(f"[yellow]No files larger than {human_size(threshold)} under {root}[/yellow]")

    console.print(f"\n[bold]{len(results)}[/bold] file(s) matched out of [bold]{scanned}[/bold] scanned (root: {root})")


if __name__ == "__main__":
    main()
