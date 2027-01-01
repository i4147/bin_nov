#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a CLI that walks a directory with bounded depth and prints the top-K largest folders or files in a rich table.

## Goal
Find the biggest footprint items under a required --dir. Two modes: "folder" sums the direct child file sizes of each directory (non-recursive) and "file" ranks individual files. Honors excludes, supports a depth limit, shows a rich spinner while scanning, and prints a ranked table plus total and elapsed time.

## Interface
- argparse, description "Find files/directories with the largest file footprint.": --dir / -d, type=Path, required ("The directory to traverse recursively."); --topk / -k, type=int, default 10 ("Display top K largest items (default: 10)."); --exclude / -e, type=Path, nargs="*", default [] ("Directories or files to ignore.", resolved before comparison); --wordy / -w, store_true ("Output permission warnings and skip notices."); --recur_depth / -r, type=int, default -1 ("Maximum recursion depth (-1 for unlimited)."); --mode / -m, choices ["folder", "file"], default "folder"; -R / --reverse, store_true ("Sort results from smallest to largest instead of largest to smallest.").
- scan_directory(target_dir: Path, exclude_paths: set[Path], wordy: bool = False, max_depth: int = -1, current_depth: int = 0) -> Generator of (dir, subdirs, [(file, size)]): excluded paths are skipped by resolved Path equality; os.scandir with follow_symlinks=False (symlinks are neither counted nor recursed); per-entry stat errors report "[yellow]Warning:[/yellow] Cannot stat {path}: {err}" when wordy; an unreadable directory reports "[red]Error:[/red] Cannot read directory {dir}: {err}" when wordy and yields nothing; recursion stops once current_depth reaches max_depth.
- print_results(items: list[tuple[int, Path]], total_bytes: int, elapsed_time: float, reverse: bool = False) -> None: sorts by size, descending unless reverse; prints the "[bold cyan]Largest Footprint Results[/bold cyan]" header over terminal-width dim rules; each row is the "#rank" left-padded, the fsz-formatted size right-aligned in a 12-character column, and the path left-truncated with a leading ellipsis character when longer than max(20, width - rank width - 12 - 6); footer "Total Tracked Size: {fsz(total)} | Scan finished in {elapsed:.2f}s".
- main() -> None: resolves --dir; a missing path prints "[red]Error:[/red] Path '[bold]{root}[/bold]' does not exist." and exits 1; runs under a rich Status spinner ("Scanning {root}...", updated with the current directory); maintains a min-heap of at most topk (size, path) tuples with heappush and heappushpop so the kept set is the K largest; accumulates total bytes (folder sums in folder mode, every file in file mode); then prints results with args.reverse.

## Behavior & Invariants
- Exclusions compare resolved paths; symlinked entries are never followed or counted.
- The heap keeps exactly min(topk, candidates) entries; equal sizes have no guaranteed display order.

## Constraints
 Stdlib plus rich: a module-level console = Console(), Status imported lazily in main. External dh.fsz(n: int) -> str: human-readable byte-size string (e.g. "1.5 MB") used for every displayed size. Entry: main() under the __main__ guard through SystemExit.
"""

from __future__ import annotations
import argparse
import heapq
import os
from pathlib import Path
import sys
import time
from typing import TYPE_CHECKING, Generator

from dh import fsz
from rich.console import Console


console = Console()


def build_args() -> argparse.Namespace:

    parser = argparse.ArgumentParser(description="Find files/directories with the largest file footprint.")
    parser.add_argument("--dir", "-d", type=Path, required=True, help="The directory to traverse recursively.")
    parser.add_argument("--topk", "-k", type=int, default=10, help="Display top K largest items (default: 10).")
    parser.add_argument("--exclude", "-e", type=Path, nargs="*", default=[], help="Directories or files to ignore.")
    parser.add_argument("--wordy", "-w", action="store_true", help="Output permission warnings and skip notices.")
    parser.add_argument("--recur_depth", "-r", type=int, default=-1, help="Maximum recursion depth (-1 for unlimited).")
    parser.add_argument(
        "--mode",
        "-m",
        choices=["folder", "file"],
        default="folder",
        help="Mode: 'folder' footprint (non-recursive sum) or individual 'file' size.",
    )
    parser.add_argument(
        "-R",
        "--reverse",
        action="store_true",
        help="Sort results from smallest to largest instead of largest to smallest.",
    )
    return parser.parse_args()


def scan_directory(
    target_dir: Path, exclude_paths: set[Path], wordy: bool = False, max_depth: int = -1, current_depth: int = 0
) -> Generator[tuple[Path, list[Path], list[tuple[Path, int]]], None, None]:

    if target_dir in exclude_paths:
        return
    subdirs: list[Path] = []
    files_with_sizes: list[tuple[Path, int]] = []
    try:
        with os.scandir(target_dir) as entries:
            for entry in entries:
                entry_path = Path(entry.path)
                if entry_path in exclude_paths:
                    continue
                try:
                    if entry.is_dir(follow_symlinks=False):
                        subdirs.append(entry_path)
                    elif entry.is_file(follow_symlinks=False):
                        files_with_sizes.append((entry_path, entry.stat().st_size))
                except (PermissionError, OSError) as err:
                    if wordy:
                        console.print(f"[yellow]Warning:[/yellow] Cannot stat {entry_path}: {err}")
    except (PermissionError, OSError) as err:
        if wordy:
            console.print(f"[red]Error:[/red] Cannot read directory {target_dir}: {err}")
        return
    yield target_dir, subdirs, files_with_sizes
    if max_depth == -1 or current_depth < max_depth:
        for subdir in subdirs:
            yield from scan_directory(subdir, exclude_paths, wordy, max_depth, current_depth + 1)


def print_results(items: list[tuple[int, Path]], total_bytes: int, elapsed_time: float, reverse: bool = False) -> None:

    term_width = console.width
    sorted_items = sorted(items, key=lambda x: x[0], reverse=not reverse)
    rank_width = len(str(len(sorted_items))) + 2
    size_width = 12
    path_width = max(20, term_width - rank_width - size_width - 6)
    console.print()
    console.print("[bold cyan]Largest Footprint Results[/bold cyan]")
    console.print("─" * term_width, style="dim")
    for rank, (size, path) in enumerate(sorted_items, 1):
        formatted_size = fsz(size)
        path_str = str(path)
        if len(path_str) > path_width:
            path_str = "…" + path_str[-(path_width - 1) :]
        rank_str = f"#{rank}".ljust(rank_width)
        console.print(
            f"[yellow]{rank_str}[/yellow] "
            f"[bold green]{formatted_size:>{size_width}}[/bold green]  "
            f"[dim]{path_str}[/dim]"
        )
    console.print("─" * term_width, style="dim")
    console.print(
        f"[bold]Total Tracked Size:[/bold] [bold green]{fsz(total_bytes)}[/bold green] | "
        f"[dim]Scan finished in {elapsed_time:.2f}s[/dim]\n"
    )


def main() -> None:

    from rich.status import Status

    args = build_args()
    root_dir: Path = args.dir.resolve()
    if not root_dir.exists():
        console.print(f"[red]Error:[/red] Path '[bold]{root_dir}[/bold]' does not exist.")
        sys.exit(1)
    exclude_paths: set[Path] = {p.resolve() for p in args.exclude}
    min_heap: list[tuple[int, Path]] = []
    total_scanned_bytes = 0
    start_time = time.perf_counter()
    with Status(f"[bold green]Scanning {root_dir}...[/bold green]", console=console) as status:
        for current_dir, _, files in scan_directory(
            root_dir, exclude_paths, wordy=args.wordy, max_depth=args.recur_depth
        ):
            status.update(f"[bold green]Scanning:[/bold green] [dim]{current_dir}[/dim]")
            if args.mode == "folder":
                folder_size = sum(size for _, size in files)
                total_scanned_bytes += folder_size
                if len(min_heap) < args.topk:
                    heapq.heappush(min_heap, (folder_size, current_dir))
                else:
                    heapq.heappushpop(min_heap, (folder_size, current_dir))
            elif args.mode == "file":
                for file_path, file_size in files:
                    total_scanned_bytes += file_size
                    if len(min_heap) < args.topk:
                        heapq.heappush(min_heap, (file_size, file_path))
                    else:
                        heapq.heappushpop(min_heap, (file_size, file_path))
    elapsed_time = time.perf_counter() - start_time
    print_results(min_heap, total_scanned_bytes, elapsed_time, reverse=args.reverse)


if __name__ == "__main__":
    raise SystemExit(main())
