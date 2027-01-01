#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an image-reference inliner for Markdown/HTML folders that embeds local images as base64 data URIs, drops unreachable remote image references, and reports every change.

## Goal

Scan a folder for .md, .html, and .htm files. Local image references are inlined as base64 data URIs inside HTML href/src attributes and Markdown image syntax; remote and local image references that are unreachable are dropped; every removal or inline action is reported on stdout at the end. Processing runs in a fixed pool of 8 worker processes.

## Interface

Constants (Final): EXT_IMAGE frozenset (.png .jpg .jpeg .gif .webp .bmp .tif .tiff .svg); HTTP_SCHEMES ("http://", "https://"); HTML_ATTR_RE matching href or src attributes with single- or double-quoted values, case-insensitive; MD_IMAGE_RE matching Markdown image syntax capturing alt text and url (optional quoted title tolerated); MD_LINK_RE matching regular Markdown links with the same url shape; DEFAULT_TIMEOUT = 8; POOL_WORKERS = 8; TARGET_EXTS (".md", ".html", ".htm").

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]
- _strip_fragment_query(u: str) -> str
- _guess_ext(u: str) -> str
- _is_remote(u: str) -> bool
- _is_local_ref(u: str) -> bool
- _is_imageish(u: str) -> bool
- _read_bytes(path: Path) -> bytes
- _local_target_resolve(base_dir: Path, u: str) -> Path | None
- _mime_for_local(path: Path) -> str
- _to_data_uri(path: Path) -> str
- _http_check(url: str, timeout: int) -> bool
- _replace_html(html: str, file_dir: Path, timeout: int) -> tuple[str, list[str]]
- _replace_md(md: str, file_dir: Path, timeout: int) -> tuple[str, list[str]]
- process_file(args: tuple[str, int]) -> list[str]
- iter_files(root: Path, exts: tuple[str, ...]) -> list[str]
- main() -> int

CLI: positional root ("Folder to scan"); --timeout type=int default DEFAULT_TIMEOUT. No other flags. Exit 0 normally; 2 when root is not a directory (loguru error "root is not a directory: {root}"); 0 with no matching files.

## Behavior & Invariants

Classification: fragment and query are stripped before extension guessing; remote means an http or https prefix; local refs are nonempty, not fragment-only, not remote; imageish means the stripped extension is in EXT_IMAGE. Local resolution rejects empty and root-relative targets (leading slash), strips fragment/query, percent-decodes, then resolves the base_dir-joined path; OSError yields None. MIME: .svg is image/svg+xml, otherwise mimetypes.guess_type with application/octet-stream fallback. Data URIs are base64 of the raw bytes. HTTP check: HEAD request first, GET fallback on any exception; success means a status below 400; all failures are False.

HTML pass (href/src): empty values, fragments, and data URIs are untouched. Remote imageish URLs with a failed check have their value emptied (attribute kept, empty quotes) and record "REMOTE_UNAVAILABLE_IMAGE {attr}={raw}"; non-image remote URLs are untouched. Local refs: unresolvable or missing files record "LOCAL_UNAVAILABLE {attr}={raw}" and keep the attribute; imageish ones inline the data URI (failures record "LOCAL_INLINE_FAILED {attr}={raw}" and keep).

Markdown pass: images first — remote imageish unavailable removes the whole image syntax (empty replacement, record "REMOTE_UNAVAILABLE_IMAGE_MD {url}"); local imageish with a missing file records "LOCAL_UNAVAILABLE_MD {url}" and keeps; successful inlining produces "![{alt}]({data_uri})" (failure records "LOCAL_INLINE_FAILED_MD {url}" and keeps). Then links — remote imageish unavailable replaces the url with empty parentheses and records "REMOTE_UNAVAILABLE_IMAGE_MD_LINK {url}"; local links with missing files record "LOCAL_UNAVAILABLE_MD_LINK {url}" and keep the text.

process_file takes a (path string, timeout) tuple, reads UTF-8 errors="replace", routes .html/.htm to the HTML pass and .md to the Markdown pass (any other suffix returns an empty report), writes back only when content changed, and returns the report line list. iter_files walks the root with the helper and returns string paths of files whose lowercase suffix is in the extension tuple.

main: resolve and validate root; collect files; with multiprocessing.Pool(POOL_WORKERS) submit one apply_async per (file, timeout) task and consume results in order — a worker exception becomes the report line "FAILED {file} {exc}"; non-list results are ignored. All report lines print at the end. loguru and multiprocessing.Pool are imported inside main.

## Constraints

; from __future__ import annotations. Stdlib only: argparse, base64, collections.abc, fnmatch, mimetypes, os, pathlib, re, typing.Final, urllib.parse, urllib.request, urllib.error; multiprocessing.Pool and loguru lazily inside main. Docstrings on every function; complete type hints. Pool size fixed at 8 with timeouts carried inside each task tuple (no CLI control of parallelism).
"""

from __future__ import annotations
import argparse
import base64
from collections.abc import Iterable
from fnmatch import fnmatchcase
import mimetypes
import os
from pathlib import Path
import re
from typing import Final
import urllib.error
from urllib.parse import unquote, urldefrag
import urllib.request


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


EXT_IMAGE: Final[frozenset[str]] = frozenset({
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".bmp",
    ".tif",
    ".tiff",
    ".svg",
})
HTTP_SCHEMES: Final[tuple[str, ...]] = ("http://", "https://")
HTML_ATTR_RE: Final[re.Pattern[str]] = re.compile(
    r'(?P<attr>href|src)\s*=\s*(?P<q>["\'])(?P<url>.*?)(?P=q)', re.IGNORECASE
)
MD_IMAGE_RE: Final[re.Pattern[str]] = re.compile(r"!\[([^\]]*?)\]\((?P<url>[^)\s]+)(?:\s+\"[^\"]*\")?\)")
MD_LINK_RE: Final[re.Pattern[str]] = re.compile(r"\[(?P<text>[^\]]*?)\]\((?P<url>[^)\s]+)(?:\s+\"[^\"]*\")?\)")
DEFAULT_TIMEOUT: Final[int] = 8
POOL_WORKERS: Final[int] = 8
TARGET_EXTS: Final[tuple[str, ...]] = (".md", ".html", ".htm")


def _strip_fragment_query(u: str) -> str:
    v, _ = urldefrag(u)
    if "?" in v:
        v = v.split("?", 1)[0]
    return v


def _guess_ext(u: str) -> str:
    p = _strip_fragment_query(u)
    return Path(p).suffix.lower()


def _is_remote(u: str) -> bool:
    s = u.strip()
    return any(s.startswith(x) for x in HTTP_SCHEMES)


def _is_local_ref(u: str) -> bool:
    s = u.strip()
    if not s:
        return False
    if s.startswith("#"):
        return False
    return not _is_remote(s)


def _is_imageish(u: str) -> bool:
    return _guess_ext(u) in EXT_IMAGE


def _read_bytes(path: Path) -> bytes:
    return path.read_bytes()


def _local_target_resolve(base_dir: Path, u: str) -> Path | None:
    s = u.strip()
    if not s:
        return None
    if s.startswith("/"):
        return None
    if "#" in s or "?" in s:
        s = _strip_fragment_query(s)
    s = unquote(s)
    try:
        return (base_dir / s).resolve()
    except OSError:
        return None


def _mime_for_local(path: Path) -> str:
    if path.suffix.lower() == ".svg":
        return "image/svg+xml"
    m, _ = mimetypes.guess_type(str(path))
    return m or "application/octet-stream"


def _to_data_uri(path: Path) -> str:
    mime = _mime_for_local(path)
    raw = _read_bytes(path)
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _http_check(url: str, timeout: int) -> bool:
    req = urllib.request.Request(url, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            code = getattr(resp, "status", 200)
            return code < 400
    except Exception:
        req = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                code = getattr(resp, "status", 200)
                return code < 400
        except Exception:
            return False


def _replace_html(html: str, file_dir: Path, timeout: int) -> tuple[str, list[str]]:
    removals: list[str] = []

    def html_attr_repl(m: re.Match[str]) -> str:
        attr = m.group("attr")
        q = m.group("q")
        url = m.group("url")
        raw = url
        target = url.strip()
        if not target or target.startswith(("#", "data:")):
            return m.group(0)
        if _is_remote(target):
            if _is_imageish(target) and not _http_check(target, timeout):
                removals.append(f"REMOTE_UNAVAILABLE_IMAGE {attr}={raw}")
                return f"{attr}={q}{q}"
            return m.group(0)
        if _is_local_ref(target):
            local_path = _local_target_resolve(file_dir, target)
            if local_path is None or not local_path.is_file():
                removals.append(f"LOCAL_UNAVAILABLE {attr}={raw}")
                return m.group(0)
            if _is_imageish(target):
                try:
                    data_uri = _to_data_uri(local_path)
                except Exception:
                    removals.append(f"LOCAL_INLINE_FAILED {attr}={raw}")
                    return m.group(0)
                return f"{attr}={q}{data_uri}{q}"
        return m.group(0)

    out = HTML_ATTR_RE.sub(html_attr_repl, html)
    return out, removals


def _replace_md(md: str, file_dir: Path, timeout: int) -> tuple[str, list[str]]:
    removals: list[str] = []

    def replace_md_images(match: re.Match[str]) -> str:
        url = match.group("url").strip()
        if not url or url.startswith(("#", "data:")):
            return match.group(0)
        if _is_remote(url):
            if _is_imageish(url) and not _http_check(url, timeout):
                removals.append(f"REMOTE_UNAVAILABLE_IMAGE_MD {url}")
                return ""
            return match.group(0)
        if _is_local_ref(url) and _is_imageish(url):
            local_path = _local_target_resolve(file_dir, url)
            if local_path is None or not local_path.is_file():
                removals.append(f"LOCAL_UNAVAILABLE_MD {url}")
                return match.group(0)
            try:
                data_uri = _to_data_uri(local_path)
            except Exception:
                removals.append(f"LOCAL_INLINE_FAILED_MD {url}")
                return match.group(0)
            text = match.group(1) or ""
            return f"![{text}]({data_uri})"
        return match.group(0)

    def replace_md_links(match: re.Match[str]) -> str:
        url = match.group("url").strip()
        if not url or url.startswith(("#", "data:")):
            return match.group(0)
        if _is_remote(url):
            if _is_imageish(url) and not _http_check(url, timeout):
                removals.append(f"REMOTE_UNAVAILABLE_IMAGE_MD_LINK {url}")
                return match.group(0).replace(f"({url})", "()")
            return match.group(0)
        if _is_local_ref(url):
            local_path = _local_target_resolve(file_dir, url)
            if local_path is None or not local_path.is_file():
                removals.append(f"LOCAL_UNAVAILABLE_MD_LINK {url}")
            return match.group(0)
        return match.group(0)

    out = MD_IMAGE_RE.sub(replace_md_images, md)
    out = MD_LINK_RE.sub(replace_md_links, out)
    return out, removals


def process_file(args: tuple[str, int]) -> list[str]:
    path_str, timeout = args
    path = Path(path_str)
    file_dir = path.parent
    content = path.read_text(encoding="utf-8", errors="replace")
    report: list[str] = []
    new_content: str = content
    suffix = path.suffix.lower()
    if suffix in (".html", ".htm"):
        new_content, report = _replace_html(content, file_dir, timeout)
    elif suffix == ".md":
        new_content, report = _replace_md(content, file_dir, timeout)
    else:
        return []
    if new_content != content:
        path.write_text(new_content, encoding="utf-8", errors="replace")
    return report


def iter_files(root: Path, exts: tuple[str, ...]) -> list[str]:
    out: list[str] = []
    for p in rglob(root, "*"):
        if p.is_file() and p.suffix.lower() in exts:
            out.append(str(p))
    return out


def main() -> int:
    from multiprocessing import Pool
    from loguru import logger

    parser = argparse.ArgumentParser()
    parser.add_argument("root", help="Folder to scan")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    args = parser.parse_args()

    root = Path(args.root).resolve()
    if not root.is_dir():
        logger.error("root is not a directory: {}", root)
        return 2

    files = iter_files(root, TARGET_EXTS)
    if not files:
        return 0

    timeout: int = args.timeout
    tasks: list[tuple[str, int]] = [(fp, timeout) for fp in files]
    all_reports: list[str] = []

    with Pool(processes=POOL_WORKERS) as pool:
        results: Iterable[object] = [pool.apply_async(process_file, (task,)) for task in tasks]
        for fp, res in zip(files, results):
            try:
                r = res.get()  # type: ignore[attr-defined]
            except Exception as e:
                all_reports.append(f"FAILED {fp} {e}")
                continue
            if isinstance(r, list):
                all_reports.extend(r)

    for line in all_reports:
        print(line)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
