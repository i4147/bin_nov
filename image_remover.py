#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a documentation image-removal CLI with five subcommands (fast, smart, markdown, remote, html) that strips image references from Markdown, HTML, RST and text files in parallel.

## Goal
Remove image syntax from documentation files: Markdown inline images, HTML img and badge markup, RST image/figure directives, and remote (http, https, or protocol-relative) image references, depending on the subcommand. Files are discovered from path arguments (or the current directory) and cleaned in place through a multiprocessing pool; per-file output is suppressed, with only a final count printed. Termux CLI.

## Interface
FileStats dataclass (slots): path: Path, removed_count: int = 0, size_before: int = 0, size_after: int = 0, lines_before: int = 0, lines_after: int = 0, error: str | None = None.
Cleaners (all take path: Path, return FileStats, and catch every exception into error=str(e)):
- clean_file_fast: one whole-text pass deleting Markdown inline images (exclamation mark, bracketed alt text, parenthesized URL) and HTML badge/img markup (a p or a element wrapping an img, or a bare img tag; case-insensitive); removed_count is 1 when anything changed else 0.
- clean_file_smart: line-oriented and extension-aware (.rst versus .md), detailed below.
- clean_file_markdown: whole-text regex pass over Markdown images, img tags, picture elements and figure elements (the element removals DOTALL and case-insensitive), then collapse runs of three or more newlines into one blank-line pair; removed_count is the number of Markdown images found; the output is written rstripped with one trailing newline.
- clean_file_remote: suffix-specific removal of ONLY remote references (prefixes http://, https://, and the protocol-relative double slash): img tags for .html/.htm, Markdown inline images for .md, RST substitution image directives for .rst/.txt.
Helpers: has_badge_domain(line) - case-insensitive regex search for any of shields.io, badge.fury.io, travis-ci.org, circleci.com, codecov.io, coveralls.io, readthedocs.org, packagist.org; is_image_ext(line) - an image suffix (.png .jpg .jpeg .gif .svg .ico .webp .bmp) followed by a question mark, hash, closing parenthesis, or end of string, case-insensitive; find_files(paths, extensions) - file arguments pass through, directories are rglob-ed once per "{star}{ext}" pattern, results sorted and deduplicated; empty paths means the current directory.
External: from dh import MAX_WORKERS (the pool worker count) and atomic_write(path, text, encoding="utf-8") (temp file plus rename). The shared _RGLIB_SKIP_DIRS and scandir-based rglob walker (skips symlinks and heavy directories) are required. Keep the regex tables as named module constants: MD_IMAGE_PATTERN, HTML_BADGE_PATTERN, RST_IMAGE_PATTERNS, MD_PATTERNS_SMART, BADGE_DOMAINS, REMOTE_PREFIXES, IMG_TAG_RE, MD_INLINE_IMG_RE, MD_REF_DEF_RE, RST_IMG_RE.
CLI (description "Remove images from documentation", required subparsers dest "mode"):
- fast: NO positional arguments (it always searches the current directory for .md and .markdown files).
- smart [paths...]: .md and .rst.
- markdown [paths...]: .md and .markdown.
- remote [extensions...]: positional nargs "*" (default .html .md .rst); always searches the current directory.
- html [paths...]: .html/.htm, cleaned with the fast cleaner.
Every subcommand prints a "No ... files found." message (wording varies per mode) and exits 0 when nothing matches; otherwise a multiprocessing.Pool of MAX_WORKERS workers maps the cleaner over the files and prints "Processed {n} files"; exit 0.

## Behavior & Invariants
smart mode: read utf-8 strictly. For .rst: a line is removed when any RST directive pattern matches (line-anchored patterns requiring an http(s) target: image directive, figure directive, or substitution-reference image directive) or when the line contains an image directive plus a badge domain or an image extension; when a removed directive is followed by an option line (stripped text starts with a colon), that following line is removed too. For .md: per line, the first matching smart pattern wins (badge-style nested link images, remote Markdown images, non-remote Markdown images, img tags); the match is substituted out and the whole line is dropped when the remainder is empty or the original line had a badge domain or image extension, otherwise the cleaned line is kept.
Writes happen only when something was removed, via atomic_write. Stats carry the removed count plus utf-8 byte sizes and newline-based line counts before and after. Errors never abort the run; every successful mode returns 0.

## Constraints
Stdlib: argparse, dataclasses, fnmatch, os, pathlib, re, typing, multiprocessing (imported inside main). External: dh.MAX_WORKERS and dh.atomic_write as above. Keep the per-suffix cleaner dispatch, the named regex tables, the pool.map parallelism, and atomic in-place writes. Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required; main guarded.

## Known Issues
- The shipped IMG_TAG_RE only matched src values of exactly one character (a missing quantifier), making the html/htm branch of remote removal inert; the fixed pattern must capture an arbitrary src value and remove the whole tag when that value starts with a remote prefix.
- The fourth smart Markdown pattern has the same single-character src defect; it must match arbitrary img src values.
- In the smart .rst handling, the option-line skip was written as a loop-variable increment, a no-op; the fixed behavior drops the following colon-prefixed option line as specified above.
- The module docstring advertises a BeautifulSoup-based html mode, but there is no bs4 dependency: the html subcommand intentionally reuses the fast regex cleaner.
- The remote subcommand's positional is named extensions and accepts no paths; it always searches the current directory.
"""

from __future__ import annotations
import argparse
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
from typing import TYPE_CHECKING, Any, Optional

from dh import MAX_WORKERS, atomic_write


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


@dataclass(slots=True)
class FileStats:
    path: Path
    removed_count: int = 0
    size_before: int = 0
    size_after: int = 0
    lines_before: int = 0
    lines_after: int = 0
    error: Optional[str] = None


MD_IMAGE_PATTERN = re.compile(r"!\[.*?\]\(.*?\)")
HTML_BADGE_PATTERN = re.compile(
    r"<p\b[^>]*>[\s\S]*?<img\b[\s\S]*?</p>|" r"<a\b[^>]*>\s*<img\b[\s\S]*?</a>|" r"<img\b[^>]*/?>", re.IGNORECASE
)
RST_IMAGE_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"^\s*\.\.\ +image::\s+https?://[^\s]+", re.IGNORECASE | re.MULTILINE),
    re.compile(r"^\s*\.\.\ +figure::\s+https?://[^\s]+", re.IGNORECASE | re.MULTILINE),
    re.compile(r"^\s*\.\.\ +\|.*\|\s+image::\s+https?://[^\s]+", re.IGNORECASE | re.MULTILINE),
]
MD_PATTERNS_SMART: list[re.Pattern[str]] = [
    re.compile(r"^\[!\[.*?\]\(https?://[^\)]+\)\]\(https?://[^\)]+\)", re.MULTILINE),
    re.compile(r"!\[.*?\]\(https?://[^\)]+\)", re.MULTILINE),
    re.compile(r"!\[.*?\]\((?!https?://)[^\)]+\)", re.MULTILINE),
    re.compile(r'<img[^>]+src\s*=\s*["\'][^"\']["\'][^>]*>', re.IGNORECASE),
]
BADGE_DOMAINS: list[str] = [
    "shields.io",
    "badge.fury.io",
    "travis-ci.org",
    "circleci.com",
    "codecov.io",
    "coveralls.io",
    "readthedocs.org",
    "packagist.org",
]
REMOTE_PREFIXES: tuple[str, str, str] = ("http://", "https://", "//")
IMG_TAG_RE = re.compile(r'<img\b[^>]*\bsrc\s*=\s*["\']([^"\']) ["\'][^>]*>', re.IGNORECASE)
MD_INLINE_IMG_RE = re.compile(r"!\[.*?\]\((.*?)\)", re.IGNORECASE)
MD_REF_DEF_RE = re.compile(r"^\s*\[(.*?)\]:\s*(\S+)", re.MULTILINE)
RST_IMG_RE = re.compile(r"^\s*\.\.\ \|[^|]+\|\ image::\ https?://[^\s]+.*$", re.MULTILINE)


def has_badge_domain(line: str) -> bool:
    return any(re.search(domain, line, re.IGNORECASE) for domain in BADGE_DOMAINS)


def is_image_ext(line: str) -> bool:
    return bool(re.search(r"\.(?:png|jpg|jpeg|gif|svg|ico|webp|bmp)(?:\?|#|$|\))", line, re.IGNORECASE))


def clean_file_fast(path: Path) -> FileStats:

    try:
        content = path.read_text(encoding="utf-8", errors="ignore")
        cleaned = MD_IMAGE_PATTERN.sub("", content)
        cleaned = HTML_BADGE_PATTERN.sub("", cleaned)
        changed = content != cleaned
        if changed:
            atomic_write(path, cleaned, encoding="utf-8")
        return FileStats(path, 1 if changed else 0)
    except Exception as e:
        return FileStats(path, 0, error=str(e))


def clean_file_smart(path: Path) -> FileStats:

    try:
        content = path.read_text(encoding="utf-8")
        removed = 0
        lines_before = content.count("\n") + 1
        size_before = len(content.encode("utf-8"))
        suffix = path.suffix.lower()
        if suffix == ".rst":
            lines = content.split("\n")
            new_lines = []
            for i, line in enumerate(lines):
                should_remove = any(p.match(line) for p in RST_IMAGE_PATTERNS)
                if should_remove or ("image::" in line and (has_badge_domain(line) or is_image_ext(line))):
                    removed += 1
                    if i + 1 < len(lines) and lines[i + 1].strip().startswith(":"):
                        i += 1
                else:
                    new_lines.append(line)
            content = "\n".join(new_lines)
        elif suffix == ".md":
            lines = content.split("\n")
            new_lines = []
            for line in lines:
                should_remove = False
                for pattern in MD_PATTERNS_SMART:
                    if pattern.search(line):
                        cleaned = pattern.sub("", line).strip()
                        if not cleaned or (has_badge_domain(line) or is_image_ext(line)):
                            should_remove = True
                            removed += 1
                        else:
                            line = cleaned
                        break
                if not should_remove:
                    new_lines.append(line)
            content = "\n".join(new_lines)
        if removed > 0:
            atomic_write(path, content, encoding="utf-8")
        lines_after = content.count("\n") + 1
        size_after = len(content.encode("utf-8"))
        return FileStats(path, removed, size_before, size_after, lines_before, lines_after)
    except Exception as e:
        return FileStats(path, 0, error=str(e))


def clean_file_markdown(path: Path) -> FileStats:

    try:
        content = path.read_text(encoding="utf-8")
        original = content
        removed = 0
        content = MD_IMAGE_PATTERN.sub("", content)
        removed += len(re.findall(MD_IMAGE_PATTERN, original))
        content = re.sub(r"<img\s+[^>]*/?>", "", content, flags=re.IGNORECASE)
        content = re.sub(r"<picture\s*>.*?</picture>", "", content, flags=re.DOTALL | re.IGNORECASE)
        content = re.sub(r"<figure\s*>.*?</figure>", "", content, flags=re.DOTALL | re.IGNORECASE)
        content = re.sub(r"\n\n\n+", "\n\n", content)
        if content != original:
            atomic_write(path, content.rstrip() + "\n", encoding="utf-8")
        return FileStats(path, removed, len(original.encode("utf-8")), len(content.encode("utf-8")))
    except Exception as e:
        return FileStats(path, 0, error=str(e))


def clean_file_remote(path: Path) -> FileStats:

    try:
        original = path.read_text(encoding="utf-8", errors="ignore")
        modified = original
        removed = 0
        if path.suffix.lower() in {".html", ".htm"}:

            def repl(m: re.Match[str]) -> str:
                nonlocal removed
                src = m.group(1)
                if src.startswith(REMOTE_PREFIXES):
                    removed += 1
                    return ""
                return m.group(0)

            modified = IMG_TAG_RE.sub(repl, modified)
        elif path.suffix.lower() == ".md":

            def inline_repl(m: re.Match[str]) -> str:
                nonlocal removed
                url = m.group(1)
                if url.startswith(REMOTE_PREFIXES):
                    removed += 1
                    return ""
                return m.group(0)

            modified = MD_INLINE_IMG_RE.sub(inline_repl, modified)
        elif path.suffix.lower() in {".rst", ".txt"}:

            def rst_repl(m: Any) -> str:
                nonlocal removed
                removed += 1
                return ""

            modified = RST_IMG_RE.sub(rst_repl, modified)
        if modified != original:
            atomic_write(path, modified, encoding="utf-8")
        return FileStats(path, removed, len(original.encode("utf-8")), len(modified.encode("utf-8")))
    except Exception as e:
        return FileStats(path, 0, error=str(e))


def find_files(paths: list[str], extensions: tuple[str, ...]) -> list[Path]:

    files = []
    search_paths = [Path(p) for p in paths] if paths else [Path.cwd()]
    for sp in search_paths:
        if sp.is_file():
            files.append(sp)
        elif sp.is_dir():
            for ext in extensions:
                files.extend(rglob(sp, f"*{ext}"))
    return sorted(set(files))


def main() -> int:

    import multiprocessing as mp

    parser = argparse.ArgumentParser(description="Remove images from documentation")
    subparsers = parser.add_subparsers(dest="mode", required=True)
    fast_parser = subparsers.add_parser("fast", help="Fast MD/HTML removal")
    smart_parser = subparsers.add_parser("smart", help="Smart badge/remote removal")
    smart_parser.add_argument("paths", nargs="*", help="Paths to process")
    md_parser = subparsers.add_parser("markdown", help="Markdown-only removal")
    md_parser.add_argument("paths", nargs="*", help="Paths to process")
    remote_parser = subparsers.add_parser("remote", help="Remote URL removal")
    remote_parser.add_argument("extensions", nargs="*", default=[".html", ".md", ".rst"], help="File extensions")
    html_parser = subparsers.add_parser("html", help="HTML BeautifulSoup removal")
    html_parser.add_argument("paths", nargs="*", help="Paths to process")
    args = parser.parse_args()
    if args.mode == "fast":
        files = find_files([], (".md", ".markdown"))
        if not files:
            print("No markdown files found.")
            return 0
        with mp.Pool(MAX_WORKERS) as pool:
            results = pool.map(clean_file_fast, files)
        print(f"Processed {len(results)} files")
        return 0
    elif args.mode == "smart":
        files = find_files(args.paths, (".md", ".rst"))
        if not files:
            print("No files found.")
            return 0
        with mp.Pool(MAX_WORKERS) as pool:
            results = pool.map(clean_file_smart, files)
        print(f"Processed {len(results)} files")
        return 0
    elif args.mode == "markdown":
        files = find_files(args.paths, (".md", ".markdown"))
        if not files:
            print("No markdown files found.")
            return 0
        with mp.Pool(MAX_WORKERS) as pool:
            results = pool.map(clean_file_markdown, files)
        print(f"Processed {len(results)} files")
        return 0
    elif args.mode == "remote":
        exts = tuple(args.extensions) if args.extensions else (".html", ".md", ".rst")
        files = find_files([], exts)
        if not files:
            print("No files found.")
            return 0
        with mp.Pool(MAX_WORKERS) as pool:
            results = pool.map(clean_file_remote, files)
        print(f"Processed {len(results)} files")
        return 0
    elif args.mode == "html":
        files = find_files(args.paths, (".html", ".htm"))
        if not files:
            print("No HTML files found.")
            return 0
        with mp.Pool(MAX_WORKERS) as pool:
            results = pool.map(clean_file_fast, files)
        print(f"Processed {len(results)} files")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
