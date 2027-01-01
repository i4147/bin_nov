#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a directory statistics tool that reports sizes by file extension and can chart them with Matplotlib.

## Goal
Scan a directory tree (Termux; output lands under /sdcard), produce a summary of total size, file and folder counts, distinct extensions and size per extension, and optionally render a bar chart PNG of that data.

## Interface
- _RGLIB_SKIP_DIRS and rglob(root, pattern="*", skip_dirs=None): shared contract; recursive fnmatchcase name match via os.scandir, symlinks never followed or yielded, skip_dirs traversal pruning with default set (VCS, caches, virtualenvs, node_modules, build dirs), OSError swallowed, slash patterns delegate to Path.rglob.
- scan_directory(path: str = ".") -> tuple: walk with rglob; returns (total_size, file_count, folder_count, extensions_set, size_by_ext) where size_by_ext is a defaultdict int. Sizes come from stat().st_size with OSError treated as 0. Extension key is the lowercased suffix, or the literal "(no extension)". Directories encountered by the walk count toward folder_count.
- write_summary(filename: Path | None = None) -> None: scans "." and builds lines in order: "Total size: {fsz(total)}"; "File extensions:" then "   - {ext}" per sorted extension; "Number of files: N"; "Number of folders: N"; "Size by extension:" then "  {ext}: {fsz(size)}" per extension sorted by size descending. When filename is None the size-by-extension lines are also echoed to stderr and the whole summary is printed to stdout. If the target file already exists: print "{filename} exists" and exit 1. With a real path: write the summary (utf-8) and print "Summary saved to {filename}"; OSError prints an error to stderr.
- create_bar_chart(chart_type: str, output_filename: str = "/sdcard/dirinfo.png") -> None: lazily imports matplotlib.pyplot; uses size-per-extension data without zero-size entries, sorted descending; empty data prints "No data to plot." to stderr; otherwise a 12x7 figure titled "Size by File Extension", x tick labels rotated 45 degrees and right-aligned, skyblue bars, axis labels "File Extension" and "Size (bytes)", saved via savefig ("Bar chart saved to {path}") or an error message to stderr.
- CLI (argparse, description "Analyze directory information."): -s/--save store_true, help "Save the report to a file named .dirinfo in the current directory."; -i/--image FILENAME (str, metavar FILENAME), help "Save a Matplotlib bar chart of file types and sizes to the specified image file (e.g., chart.png)."; -t/--type choices persian, english, default english, help "Specify the language/type of the Matplotlib chart title and labels (default: english)."; positional path PATH (str, nargs="?", default "."), help "The directory to scan (default: current directory).".

## Behavior & Invariants
- Dispatch: -s writes the summary to /sdcard/.dirinfo; -i builds the chart at the given image path; no flags writes the summary to /sdcard/dirinfo. Exit 0 except the exists-refusal path (exit 1).

## Known Issues
The positional path argument and chart_type are currently ignored: the summary always scans "." and the chart is always English-titled. Correct behavior: honor the given path for scanning, and localize the chart title and labels per -t ("persian" uses Persian strings; "english" keeps the English strings above). Also, the -s help text says the current directory while the actual target is /sdcard/.dirinfo; keep the /sdcard/.dirinfo behavior and fix the help text. write_summary must tolerate filename=None without crashing on the exists check.

## Spec Gaps
The exact Persian label strings are unspecified; choose sensible Persian translations for the chart title and axis labels.

## Constraints
; from __future__ import annotations. Stdlib: argparse, collections, fnmatch, operator, os, pathlib, sys. External: dh.fsz (human-readable size string); matplotlib imported lazily inside create_bar_chart and used for the figure/savefig calls above.
"""

from __future__ import annotations
import argparse
from collections import defaultdict
from fnmatch import fnmatchcase
import operator
import os
from pathlib import Path
import sys

from dh import fsz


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


def scan_directory(path: str = "."):
    total_size = 0
    file_count = 0
    folder_count = 0
    extensions = set()
    size_by_ext = defaultdict(int)
    base_path = Path(path)
    for p in rglob(base_path, "*"):
        if p.is_dir():
            folder_count += 1
        elif p.is_file():
            file_count += 1
            try:
                size = p.stat().st_size
            except OSError:
                size = 0
            total_size += size
            ext = p.suffix.lower() if p.suffix else "(no extension)"
            extensions.add(ext)
            size_by_ext[ext] += size
    return total_size, file_count, folder_count, extensions, size_by_ext


def write_summary(filename: Path | None = None) -> None:
    total_size, file_count, folder_count, extensions, size_by_ext = scan_directory()
    summary_lines = []
    summary_lines.append(f"Total size: {fsz(total_size)}\n")
    summary_lines.append("File extensions:\n")
    sorted_extensions = sorted(extensions)
    for ext in sorted_extensions:
        summary_lines.append(f"   - {ext}\n")
    summary_lines.append(f"Number of files: {file_count}\n")
    summary_lines.append(f"Number of folders: {folder_count}\n")
    summary_lines.append("Size by extension:\n")
    sorted_size_by_ext = sorted(size_by_ext.items(), key=operator.itemgetter(1), reverse=True)
    for ext, size in sorted_size_by_ext:
        summary_lines.append(f"  {ext}: {fsz(size)}\n")
        if filename is None or filename == sys.stderr:
            print(f"  {ext}: {fsz(size)}\n", file=sys.stderr)
    summary_string = "".join(summary_lines)
    if filename.exists():
        print(f"{filename} exists")
        sys.exit(1)
    if filename and filename != sys.stderr:
        try:
            with filename.open("w", encoding="utf-8") as f:
                f.write(summary_string)
            print(f"Summary saved to {filename}")
        except OSError as e:
            print(f"Error saving summary to {filename}: {e}", file=sys.stderr)
    elif filename is None:
        print(summary_string)


def create_bar_chart(chart_type: str, output_filename: str = "/sdcard/dirinfo.png") -> None:
    import matplotlib.pyplot as plt

    _, _, _, _, size_by_ext = scan_directory()
    sorted_items = sorted(
        [(ext, size) for ext, size in size_by_ext.items() if size > 0], key=operator.itemgetter(1), reverse=True
    )
    if not sorted_items:
        print("No data to plot.", file=sys.stderr)
        return
    extensions, sizes = zip(*sorted_items, strict=False)
    reshaped_extensions = extensions
    plt.title("Size by File Extension")
    plt.xticks(rotation=45, ha="right")
    plt.gca().set_xticklabels(reshaped_extensions)
    plt.figure(figsize=(12, 7))
    plt.bar(reshaped_extensions, sizes, color="skyblue")
    plt.xlabel("File Extension")
    plt.ylabel("Size (bytes)")
    plt.tight_layout()
    try:
        plt.savefig(output_filename)
        print(f"Bar chart saved to {output_filename}")
    except Exception as e:
        print(f"Error saving chart to {output_filename}: {e}", file=sys.stderr)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Analyze directory information.")
    parser.add_argument(
        "-s", "--save", action="store_true", help="Save the report to a file named .dirinfo in the current directory."
    )
    parser.add_argument(
        "-i",
        "--image",
        metavar="FILENAME",
        type=str,
        help="Save a Matplotlib bar chart of file types and sizes to the specified image file (e.g., chart.png).",
    )
    parser.add_argument(
        "-t",
        "--type",
        choices=["persian", "english"],
        default="english",
        help="Specify the language/type of the Matplotlib chart title and labels (default: english).",
    )
    parser.add_argument(
        "path",
        metavar="PATH",
        type=str,
        nargs="?",
        default=".",
        help="The directory to scan (default: current directory).",
    )
    args = parser.parse_args()
    if args.save:
        write_summary(Path("/sdcard/.dirinfo"))
    elif args.image:
        create_bar_chart(args.type, args.image)
    else:
        write_summary(Path("/sdcard/dirinfo"))
