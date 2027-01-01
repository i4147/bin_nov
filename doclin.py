#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI that strips embedded image and badge references from reStructuredText and Markdown files in parallel, rewriting affected files in place and printing an emoji-decorated removal report.

## Goal
Scans given directories (or the current working directory) for .rst and .md files, removes remote and local image directives (rst image/figure/substitution-replace directives, markdown image tags, HTML img tags, badge-style linked images, and reference-style definitions pointing at image URLs), then rewrites only the files that changed. Processing uses a fixed pool of 8 worker processes with apply_async; output and errors go through loguru to stderr, the report to stdout.

## Interface
Constants (module contract): POOL_SIZE = 8. RST_IMAGE_PATTERNS: six compiled regexes matching, at line start with optional indentation and case-insensitively: image:: with an http(s) URL; figure:: with an http(s) URL; a substitution-pipe form around image:: with a URL; image:: with a non-URL target; figure:: with a non-URL target; and a substitution-pipe replace:: with a URL ending in a raster/vector image extension and optional query string. MD_IMAGE_PATTERNS: five compiled regexes: a linked-badge form [![...](url)](url) anchored at line start; an inline image ![...](http url); an image with a non-URL target; an HTML img tag with any src attribute; and a reference-style definition [text]: URL ending in an image extension. BADGE_DOMAINS: a list of badge-host name fragments used as case-insensitive regexes (shields.io, badge.fury.io, travis-ci, circleci, codecov, coveralls, readthedocs, appveyor, azure devops, snyk, codacy, goreportcard, opencollective, buymeacoffee, patreon, and a GitHub workflows-badge expression among others). Helper compiled patterns: an anchored linked-badge regex and a generic markdown link extractor [text](url).

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive matcher (no symlink following, standard prune-set, fnmatchcase, slashed patterns delegate to Path.rglob).
- has_badge_domain(line: str) -> bool: True when any BADGE_DOMAINS entry regex-matches the line (domains are patterns, not plain substrings).
- is_image_extension_url(line: str) -> bool: True when the line contains an image extension (png jpg jpeg gif svg ico webp bmp, case-insensitive) followed by a question mark, hash, end of line, or closing parenthesis.
- remove_image_lines_rst(content: str) -> tuple[str, int]: line loop; a line is removed when any RST pattern matches (anchored match), or when it contains image:: / figure:: / replace:: and has a badge domain or image-extension URL; a removed directive line also swallows an immediately following option line (one whose stripped text starts with a colon); returns the joined text and the number of removed lines.
- remove_image_lines_md(content: str) -> tuple[str, int]: per line: an anchored linked-badge line is removed whole; otherwise each MD pattern is searched, and the match is substituted out when leftover text remains non-empty (line replaced by the cleaned remainder) or the line is dropped when nothing remains and it has a badge domain or image-extension URL; otherwise any markdown link whose URL is a badge domain or image URL removes the whole line when the line contains an exclamation mark or the URL mentions badge or shield; appended blank lines are suppressed when the previous kept line is also blank; trailing blank lines are popped and the original trailing newline is restored; returns text and removed count.
- process_file(path: Path) -> FileStats | None: reads UTF-8; whitespace-only files and non-rst/md suffixes return None; only files with at least one removed reference are rewritten in place and produce FileStats; all exceptions are logged ("Error processing PATH: EXC") and yield None.
- collect_files(directories: Sequence[Path]) -> list[Path]: warns and skips nonexistent or non-directory entries ("Directory 'X' does not exist, skipping..." / "'X' is not a directory, skipping..."), collects rglob matches for *.rst and *.md, returns a sorted set.
- print_stats(all_stats: Sequence[FileStats], base_path: Path) -> None: empty input prints "✨ No image references found to remove!"; otherwise the report described below, using dh.fsz for byte sizes.
- main() -> int.

Class FileStats dataclass: path, lines_before, lines_after, size_before, size_after, removed_lines, removed_refs.

## Behavior & Invariants
- No argparse: raw sys.argv entries become the directory list (default cwd).
- Startup prints the scanning banner and "Found N files to process"; zero files prints "No .rst or .md files found in the specified directories." and exits 0; then "⚡ Processing files in parallel with 8 workers...".
- Parallelism: multiprocessing.Pool with 8 processes, one apply_async per file, results collected in submission order; per-file worker exceptions are logged; every tenth completion and the final one print "  Progress: C/T files processed"; afterwards "✅ Processed T files".
- Stats list is sorted by stringified path and reported relative to the current working directory (falling back to the absolute path when not relative).
- Report layout: a 40-equals bar, title "📊 IMAGE REFERENCE REMOVAL REPORT", 40 dashes; per file a "📄 RELPATH" line then tree-drawn rows: image references removed; "Lines: B → A (signed delta)"; "Size: fsz(before) → fsz(after) (arrow symbol then fsz of the absolute change)" where the arrow is a downward arrow when the file shrank and a right arrow otherwise; a "└─ Reduction: P%" row (one decimal) when the original size is positive. Summary block: "Files modified", "Total image references removed", "Total lines: B → A (signed)", "Total size: ... (fsz saved)", "Overall reduction: P%" when applicable, closed by 40 dashes. Exit code is always 0.
- Line and byte counting: lines are newline count plus one; sizes are UTF-8 byte lengths.

## Constraints
Stdlib: collections.abc, dataclasses, fnmatch, os, pathlib, re, sys, typing; multiprocessing.pool imported lazily in main. Third-party: dh (fsz only) and loguru (lazy import; stderr logging). from __future__ import annotations required. Shebang: #!/data/data/com.termux/files/usr/bin/env python. Keep the line-oriented removal algorithms (no HTML/markdown parser), the fixed-size apply_async pool, sorted deterministic output, and the exact emoji/banner strings. Entry point under a __main__ guard calling SystemExit(main()).
"""

from __future__ import annotations
from collections.abc import Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys
from typing import Final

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


POOL_SIZE: Final[int] = 8

RST_IMAGE_PATTERNS: Final[list[re.Pattern[str]]] = [
    re.compile(r"^\s*\.\.\s+image::\s+https?://[^\s]+", re.IGNORECASE | re.MULTILINE),
    re.compile(r"^\s*\.\.\s+figure::\s+https?://[^\s]+", re.IGNORECASE | re.MULTILINE),
    re.compile(r"^\s*\.\.\s+\|.*\|\s+image::\s+https?://[^\s]+", re.IGNORECASE | re.MULTILINE),
    re.compile(r"^\s*\.\.\s+image::\s+(?!https?://)[^\s]+", re.IGNORECASE | re.MULTILINE),
    re.compile(r"^\s*\.\.\s+figure::\s+(?!https?://)[^\s]+", re.IGNORECASE | re.MULTILINE),
    re.compile(
        r"^\s*\.\.\s+\|.*\|\s+replace::\s+https?://[^\s]+\.(?:png|jpg|jpeg|gif|svg|ico)(?:\?[^\s]*)?",
        re.IGNORECASE | re.MULTILINE,
    ),
]

MD_IMAGE_PATTERNS: Final[list[re.Pattern[str]]] = [
    re.compile(r"^\[!\[.*?\]\(https?://[^\)]+\)\]\(https?://[^\)]+\)", re.MULTILINE),
    re.compile(r"!\[.*?\]\(https?://[^\)]+\)", re.MULTILINE),
    re.compile(r"!\[.*?\]\((?!https?://)[^\)]+\)", re.MULTILINE),
    re.compile(r'<img[^>]+src\s*=\s*["\'][^"\']+["\'][^>]*>', re.IGNORECASE),
    re.compile(r"^\[.*?\]:\s+https?://[^\s]+\.(?:png|jpg|jpeg|gif|svg|ico)(?:\?[^\s]*)?", re.IGNORECASE | re.MULTILINE),
]

BADGE_DOMAINS: Final[list[str]] = [
    "shields.io",
    "img.shields.io",
    "badge.fury.io",
    "badges.gitter.im",
    "travis-ci.org",
    "travis-ci.com",
    "circleci.com",
    "codecov.io",
    "coveralls.io",
    "readthedocs.org",
    "readthedocs.io",
    "github.com/.*/workflows/.*badge",
    "ci.appveyor.com",
    "dev.azure.com",
    "scrutinizer-ci.com",
    "packagist.org",
    "david-dm.org",
    "snyk.io",
    "badges.greenkeeper.io",
    "api.codacy.com",
    "goreportcard.com",
    "opencollective.com",
    "buymeacoffee.com",
    "patreon.com",
]

_LINKED_BADGE_PATTERN: Final[re.Pattern[str]] = re.compile(r"^\[!\[.*?\]\(https?://[^\)]+\)\]\(https?://[^\)]+\)")
_MD_LINK_PATTERN: Final[re.Pattern[str]] = re.compile(r"\[([^\]]*)\]\(([^\)]+)\)")


@dataclass
class FileStats:
    path: Path
    lines_before: int
    lines_after: int
    size_before: int
    size_after: int
    removed_lines: int
    removed_refs: int


def has_badge_domain(line: str) -> bool:
    return any(re.search(domain, line, re.IGNORECASE) for domain in BADGE_DOMAINS)


def is_image_extension_url(line: str) -> bool:
    image_extensions = r"\.(?:png|jpg|jpeg|gif|svg|ico|webp|bmp)(?:\?|#|$|\))"
    return bool(re.search(image_extensions, line, re.IGNORECASE))


def remove_image_lines_rst(content: str) -> tuple[str, int]:
    lines: list[str] = content.split("\n")
    new_lines: list[str] = []
    removed_count: int = 0
    i: int = 0
    while i < len(lines):
        line: str = lines[i]
        should_remove: bool = False
        for pattern in RST_IMAGE_PATTERNS:
            if pattern.match(line):
                should_remove = True
                break
        if (
            not should_remove
            and ("image::" in line or "figure::" in line or "replace::" in line)
            and (has_badge_domain(line) or is_image_extension_url(line))
        ):
            should_remove = True
        if should_remove:
            removed_count += 1
            if i + 1 < len(lines) and lines[i + 1].strip().startswith(":"):
                i += 1
        else:
            new_lines.append(line)
        i += 1
    return "\n".join(new_lines), removed_count


def remove_image_lines_md(content: str) -> tuple[str, int]:
    lines: list[str] = content.split("\n")
    new_lines: list[str] = []
    removed_count: int = 0
    for raw_line in lines:
        line: str = raw_line
        should_remove: bool = False

        if _LINKED_BADGE_PATTERN.match(line):
            should_remove = True

        if not should_remove:
            for pattern in MD_IMAGE_PATTERNS:
                if pattern.search(line):
                    cleaned: str = pattern.sub("", line).strip()
                    if not cleaned or cleaned == line:
                        if has_badge_domain(line) or is_image_extension_url(line):
                            should_remove = True
                        break
                    else:
                        line = cleaned
                        break

        if not should_remove:
            matches: list[tuple[str, str]] = _MD_LINK_PATTERN.findall(line)
            for _text, url in matches:
                if has_badge_domain(url) or is_image_extension_url(url):
                    if "!" in line or "badge" in url.lower() or "shield" in url.lower():
                        should_remove = True
                        break

        if should_remove:
            removed_count += 1
        else:
            if line.strip() or (new_lines and new_lines[-1].strip()) or not new_lines:
                new_lines.append(line)

    while new_lines and not new_lines[-1].strip():
        new_lines.pop()

    result: str = "\n".join(new_lines)
    if content.endswith("\n"):
        result += "\n"
    return result, removed_count


def process_file(path: Path) -> FileStats | None:
    from loguru import logger

    try:
        with open(path, "r", encoding="utf-8") as f:
            content: str = f.read()
        if not content.strip():
            return None

        lines_before: int = content.count("\n") + 1
        size_before: int = len(content.encode("utf-8"))
        suffix: str = path.suffix.lower()

        new_content: str
        removed_refs: int
        if suffix == ".rst":
            new_content, removed_refs = remove_image_lines_rst(content)
        elif suffix == ".md":
            new_content, removed_refs = remove_image_lines_md(content)
        else:
            return None

        if removed_refs > 0:
            with open(path, "w", encoding="utf-8") as f:
                f.write(new_content)
            lines_after: int = new_content.count("\n") + 1
            size_after: int = len(new_content.encode("utf-8"))
            return FileStats(
                path=path,
                lines_before=lines_before,
                lines_after=lines_after,
                size_before=size_before,
                size_after=size_after,
                removed_lines=lines_before - lines_after,
                removed_refs=removed_refs,
            )
    except Exception as e:  # noqa: BLE001
        logger.error(f"Error processing {path}: {e}")
        return None
    return None


def collect_files(directories: Sequence[Path]) -> list[Path]:
    from loguru import logger

    files: list[Path] = []
    for directory in directories:
        if not directory.exists():
            logger.warning(f"Directory '{directory}' does not exist, skipping...")
            continue
        if not directory.is_dir():
            logger.warning(f"'{directory}' is not a directory, skipping...")
            continue
        for ext in ("*.rst", "*.md"):
            files.extend(rglob(directory, ext))
    return sorted(set(files))


def print_stats(all_stats: Sequence[FileStats], base_path: Path) -> None:
    if not all_stats:
        print("✨ No image references found to remove!")
        return

    print("=" * 40)
    print("📊 IMAGE REFERENCE REMOVAL REPORT")
    print("-" * 40)

    total_lines_before: int = 0
    total_lines_after: int = 0
    total_size_before: int = 0
    total_size_after: int = 0
    total_removed_refs: int = 0

    for stats in all_stats:
        try:
            rel_path: Path = stats.path.relative_to(base_path)
        except ValueError:
            rel_path = stats.path
        size_change: int = stats.size_before - stats.size_after
        change_symbol: str = "↓" if size_change > 0 else "→"

        print(f"📄 {rel_path}")
        print(f"   ├─ Image references removed: {stats.removed_refs}")
        print(f"   ├─ Lines: {stats.lines_before} → {stats.lines_after} ({stats.removed_lines:+d})")
        print(
            f"   ├─ Size: {fsz(stats.size_before)} → {fsz(stats.size_after)} ({change_symbol} {fsz(abs(size_change))})"
        )
        if stats.size_before > 0:
            print(f"   └─ Reduction: {(size_change / stats.size_before * 100):.1f}%")

        total_lines_before += stats.lines_before
        total_lines_after += stats.lines_after
        total_size_before += stats.size_before
        total_size_after += stats.size_after
        total_removed_refs += stats.removed_refs

    print("=" * 40)
    print("📈 SUMMARY")
    print("-" * 40)
    print(f"Files modified: {len(all_stats)}")
    print(f"Total image references removed: {total_removed_refs}")
    print(f"Total lines: {total_lines_before} → {total_lines_after} ({total_lines_before - total_lines_after:+d})")
    print(
        f"Total size: {fsz(total_size_before)} → {fsz(total_size_after)} "
        f"({fsz(total_size_before - total_size_after)} saved)"
    )
    if total_size_before > 0:
        print(f"Overall reduction: {((total_size_before - total_size_after) / total_size_before * 100):.1f}%")
    print("-" * 40)


def main() -> int:
    from multiprocessing.pool import AsyncResult, Pool
    from loguru import logger

    argv: list[str] = sys.argv[1:]
    directories: list[Path] = [Path(arg) for arg in argv] if argv else [Path.cwd()]

    print("🔍 Scanning for .rst and .md files...")
    files: list[Path] = collect_files(directories)
    print(f"Found {len(files)} files to process")
    if not files:
        print("No .rst or .md files found in the specified directories.")
        return 0

    print(f"⚡ Processing files in parallel with {POOL_SIZE} workers...")

    stats_list: list[FileStats] = []
    completed: int = 0
    total: int = len(files)

    with Pool(processes=POOL_SIZE) as pool:
        async_results: list[tuple[AsyncResult[FileStats | None], Path]] = [
            (pool.apply_async(process_file, (file,)), file) for file in files
        ]
        for result, file in async_results:
            completed += 1
            try:
                stats: FileStats | None = result.get()
                if stats is not None:
                    stats_list.append(stats)
            except Exception as e:  # noqa: BLE001
                logger.error(f"Error processing {file}: {e}")
            if completed % 10 == 0 or completed == total:
                print(f"  Progress: {completed}/{total} files processed")

    print(f"✅ Processed {total} files")

    base_path: Path = Path.cwd()
    stats_list.sort(key=lambda x: str(x.path))
    print_stats(stats_list, base_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
