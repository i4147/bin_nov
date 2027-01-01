#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Markdown image stripper that removes image syntax from .md/.markdown/.txt files in parallel and prints ANSI-styled per-file and summary reports.

## Goal
Termux CLI (python cleanmd.py [paths...]). With no arguments it processes the CWD recursively; each argument is a file or a directory to scan. Matching files are rewritten in place with image markup removed, optionally backed up as .bak, and every file is reported with counts and size deltas; exit 1 on per-file failures or Ctrl-C, 0 on success.

## Interface
No argparse: sys.argv[1:] holds the paths. Shared walker rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk that never follows symlinks, prunes the module-level _RGLIB_SKIP_DIRS set (VCS metadata, caches, venvs, node_modules, build/dist, IDE dirs and similar heavy trees), and delegates patterns containing a slash to pathlib rglob.
Color: Enum whose values are ANSI SGR escape sequences (the ESC [ code m form) covering reset, bold, dim, the eight base colors and their bright variants. Styling static methods: style(text, color, bold=False) wraps text with an optional bold prefix and a reset suffix; success/error/warning/info/dim wrap style with bright green, bright red, bright yellow, bright cyan and dim.
ImageStats NamedTuple fields in order: path: Path, rel_path: str, images_removed: int, references_removed: int, original_size: int, final_size: int, error: str | None.
ProcessingConfig dataclass: workers=4, chunk_size=8192, encoding="utf-8", backup=False.
MarkdownPatterns class attributes, compiled once: inline image (exclamation mark, bracketed alt text without nested brackets, parenthesized URL), HTML img tags (case-insensitive), reference-style images, image-definition lines (optional indent, bracketed label, colon, URL optionally ending in an image extension, optional quoted title, case-insensitive), picture and figure element blocks (DOTALL, case-insensitive), and empty links (empty brackets followed by a parenthesized URL).
MarkdownImageRemover(config) with remove_images(content: str) -> tuple[str, int] and _remove_pattern(content: str, pattern: re.Pattern) -> tuple[str, int]. Functions get_markdown_files(path: Path) -> list[Path], process_file(path: Path, config: ProcessingConfig) -> ImageStats, worker_process_file(args: tuple[Path, ProcessingConfig]) -> ImageStats, class Reporter with static print_header(), print_file_result(stats), print_summary(results), _format_size(size: int) -> str, and main() -> None which exits via sys.exit.

## Behavior and Invariants
- Discovery: a file argument qualifies when its lowercased suffix is .md, .markdown or .txt; a directory is scanned for all three patterns; nothing found prints a warning and exits 0.
- Removal order: inline, reference-style, definitions, HTML img, picture, figure, empty links; matches are excised by slicing from the last match backwards so earlier spans stay valid; the returned count is the total removed, and references_removed always equals images_removed. After removal, runs of two or more newlines collapse to one blank line, leading newlines are dropped, and the text ends with exactly one newline.
- process_file reads with config.encoding; sizes are the byte lengths of the original and cleaned text; when the text changed, a backup (the original written beside the file with ".bak" appended after its suffix) is made first when config.backup, then the cleaned text is written in place; rel_path is the path relative to the CWD; any exception yields zeroed stats with error set to the exception text.
- main: prints the banner "Markdown Image Remover v1.3" between divider rules; runs multiprocessing Pool with 4 workers, one apply_async per file, collecting results in order with a 30 second get timeout; a worker failure or timeout prints an error line and processing continues; each file prints a check mark when images were removed or a dim mark otherwise, the styled rel_path, the removal count, and sizes with a one-decimal reduction percentage; the summary section counts processed files, failed files, total removals and total byte reduction; _format_size renders B/KB/MB/GB/TB with one decimal. Ctrl-C prints an interruption warning and exits 1; otherwise exit 1 when any per-file error occurred, else 0.

## Constraints
Stdlib only: dataclasses, enum, fnmatch, os, pathlib, re, sys, typing, multiprocessing. Regex flags limited to MULTILINE, DOTALL and IGNORECASE as described. Shebang and the annotations future import required. ANSI sequences are printed verbatim without terminal capability detection.
"""

from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys
from typing import NamedTuple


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


class Color(Enum):
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    BLACK = "\033[30m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN = "\033[36m"
    WHITE = "\033[37m"
    BRIGHT_RED = "\033[91m"
    BRIGHT_GREEN = "\033[92m"
    BRIGHT_YELLOW = "\033[93m"
    BRIGHT_BLUE = "\033[94m"
    BRIGHT_MAGENTA = "\033[95m"
    BRIGHT_CYAN = "\033[96m"
    BRIGHT_WHITE = "\033[97m"


class Styling:
    @staticmethod
    def style(text: str, color: Color, bold: bool = False) -> str:
        bold_code = Color.BOLD.value if bold else ""
        return f"{bold_code}{color.value}{text}{Color.RESET.value}"

    @staticmethod
    def success(text: str) -> str:
        return Styling.style(text, Color.BRIGHT_GREEN)

    @staticmethod
    def error(text: str) -> str:
        return Styling.style(text, Color.BRIGHT_RED)

    @staticmethod
    def warning(text: str) -> str:
        return Styling.style(text, Color.BRIGHT_YELLOW)

    @staticmethod
    def info(text: str) -> str:
        return Styling.style(text, Color.BRIGHT_CYAN)

    @staticmethod
    def dim(text: str) -> str:
        return Styling.style(text, Color.DIM)


class ImageStats(NamedTuple):
    path: Path
    rel_path: str
    images_removed: int
    references_removed: int
    original_size: int
    final_size: int
    error: str | None


@dataclass
class ProcessingConfig:
    workers: int = 4
    chunk_size: int = 8192
    encoding: str = "utf-8"
    backup: bool = False


class MarkdownPatterns:
    INLINE_IMAGE = re.compile(r"!\[([^\[\]]*)\]\(([^\)]+)\)", re.MULTILINE)
    HTML_IMG_TAG = re.compile(r"<img\b[^>]*>", re.IGNORECASE | re.MULTILINE)
    REFERENCE_IMAGE = re.compile(r"!\[([^\[\]]*)\]\[([^\[\]]+)\]", re.MULTILINE)
    IMAGE_DEF = re.compile(
        r"^\s*\[([^\[\]]+)\]:\s*(.+?(?:\.(?:png|jpg|jpeg|gif|webp|svg|bmp))?)\s*(?:\"[^\"]*\")?\s*$",
        re.MULTILINE | re.IGNORECASE,
    )
    PICTURE_TAG = re.compile(r"<picture\b[^>]*>.*?</picture>", re.DOTALL | re.IGNORECASE)
    FIGURE_TAG = re.compile(r"<figure\b[^>]*>.*?</figure>", re.DOTALL | re.IGNORECASE)
    EMPTY_LINK = re.compile(r"\[\]\(([^\)]+)\)", re.MULTILINE)


class MarkdownImageRemover:
    def __init__(self, config: ProcessingConfig):
        self.config = config
        self.patterns = MarkdownPatterns()

    def remove_images(self, content: str) -> tuple[str, int]:
        original_len = len(content)
        count = 0
        content, inline_count = self._remove_pattern(content, self.patterns.INLINE_IMAGE)
        count += inline_count
        content, ref_count = self._remove_pattern(content, self.patterns.REFERENCE_IMAGE)
        count += ref_count
        content, def_count = self._remove_pattern(content, self.patterns.IMAGE_DEF)
        count += def_count
        content, html_count = self._remove_pattern(content, self.patterns.HTML_IMG_TAG)
        count += html_count
        content, pic_count = self._remove_pattern(content, self.patterns.PICTURE_TAG)
        count += pic_count
        content, fig_count = self._remove_pattern(content, self.patterns.FIGURE_TAG)
        count += fig_count
        content, empty_link_count = self._remove_pattern(content, self.patterns.EMPTY_LINK)
        count += empty_link_count
        content = re.sub(r"\n{2,}", "\n\n", content)
        content = re.sub(r"^\n+", "", content)
        content = re.sub(r"\n+$", "\n", content)
        return content, count

    def _remove_pattern(self, content: str, pattern: re.Pattern) -> tuple[str, int]:
        matches = list(pattern.finditer(content))
        if not matches:
            return content, 0
        for match in reversed(matches):
            content = content[: match.start()] + content[match.end() :]
        return content, len(matches)


def get_markdown_files(path: Path) -> list[Path]:
    if path.is_file():
        if path.suffix.lower() in {".md", ".markdown", ".txt"}:
            return [path]
        return []
    if path.is_dir():
        return list(rglob(path, "*.md")) + list(rglob(path, "*.markdown")) + list(rglob(path, "*.txt"))
    return []


def process_file(path: Path, config: ProcessingConfig) -> ImageStats:
    try:
        original_content = path.read_text(encoding=config.encoding)
        original_size = len(original_content.encode(config.encoding))
        remover = MarkdownImageRemover(config)
        cleaned_content, images_removed = remover.remove_images(original_content)
        references_removed = images_removed
        if cleaned_content != original_content:
            if config.backup:
                backup_path = path.with_suffix(path.suffix + ".bak")
                backup_path.write_text(original_content, encoding=config.encoding)
            path.write_text(cleaned_content, encoding=config.encoding)
        final_size = len(cleaned_content.encode(config.encoding))
        return ImageStats(
            path=path,
            rel_path=str(path.relative_to(Path.cwd())),
            images_removed=images_removed,
            references_removed=references_removed,
            original_size=original_size,
            final_size=final_size,
            error=None,
        )
    except Exception as e:
        return ImageStats(
            path=path,
            rel_path=str(path.relative_to(Path.cwd())),
            images_removed=0,
            references_removed=0,
            original_size=0,
            final_size=0,
            error=str(e),
        )


def worker_process_file(args: tuple[Path, ProcessingConfig]) -> ImageStats:
    path, config = args
    return process_file(path, config)


class Reporter:
    @staticmethod
    def print_header():
        print()
        print(Styling.style("=" * 40, Color.BRIGHT_CYAN, bold=True))
        print(Styling.style("  Markdown Image Remover v1.3", Color.BRIGHT_CYAN, bold=True))
        print(Styling.style("=" * 40, Color.BRIGHT_CYAN, bold=True))
        print()

    @staticmethod
    def print_file_result(stats: ImageStats):
        if stats.error:
            print(f"{Styling.error('✗')} {stats.rel_path}\n  {Styling.error('Error')}: {stats.error}")
            return
        reduction = stats.original_size - stats.final_size
        reduction_pct = (reduction / stats.original_size * 100) if stats.original_size > 0 else 0
        status = Styling.success("✓") if stats.images_removed > 0 else Styling.dim("∘")
        print(
            f"{status} {Styling.info(stats.rel_path)}\n"
            f"  Images removed: {Styling.style(str(stats.images_removed), Color.YELLOW, bold=True)} | "
            f"Size: {Styling.dim(Reporter._format_size(stats.original_size))} → "
            f"{Styling.dim(Reporter._format_size(stats.final_size))} "
            f"{Styling.dim(f'(-{reduction_pct:.1f}%)')}"
        )

    @staticmethod
    def print_summary(results: list[ImageStats]):
        print()
        print(Styling.style("-" * 40, Color.BRIGHT_CYAN))
        successful = [r for r in results if not r.error]
        failed = [r for r in results if r.error]
        total_images = sum(r.images_removed for r in successful)
        total_original = sum(r.original_size for r in successful)
        total_final = sum(r.final_size for r in successful)
        total_reduction = total_original - total_final
        reduction_pct = (total_reduction / total_original * 100) if total_original > 0 else 0
        print(f"\n{Styling.style('SUMMARY', Color.BRIGHT_CYAN, bold=True)}")
        print(f"  Files processed: {Styling.style(str(len(successful)), Color.BRIGHT_GREEN, bold=True)}")
        if failed:
            print(f"  Failed: {Styling.error(str(len(failed)))}")
        print(f"  Total images/links removed: {Styling.style(str(total_images), Color.YELLOW, bold=True)}")
        print(
            f"  Total size reduction: {Styling.style(Reporter._format_size(total_reduction), Color.BRIGHT_GREEN)} "
            f"{Styling.dim(f'(-{reduction_pct:.1f}%)')}"
        )
        print()

    @staticmethod
    def _format_size(size: int) -> str:
        for unit in ("B", "KB", "MB", "GB"):
            if size < 1024:
                return f"{size:.1f}{unit}"
            size /= 1024
        return f"{size:.1f}TB"


def main():
    from multiprocessing import Pool

    Reporter.print_header()
    args = sys.argv[1:]
    if not args:
        search_path = Path.cwd()
        print(f"No input provided. Processing {Styling.info(str(search_path))} recursively...\n")
        files = get_markdown_files(search_path)
    else:
        files = []
        for arg in args:
            p = Path(arg)
            files.extend(get_markdown_files(p))
    if not files:
        print(Styling.warning("No markdown or text files found."))
        sys.exit(0)
    print(f"Found {Styling.style(str(len(files)), Color.BRIGHT_YELLOW, bold=True)} file(s) to process.\n")
    config = ProcessingConfig(workers=4)
    results = []
    try:
        with Pool(processes=config.workers) as pool:
            file_args = [(f, config) for f in files]
            async_results = [pool.apply_async(worker_process_file, (args,)) for args in file_args]
            for async_result in async_results:
                try:
                    result = async_result.get(timeout=30)
                    results.append(result)
                    Reporter.print_file_result(result)
                except Exception as e:
                    print(Styling.error(f"✗ Worker error: {e}"))
    except KeyboardInterrupt:
        print(Styling.warning("\n\nInterrupted by user."))
        sys.exit(1)
    Reporter.print_summary(results)
    failed_count = sum(1 for r in results if r.error)
    sys.exit(1 if failed_count > 0 else 0)


if __name__ == "__main__":
    raise SystemExit(main())
