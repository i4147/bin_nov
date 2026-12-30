#!/data/data/com.termux/files/usr/bin/env python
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
