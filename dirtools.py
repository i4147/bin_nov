#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement dir_tools, a Termux CLI that analyzes directory contents (reports, charts, du-style listings, tree views) and folderizes files into size- or count-based subdirectories.

## Goal
prog dir_tools.py; eight required subcommands (dest command): info, subdirs, list, tree, split-range, split-count, split-greedy, split-even. The analysis commands are read-only; the four split commands move files into generated subfolders of the scanned directory, with --dry-run previews. matplotlib is needed only for chart output. Exit codes: 0 success (including nothing to do), 1 bad directory or save failures.

## Interface
Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir walk, skips symlinks and heavy dirs (VCS, caches, venvs, node_modules, build/dist/target, IDE dirs); slashed patterns delegate to Path.rglob; unreadable dirs yield nothing.
- human_size(n: int) -> str: negative values gain a minus sign; decimal scaling under 1000 renders as NB, under a million as Nk (integer), then one decimal M, G, T.
- iter_files(root: Path, recursive: bool = True, include_hidden: bool = False, exclude_names: Iterable[str] = ()) -> list[Path]: regular files only, symlinks excluded, dotfiles excluded unless include_hidden, excluded names dropped.
- dir_size(path: Path, include_hidden: bool = False) -> int: recursive file-size sum with the same filters; stat and walk errors swallowed.
- unique_path(p: Path) -> Path: p when free, else stem_1, stem_2, ... keeping the suffix.
- _safe_folder_name(name: str) -> str: removes characters invalid in folder names (angle brackets, colon, double quote, slash, backslash, pipe, question mark, asterisk).
- _files_per_folder(count: int) -> int via _COUNT_THRESHOLDS = ((100, 10), (500, 25), (1000, 50), (5000, 100)) with fallback 200.
- cmd_info, cmd_subdirs, cmd_list, cmd_tree, cmd_split_range, cmd_split_count, cmd_split_greedy, cmd_split_even(args: argparse.Namespace) -> int
- build_parser() -> argparse.ArgumentParser; main(argv: Optional[Sequence[str]] = None) -> int

CLI (every command uses -d/--directory defaulting to "."; split commands add --include-hidden store_true and --dry-run store_true): info: --save-report (metavar PATH), --chart (metavar PATH). subdirs: --chart (bar|pie|circle, default bar), --out (dirinfo.png), --top-n (int, 25, 0 = all), --min-kb (float, 100.0), --dpi (int, 300), --include-hidden. list: only -d. tree: -s/--sizes (store_true), -H/--human-readable (store_true, with --sizes), --dirs-only (store_true), --include-hidden. split-range: --dirs (int, None = auto heuristic). split-count: --dirs (int, 4 when --max-mb absent), --max-mb (float, None; overrides --dirs). split-greedy: only -d plus the shared flags. split-even: --dirs (int, None = auto heuristic).

## Behavior & Invariants
info: walk the resolved directory with rglob counting folders and files, summing sizes per lowercase extension (files without one bucket as the literal string for no-extension). The report prints total size, a sorted list of extensions, file and folder counts, and size-by-extension sorted descending. With --save-report the report is written to that path instead of stdout; an existing target prints that it exists and returns 1, write failures return 1. With --chart a bar chart (skyblue, 12 by 7 inches, rotated tick labels) of positive-size extensions sorted descending is saved to the path; no plottable data prints No data to plot to stderr and returns 0; save failures return 1; the figure is always closed.

subdirs: immediate entries only, symlinks skipped, dotfiles hidden unless --include-hidden; directories contribute their recursive size (honoring the hidden flag), files their byte size. Entries under --min-kb kilobytes are dropped; none remain prints No subdirectories meeting criteria and returns 0. Print each entry as name, human size, percent of total, then a TOTAL line. With --top-n greater than zero, only the largest N are charted and the remainder aggregates into an Other slice. Charts: bar (vertical bars, byte-sized y-axis), pie (percent labels, start angle 140), or circle (donut with 0.4 width wedges); figure 10 by 7, saved at --dpi, figure closed afterward, save failures return 1.

list: immediate entries, symlinks skipped; directory entries show their recursive size, files their own; printed sorted ascending by size as a 25-wide name column followed by a right-aligned 10-wide human size; ANSI escapes color directory names blink bright-blue and file names blink bright-green, and sizes above 1 MiB blink bright-cyan; a colored total size line closes the output.

tree: prints the root name, then a box-drawing tree of the resolved directory; entries sort directories first then case-insensitively by name; connectors are branch glyphs with matching vertical continuation prefixes; visibility hides dotfiles unless --include-hidden, anything under a .git path part, and with --dirs-only non-directories. --sizes appends a bracketed size per entry (raw bytes, or human with -H).

split-range: collect recursive regular files (symlinks and dotfiles filtered per flags) with sizes; none prints No files found and returns 0. Sort ascending by size; folder count is --dirs when positive, else 1 for fewer than two files or a zero size span, else the file count clamped to 100. Partition the sorted sizes into near-equal chunks; each chunk becomes a folder named sanitized min-max human sizes, created with exist_ok; files move into the first bucket whose min-max range contains their size, using unique_path targets (dry-run prints would-move lines instead); unmatched sizes print a no-folder-match line; missing buckets cannot occur since ranges come from the same sorted list, but moves that fail are reported without aborting. Print the moved count on completion.

split-count: same file collection, reporting total files and size; sort ascending by size. With --max-mb, greedily fill chunks that never exceed the byte budget unless the chunk is empty, so one oversized file gets its own folder. Otherwise per-folder count is ceil(files / --dirs) or the _files_per_folder heuristic, and chunks are consecutive slices of the sorted list. Folders are named sanitized min-max of their chunk and printed with file count and total size; files move with collision-free generated names (stem_1.suffix style); move and folder-creation errors are printed and skipped. A completion line with a check mark ends the run.

split-greedy: recursive files excluding any file literally named folderize.py; prints the file and byte totals; bin count comes from capping at max(1000, count / 10) files and max(1 MB, total / 10) bytes per folder, taking the larger requirement, clamped between 2 and 100. Sort files descending by size and greedily assign each to the currently smallest bin (linear scan). Folder names derive from each bin's min-max sizes and are uniquified against existing directory names with numeric suffixes; print a created line per folder, then a summary table of name, file count, and byte size sorted by size, framed by separator rules.

split-even: non-recursive files excluding folderize.py; folder count is --dirs or the auto heuristic (max 2, cap 100, at least 1000 files per folder); the file list is partitioned into consecutive index ranges with the remainder distributed to the first folders; folders are named start_end-index pairs (0-based, inclusive end), uniquified like the other commands; each named slice's files move to unique targets; a summary table of folder names and file counts plus a total-directories line closes the run.

main parses and dispatches directly; handler return values are the exit codes.

## Constraints

- Stdlib: argparse, collections, fnmatch, math, os, pathlib, shutil, sys, typing.
- Third-party: matplotlib.pyplot, imported inside the two chart commands only; describe as used (subplots, bar, pie with wedgeprops, savefig with dpi, close).
- Keep: rglob-based collection with symlink filtering, size-sorted bucket naming from min-max human sizes, unique_path collision avoidance, shutil.move semantics, and dry-run paths that print instead of mutating.

## Known Issues
- In cmd_info and cmd_subdirs the matplotlib import precedes a try/pass/except ImportError guard, so a missing matplotlib raises instead of printing the pip-install hint and returning 2. Correct behavior: perform the import inside the guard, printing the hint to stderr and returning 2 when unavailable.
- cmd_split_greedy reads file sizes without an OSError guard, unlike every other collector; the intended behavior is to skip files that cannot be stat-ed.
"""

from __future__ import annotations
import argparse
from collections import defaultdict
from fnmatch import fnmatchcase
import math
import os
from pathlib import Path
import shutil
import sys
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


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


def human_size(n: int) -> str:
    if n < 0:
        return "-" + human_size(-n)
    if n < 1_000:
        return f"{n}B"
    if n < 1_000_000:
        return f"{n // 1000}k"
    if n < 1_000_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n < 1_000_000_000_000:
        return f"{n / 1_000_000_000:.1f}G"
    return f"{n / 1_000_000_000_000:.1f}T"


def iter_files(
    root: Path, recursive: bool = True, include_hidden: bool = False, exclude_names: Iterable[str] = ()
) -> list[Path]:
    exclude = set(exclude_names)
    it = rglob(root, "*") if recursive else root.glob("*")
    out: list[Path] = []
    for p in it:
        if not p.is_file() or p.is_symlink():
            continue
        if not include_hidden and p.name.startswith("."):
            continue
        if p.name in exclude:
            continue
        out.append(p)
    return out


def dir_size(path: Path, include_hidden: bool = False) -> int:
    total = 0
    try:
        for p in rglob(path, "*"):
            if not p.is_file() or p.is_symlink():
                continue
            if not include_hidden and p.name.startswith("."):
                continue
            try:
                total += p.stat().st_size
            except OSError:
                pass
    except OSError:
        pass
    return total


def unique_path(p: Path) -> Path:
    if not p.exists():
        return p
    stem, suffix = p.stem, p.suffix
    i = 1
    while True:
        cand = p.parent / f"{stem}_{i}{suffix}"
        if not cand.exists():
            return cand
        i += 1


def _safe_folder_name(name: str) -> str:
    return "".join(c for c in name if c not in '<>:"/\\|?*')


def cmd_info(args: argparse.Namespace) -> int:
    import matplotlib.pyplot as plt

    root = Path(args.directory).resolve()
    if not root.is_dir():
        print(f"Error: {root} is not a directory", file=sys.stderr)
        return 1

    total_size = 0
    n_files = 0
    n_dirs = 0
    ext_sizes: dict[str, int] = defaultdict(int)

    for p in rglob(root, "*"):
        if p.is_dir():
            n_dirs += 1
        elif p.is_file():
            n_files += 1
            try:
                sz = p.stat().st_size
            except OSError:
                sz = 0
            total_size += sz
            ext = p.suffix.lower() if p.suffix else "(no extension)"
            ext_sizes[ext] += sz

    lines: list[str] = []
    lines.append(f"Total size: {human_size(total_size)}")
    lines.append("")
    lines.append("File extensions:")
    for ext in sorted(ext_sizes.keys()):
        lines.append(f"- {ext}")
    lines.append("")
    lines.append(f"Number of files: {n_files}")
    lines.append(f"Number of folders: {n_dirs}")
    lines.append("Size by extension:")
    for ext, sz in sorted(ext_sizes.items(), key=lambda x: x[1], reverse=True):
        lines.append(f"  {ext}: {human_size(sz)}")
    report = "\n".join(lines)

    if args.save_report:
        out = Path(args.save_report)
        if out.exists():
            print(f"{out} exists")
            return 1
        try:
            out.write_text(report, encoding="utf-8")
            print(f"Summary saved to {out}")
        except OSError as e:
            print(f"Error saving summary to {out}: {e}", file=sys.stderr)
            return 1
    else:
        print(report)

    if args.chart:
        try:
            pass
        except ImportError:
            print("matplotlib is required for --chart (pip install matplotlib)", file=sys.stderr)
            return 2
        items = sorted(((e, s) for e, s in ext_sizes.items() if s > 0), key=lambda x: x[1], reverse=True)
        if not items:
            print("No data to plot.", file=sys.stderr)
            return 0
        labels, values = zip(*items)
        fig, ax = plt.subplots(figsize=(12, 7))
        ax.bar(labels, values, color="skyblue")
        ax.set_title("Size by File Extension")
        ax.set_xlabel("File Extension")
        ax.set_ylabel("Size (bytes)")
        plt.xticks(rotation=45, ha="right")
        plt.tight_layout()
        try:
            plt.savefig(args.chart)
            print(f"Bar chart saved to {args.chart}")
        except Exception as e:
            print(f"Error saving chart: {e}", file=sys.stderr)
            return 1
        finally:
            plt.close(fig)
    return 0


def cmd_subdirs(args: argparse.Namespace) -> int:
    import matplotlib.pyplot as plt

    root = Path(args.directory).resolve()
    if not root.is_dir():
        print(f"Error: {root} is not a directory", file=sys.stderr)
        return 1

    sizes: dict[str, int] = {}
    try:
        for entry in root.iterdir():
            if entry.is_symlink():
                continue
            if not args.include_hidden and entry.name.startswith("."):
                continue
            if entry.is_dir():
                sizes[entry.name] = dir_size(entry, include_hidden=args.include_hidden)
            elif entry.is_file():
                try:
                    sizes[entry.name] = entry.stat().st_size
                except OSError:
                    continue
    except OSError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    min_bytes = int(args.min_kb * 1024)
    sizes = {k: v for k, v in sizes.items() if v >= min_bytes}
    if not sizes:
        print("No subdirectories meeting criteria.")
        return 0

    total = sum(sizes.values())
    ordered = sorted(sizes.items(), key=lambda kv: kv[1], reverse=True)

    if args.top_n > 0 and len(ordered) > args.top_n:
        top = dict(ordered[: args.top_n])
        other = sum(s for _, s in ordered[args.top_n :])
    else:
        top = dict(ordered)
        other = 0
    if other > 0:
        top["Other"] = other

    labels = list(top.keys())
    values = list(top.values())

    for name, sz in zip(labels, values):
        pct = sz / total * 100 if total else 0.0
        print(f"  {name}: {human_size(sz)} ({pct:.1f}%)")
    print(f"  TOTAL: {human_size(total)}")

    try:
        pass
    except ImportError:
        print("matplotlib is required for chart output (pip install matplotlib)", file=sys.stderr)
        return 2

    fig, ax = plt.subplots(figsize=(10, 7))
    if args.chart == "bar":
        ax.bar(labels, values, color="skyblue")
        ax.set_ylabel("Size (bytes)")
        ax.set_title("Directory Size Distribution")
        plt.xticks(rotation=45, ha="right")
    elif args.chart == "pie":
        ax.pie(values, labels=labels, autopct="%1.1f%%", startangle=140)
        ax.set_title("Directory Size Distribution")
        ax.axis("equal")
    elif args.chart == "circle":
        ax.pie(values, labels=labels, autopct="%1.1f%%", startangle=140, wedgeprops={"width": 0.4})
        ax.set_title("Directory Size Distribution")
        ax.axis("equal")
    plt.tight_layout()
    try:
        plt.savefig(args.out, dpi=args.dpi)
        print(f"Chart saved to {args.out}")
    except Exception as e:
        print(f"Error saving chart: {e}", file=sys.stderr)
        return 1
    finally:
        plt.close(fig)
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    root = Path(args.directory).resolve()
    if not root.is_dir():
        print(f"Error: {root} is not a directory", file=sys.stderr)
        return 1

    entries: list[tuple[int, Path]] = []
    for p in root.iterdir():
        if p.is_symlink():
            continue
        try:
            sz = dir_size(p) if p.is_dir() else p.stat().st_size
        except OSError:
            continue
        entries.append((sz, p))

    total = sum(sz for sz, _ in entries)

    for sz, p in sorted(entries, key=lambda x: x[0]):
        name_color = "\x1b[5;94m" if p.is_dir() else "\x1b[5;92m"
        size_color = "\x1b[5;96m" if sz > 1_048_576 else ""
        reset = "\x1b[0m"
        print(f"{name_color}{p.name:25}{reset}  {size_color}{human_size(sz):>10}{reset}")

    print(f"total size : \x1b[5;94m{human_size(total)}\x1b[0m")
    return 0


def cmd_tree(args: argparse.Namespace) -> int:
    root = Path(args.directory).resolve()
    if not root.exists():
        print(f"Error: {root} does not exist", file=sys.stderr)
        return 1

    def visible(p: Path) -> bool:
        if not args.include_hidden and p.name.startswith("."):
            return False
        if ".git" in p.parts:
            return False
        if args.dirs_only and not p.is_dir():
            return False
        return True

    def walk(d: Path, prefix: str = "") -> None:
        entries = sorted(d.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        entries = [e for e in entries if visible(e)]
        for i, e in enumerate(entries):
            last = i == len(entries) - 1
            connector = "└── " if last else "├── "
            if args.sizes:
                if e.is_dir():
                    sz = dir_size(e, include_hidden=args.include_hidden)
                else:
                    try:
                        sz = e.stat().st_size
                    except OSError:
                        sz = 0
                shown = human_size(sz) if args.human_readable else f"{sz}"
                size_str = f" [{shown}]"
            else:
                size_str = ""
            print(f"{prefix}{connector}{e.name}{size_str}")
            if e.is_dir():
                ext = "    " if last else "│   "
                walk(e, prefix + ext)

    print(root.name)
    walk(root)
    return 0


def cmd_split_range(args: argparse.Namespace) -> int:
    root = Path(args.directory).resolve()
    if not root.is_dir():
        print(f"Error: {root} is not a directory", file=sys.stderr)
        return 1

    files: list[tuple[Path, int]] = []
    for p in rglob(root, "*"):
        if not p.is_file() or p.is_symlink():
            continue
        if not args.include_hidden and p.name.startswith("."):
            continue
        try:
            files.append((p, p.stat().st_size))
        except OSError:
            continue

    if not files:
        print("No files found.")
        return 0

    files.sort(key=lambda x: x[1])

    if args.dirs and args.dirs > 0:
        n_dirs = args.dirs
    else:
        sizes = [s for _, s in files]
        if len(sizes) < 2:
            n_dirs = 1
        else:
            span = max(sizes) - min(sizes)
            if span <= 0:
                n_dirs = 1
            else:
                n_dirs = max(1, min(100, len(sizes)))
    print(f"{n_dirs} dirs will be created")

    all_sizes = sorted(s for _, s in files)
    buckets: list[tuple[int, int, str]] = []
    per = len(all_sizes) // n_dirs
    rem = len(all_sizes) % n_dirs
    idx = 0
    for i in range(n_dirs):
        end = idx + per + (1 if i < rem else 0)
        chunk = all_sizes[idx:end]
        if chunk:
            mn, mx = min(chunk), max(chunk)
            name = _safe_folder_name(f"{human_size(mn)}-{human_size(mx)}")
            buckets.append((mn, mx, name))
            if not args.dry_run:
                (root / name).mkdir(exist_ok=True, parents=True)
        idx = end

    moved = 0
    for p, sz in files:
        matched = False
        for mn, mx, name in buckets:
            if mn <= sz <= mx:
                dst = unique_path(root / name / p.name)
                try:
                    if args.dry_run:
                        print(f"[DRY RUN] Would move {p.name} -> {name}/")
                    else:
                        shutil.move(str(p), str(dst))
                    moved += 1
                except Exception as e:
                    print(f"Failed to move {p}: {e}")
                matched = True
                break
        if not matched:
            print(f"No folder match for {p.name} ({sz:,} bytes)")

    print(f"Folderization complete! Moved {moved} file(s).")
    return 0


_COUNT_THRESHOLDS: tuple[tuple[int, int], ...] = ((100, 10), (500, 25), (1000, 50), (5000, 100))


def _files_per_folder(count: int) -> int:
    for limit, per in _COUNT_THRESHOLDS:
        if count <= limit:
            return per
    return 200


def cmd_split_count(args: argparse.Namespace) -> int:
    root = Path(args.directory).resolve()
    if not root.is_dir():
        print(f"Error: {root} is not a directory", file=sys.stderr)
        return 1

    files: list[dict] = []
    for p in rglob(root, "*"):
        if not p.is_file() or p.is_symlink():
            continue
        if not args.include_hidden and p.name.startswith("."):
            continue
        try:
            files.append({"path": p, "name": p.name, "size": p.stat().st_size})
        except OSError:
            continue

    if not files:
        print("No files found!")
        return 0

    total = sum(f["size"] for f in files)
    print(f"Total: {len(files)} files, {human_size(total)}")

    files.sort(key=lambda f: f["size"])

    if args.max_mb:
        max_bytes = int(args.max_mb * 1024 * 1024)
        chunks: list[list[dict]] = []
        cur: list[dict] = []
        cur_size = 0
        for f in files:
            if cur_size + f["size"] > max_bytes and cur:
                chunks.append(cur)
                cur = []
                cur_size = 0
            cur.append(f)
            cur_size += f["size"]
        if cur:
            chunks.append(cur)
    else:
        if args.dirs and args.dirs > 0:
            per_folder = math.ceil(len(files) / args.dirs)
        else:
            per_folder = _files_per_folder(len(files))
        n_dirs = math.ceil(len(files) / per_folder) if per_folder else 1
        chunks = [files[i * per_folder : (i + 1) * per_folder] for i in range(n_dirs)]

    for i, chunk in enumerate(chunks, 1):
        if not chunk:
            continue
        mn = chunk[0]["size"]
        mx = chunk[-1]["size"]
        name = _safe_folder_name(f"{human_size(mn)}-{human_size(mx)}")
        dst_dir = root / name
        try:
            if not args.dry_run:
                dst_dir.mkdir(exist_ok=True, parents=True)
            print(
                f"  Folder {i}/{len(chunks)}: {name} ({len(chunk)} files, {human_size(sum(f['size'] for f in chunk))})"
            )
            for f in chunk:
                target = dst_dir / f["name"]
                k = 1
                stem, suf = os.path.splitext(f["name"])
                while target.exists():
                    target = dst_dir / f"{stem}_{k}{suf}"
                    k += 1
                try:
                    if not args.dry_run:
                        shutil.move(str(f["path"]), str(target))
                except Exception as e:
                    print(f"      Error moving {f['name']}: {e}")
        except Exception as e:
            print(f"  Error creating folder {name}: {e}")

    print("✓ Organization complete!")
    return 0


def cmd_split_greedy(args: argparse.Namespace) -> int:
    root = Path(args.directory).resolve()
    if not root.is_dir():
        print(f"Error: {root} is not a directory", file=sys.stderr)
        return 1

    files = iter_files(root, recursive=True, include_hidden=args.include_hidden, exclude_names={"folderize.py"})
    if not files:
        print("No files found to process.")
        return 0

    sizes_by_path = {p: p.stat().st_size for p in files}
    total = sum(sizes_by_path.values())
    count = len(files)
    print(f"Found {count:,} files ({total:,} bytes)")

    max_files_per = max(1000, count // 10)
    max_bytes_per = max(1_000_000, total // 10)
    est = max(math.ceil(count / max_files_per), math.ceil(total / max_bytes_per))
    n_dirs = max(2, min(100, est))
    print(f"Targeting ~{n_dirs} directories")

    sorted_files = sorted(files, key=lambda p: sizes_by_path[p], reverse=True)

    bins: list[dict] = [{"files": [], "size": 0} for _ in range(n_dirs)]
    for f in sorted_files:
        sz = sizes_by_path[f]
        i = min(range(n_dirs), key=lambda j: bins[j]["size"])
        bins[i]["files"].append(f)
        bins[i]["size"] += sz

    existing = {p.name for p in root.iterdir() if p.is_dir()}
    created: list[tuple[str, int, int]] = []
    for b in bins:
        if not b["files"]:
            continue
        bin_sizes = [sizes_by_path[f] for f in b["files"]]
        mn, mx = min(bin_sizes), max(bin_sizes)
        base = _safe_folder_name(f"{human_size(mn)}-{human_size(mx)}")
        name = base
        k = 1
        while name in existing:
            name = f"{base}_{k}"
            k += 1
        target = root / name
        if not args.dry_run:
            target.mkdir(exist_ok=True)
        existing.add(name)
        created.append((name, len(b["files"]), b["size"]))
        print(f"Created dir '{name}' → {len(b['files'])} files, {b['size']:,} bytes")
        for f in b["files"]:
            dst = unique_path(target / f.name)
            try:
                if not args.dry_run:
                    shutil.move(str(f), str(dst))
            except Exception as e:
                print(f"  Failed to move {f}: {e}")

    print("-" * 40)
    print("✅ Folderization complete")
    print(f"   Files processed: {count:,}")
    print(f"   Directories created: {len(created)}")
    print("-" * 40)
    print(f"\n{'Dir Name':<20} {'Files':>8} {'Size (bytes)':>14}")
    print("-" * 40)
    for name, n, sz in sorted(created, key=lambda x: x[2]):
        print(f"{name:<20} {n:>8} {sz:>14,}")
    return 0


def cmd_split_even(args: argparse.Namespace) -> int:
    root = Path(args.directory).resolve()
    if not root.is_dir():
        print(f"Error: {root} is not a directory", file=sys.stderr)
        return 1

    files = iter_files(root, recursive=False, include_hidden=args.include_hidden, exclude_names={"folderize.py"})
    if not files:
        print("No files found to process.")
        return 0

    n = len(files)
    print(f"Found {n:,} files")

    if args.dirs and args.dirs > 0:
        n_dirs = args.dirs
    else:
        max_per = max(1000, n // 10)
        n_dirs = max(2, min(100, math.ceil(n / max_per)))
    print(f"Creating {n_dirs} directories")

    per = n // n_dirs
    rem = n % n_dirs
    existing = {p.name for p in root.iterdir() if p.is_dir()}
    plan: list[tuple[str, int, int]] = []  # (name, start, end_exclusive)
    idx = 0
    for i in range(n_dirs):
        start = idx
        end = idx + per + (1 if i < rem else 0)
        base = f"{start}_{end - 1}"
        name = base
        k = 1
        while name in existing:
            name = f"{base}_{k}"
            k += 1
        target = root / name
        if not args.dry_run:
            target.mkdir(exist_ok=True)
        existing.add(name)
        plan.append((name, start, end))
        print(f"Created dir '{name}' for files [{start},{end})")
        idx = end

    for name, start, end in plan:
        target = root / name
        for i in range(start, min(end, n)):
            f = files[i]
            dst = unique_path(target / f.name)
            try:
                if not args.dry_run:
                    shutil.move(str(f), str(dst))
            except Exception as e:
                print(f"  Failed to move {f}: {e}")

    print("-" * 40)
    print("✅ Folderization complete")
    print(f"   Files processed: {n:,}")
    print(f"   Directories created: {len(plan)}")
    print("-" * 40)
    print(f"\n{'Dir Name':<20} {'Files':>8}")
    print("-" * 40)
    for name, start, end in plan:
        print(f"{name:<20} {end - start:>8}")
    print(f"\nTotal directories: {len(plan)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dir_tools.py",
        description="Unified directory analysis & folderization toolkit.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Original-script mapping:\n"
            "  dirinfo.py     ->  info\n"
            "  dirinfo2.py    ->  subdirs --chart bar\n"
            "  visdir.py      ->  subdirs --chart pie --top-n 0 --min-kb 0\n"
            "  pddd.py        ->  list\n"
            "  pytree.py      ->  tree\n"
            "  foldesiz.py    ->  split-range\n"
            "  foldesize.py   ->  split-count\n"
            "  foldsize.py    ->  split-greedy\n"
            "  foldsize2.py   ->  split-even\n"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("info", help="Directory report + optional bar chart by extension")
    p.add_argument("-d", "--directory", default=".", help="Directory to scan (default: .)")
    p.add_argument("--save-report", metavar="PATH", help="Save the text report to PATH (skipped if it exists)")
    p.add_argument("--chart", metavar="PATH", help="Save a bar chart of extension sizes to PATH")
    p.set_defaults(func=cmd_info)

    p = sub.add_parser("subdirs", help="Chart top-level directory size distribution")
    p.add_argument("-d", "--directory", default=".", help="Directory to scan (default: .)")
    p.add_argument("--chart", choices=("bar", "pie", "circle"), default="bar", help="Chart type (default: bar)")
    p.add_argument("--out", default="dirinfo.png", help="Output image path (default: dirinfo.png)")
    p.add_argument("--top-n", type=int, default=25, help="Show only top N entries; 0 = all (default: 25)")
    p.add_argument(
        "--min-kb", type=float, default=100.0, help="Ignore entries smaller than this many KB (default: 100)"
    )
    p.add_argument("--dpi", type=int, default=300, help="Image DPI (default: 300)")
    p.add_argument("--include-hidden", action="store_true", help="Include dotfiles/dot-directories")
    p.set_defaults(func=cmd_subdirs)

    p = sub.add_parser("list", help="du-style listing of current directory entries")
    p.add_argument("-d", "--directory", default=".", help="Directory (default: .)")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("tree", help="Tree view of a directory")
    p.add_argument("-d", "--directory", default=".", help="Directory (default: .)")
    p.add_argument("-s", "--sizes", action="store_true", help="Show sizes")
    p.add_argument("-H", "--human-readable", action="store_true", help="Human-readable sizes (used with --sizes)")
    p.add_argument("--dirs-only", action="store_true", help="List directories only")
    p.add_argument("--include-hidden", action="store_true", help="Include dotfiles/dot-directories")
    p.set_defaults(func=cmd_tree)

    p = sub.add_parser("split-range", help="Folderize by size ranges (foldesiz.py)")
    p.add_argument("-d", "--directory", default=".", help="Source directory (default: .)")
    p.add_argument("--dirs", type=int, default=None, help="Number of folders; omit for auto heuristic")
    p.add_argument("--include-hidden", action="store_true", help="Include dotfiles/dot-directories")
    p.add_argument("--dry-run", action="store_true", help="Preview only")
    p.set_defaults(func=cmd_split_range)

    p = sub.add_parser("split-count", help="Folderize by fixed count or max-MB per folder (foldesize.py)")
    p.add_argument("-d", "--directory", default=".", help="Source directory (default: .)")
    p.add_argument("--dirs", type=int, default=4, help="Number of folders when --max-mb is absent (default: 4)")
    p.add_argument("--max-mb", type=float, default=None, help="Maximum MB per folder; overrides --dirs if set")
    p.add_argument("--include-hidden", action="store_true", help="Include dotfiles/dot-directories")
    p.add_argument("--dry-run", action="store_true", help="Preview only")
    p.set_defaults(func=cmd_split_count)

    p = sub.add_parser("split-greedy", help="Greedy bin-pack into ~N folders (foldsize.py)")
    p.add_argument("-d", "--directory", default=".", help="Source directory (default: .)")
    p.add_argument("--include-hidden", action="store_true", help="Include dotfiles/dot-directories")
    p.add_argument("--dry-run", action="store_true", help="Preview only")
    p.set_defaults(func=cmd_split_greedy)

    p = sub.add_parser("split-even", help="Even count split into N folders (foldsize2.py)")
    p.add_argument("-d", "--directory", default=".", help="Source directory (default: .)")
    p.add_argument("--dirs", type=int, default=None, help="Number of folders; omit for auto heuristic")
    p.add_argument("--include-hidden", action="store_true", help="Include dotfiles/dot-directories")
    p.add_argument("--dry-run", action="store_true", help="Preview only")
    p.set_defaults(func=cmd_split_even)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
