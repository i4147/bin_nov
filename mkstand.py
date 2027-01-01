#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a standalone HTML/CSS bundler that inlines local and remote CSS, JavaScript and images into HTML files as base64 data URIs, processing files in parallel with a fixed 8-process pool.

## Goal
Given HTML/HTM/CSS files or directories, rewrite each file in place so it no longer depends on external assets: local and remote stylesheets and scripts become inline tags, local images and CSS url() references become data URIs. Logging via loguru to stderr at WARNING and above. Termux CLI tool.

## Interface
Public functions (this module has NO from __future__ import):
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; skips symlinks and _RGLIB_SKIP_DIRS (the standard heavy-dir set); unreadable directories silently skipped; slashed patterns delegate to Path.rglob.
- is_remote(url: str) -> bool: parsed scheme is http or https, or the url starts with a protocol-relative double slash.
- is_image(url: str) -> bool: the suffix of the parsed URL path is in IMAGE_EXTENSIONS.
- get_mime_type(path: str) -> str: mimetypes.guess_type first; fallback mapping for .woff2 font/woff2, .woff font/woff, .ttf font/ttf, .eot application/vnd.ms-fontobject; anything else application/octet-stream.
- fetch_remote(url: str) -> bytes | None: requests.get with a 20 second timeout (protocol-relative URLs get https: prepended); raise_for_status inside the context manager; return response.content; ANY exception is logged and yields None.
- read_local(path: Path) -> bytes | None: read_bytes or a logged None on failure.
- process_css_content(css_content: str, base_path: Path, base_url: str | None = None) -> tuple[str, int, int]: rewrite every url(...) match of CSS_URL_PATTERN (optional opening quote, body without parentheses or quotes, matching close quote) into a data URI; returns the new CSS plus counts of locally and remotely embedded assets. data: URIs and remote images are left untouched; remote non-images resolve against base_url via urljoin; local URLs have query and fragment stripped and resolve against base_path.parent.
- process_html_file(path: Path) -> dict[str, Any] and process_css_file(path: Path) -> dict[str, Any]: stats dicts with keys path (str), local (int), remote (int), time (float seconds), status ("success" or "error: {exc}").
- process_file(path: Path) -> dict[str, Any]: dispatch on lowercased suffix (.html/.htm to HTML, .css to CSS, anything else status "skipped" with zero counts).
Constants: IMAGE_EXTENSIONS (png jpg jpeg gif svg webp ico avif bmp tiff), CSS_URL_PATTERN (the compiled url() regex), TIMEOUT = 20, POOL_SIZE = 8, _RGLIB_SKIP_DIRS.
main() -> int; CLI: single positional paths nargs "*" default ["."] (files or directories; default current directory). Entry raise SystemExit(main()).

## Behavior & Invariants
HTML processing (BeautifulSoup with the html.parser builder; read utf-8; write str(soup) back to the same path; steps in this order):
1. img tags: skip src that is data: or remote; existing local images are base64-inlined into src as data:{mime};base64,{b64}; missing files are warned and left alone.
2. link rel=stylesheet tags: remote href fetched (counts remote; base_url = href) or local file read (counts local; missing warned); the CSS body is processed with process_css_content using the CSS file itself as base_path, then the link tag is replaced by a new <style> tag holding the processed CSS; failed remote fetch leaves the link untouched.
3. script tags with src: remote or local content fetched/read (missing warned; failure leaves the tag untouched) and the tag replaced by a new inline <script> tag with the content as its body.
4. style="" attributes on any tag and <style> block bodies: processed in place via process_css_content (base_path = the HTML file itself).
Any exception during processing sets status to "error: {exc}" and logs; the file is written only at the very end, so failures leave it unchanged.
CSS files: read utf-8, process_css_content with the file itself as base_path, write the result back.
main: collect targets - existing files with suffix .html/.htm/.css, plus for each directory rglob for *.html, *.htm and *.css; deduplicate by resolved path keeping first occurrence; none found -> loguru warning "No HTML or CSS files found to process." exit 0. Print "Processing {n} files across multiple CPU cores...", then a multiprocessing.Pool of POOL_SIZE workers runs process_file via apply_async; results are consumed in submission order. Per result: display path relative to the current directory when possible; status success prints "[SUCCESS] {path} ({t:.2f}s) - Embedded: {l} local, {r} remote"; status "skipped" prints nothing; other statuses log a loguru error "[ERROR] {path} - {status}". Totals accumulated across results. Ends with "Build Complete in {t:.2f}s!" and "Total globally embedded resources: {l} local, {r} remote."; exit 0 always.
loguru configured at import: remove default handlers; one stderr sink, level WARNING, colored format showing level and message.

## Constraints
Third-party as used: loguru (sinks as above), requests (requests.get(url, timeout=20) as a context manager, raise_for_status, response.content), bs4 (BeautifulSoup(html, "html.parser"); find_all; soup.new_tag; tag.replace_with). Stdlib: argparse, base64, fnmatch, mimetypes, os, pathlib, re, sys, time, typing, urllib.parse (urljoin, urlparse), multiprocessing (Pool imported inside main). Keep the fixed 8-process pool with apply_async, the in-place rewrite model, and the single-regex CSS url() substitution. Shebang: #!/data/data/com.termux/files/usr/bin/env python; main guarded.
"""

import argparse
import base64
from fnmatch import fnmatchcase
import mimetypes
import os
from pathlib import Path
import re
import sys
import time
from typing import Any
from urllib.parse import urljoin, urlparse

from loguru import logger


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


logger.remove()
logger.add(sys.stderr, level="WARNING", format="<red>{level}</red> | <cyan>{message}</cyan>")

IMAGE_EXTENSIONS: set[str] = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico", ".avif", ".bmp", ".tiff"}
CSS_URL_PATTERN: re.Pattern[str] = re.compile(r'url\((["\']?)([^)"\']+)\1\)')
TIMEOUT: int = 20
POOL_SIZE: int = 8


def is_remote(url: str) -> bool:
    return urlparse(url).scheme in ("http", "https") or url.startswith("//")


def is_image(url: str) -> bool:
    ext = Path(urlparse(url).path).suffix.lower()
    return ext in IMAGE_EXTENSIONS


def get_mime_type(path: str) -> str:
    mime, _ = mimetypes.guess_type(path)
    if not mime:
        ext = Path(path).suffix.lower()
        if ext == ".woff2":
            return "font/woff2"
        if ext == ".woff":
            return "font/woff"
        if ext == ".ttf":
            return "font/ttf"
        if ext == ".eot":
            return "application/vnd.ms-fontobject"
        return "application/octet-stream"
    return mime


def fetch_remote(url: str) -> bytes | None:
    import requests

    if url.startswith("//"):
        url = "https:" + url
    try:
        with requests.get(url, timeout=TIMEOUT) as response:
            response.raise_for_status()
            return response.content
    except Exception as e:
        logger.error(f"Failed to fetch {url}: {e}")
        return None


def read_local(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except Exception as e:
        logger.error(f"Failed to read {path}: {e}")
        return None


def process_css_content(css_content: str, base_path: Path, base_url: str | None = None) -> tuple[str, int, int]:
    loc: int = 0
    rem: int = 0

    def replacer(match: re.Match[str]) -> str:
        nonlocal loc, rem
        quote: str = match.group(1)
        url: str = match.group(2)
        if url.startswith("data:"):
            return match.group(0)
        if is_remote(url):
            if is_image(url):
                return match.group(0)
            target_url: str = urljoin(base_url, url) if base_url else url
            content = fetch_remote(target_url)
            if content:
                mime = get_mime_type(urlparse(target_url).path)
                b64 = base64.b64encode(content).decode("ascii")
                rem += 1
                return f"url({quote}data:{mime};base64,{b64}{quote})"
            return match.group(0)
        else:
            clean_url: str = url.split("?")[0].split("#")[0]
            local_file: Path = (base_path.parent / clean_url).resolve()
            if not local_file.exists():
                logger.warning(f"Missing local CSS asset referenced: {local_file}")
                return match.group(0)
            content = read_local(local_file)
            if content:
                mime = get_mime_type(str(local_file))
                b64 = base64.b64encode(content).decode("ascii")
                loc += 1
                return f"url({quote}data:{mime};base64,{b64}{quote})"
            return match.group(0)

    new_css: str = CSS_URL_PATTERN.sub(replacer, css_content)
    return new_css, loc, rem


def process_html_file(path: Path) -> dict[str, Any]:
    from bs4 import BeautifulSoup

    stats: dict[str, Any] = {"path": str(path), "local": 0, "remote": 0, "time": 0.0, "status": "success"}
    start: float = time.perf_counter()
    try:
        html_text: str = path.read_text(encoding="utf-8")
        soup: BeautifulSoup = BeautifulSoup(html_text, "html.parser")
        for img in soup.find_all("img"):
            src: str | None = img.get("src")
            if not src or src.startswith("data:"):
                continue
            if is_remote(src):
                continue
            clean_src: str = src.split("?")[0].split("#")[0]
            local_img_path: Path = (path.parent / clean_src).resolve()
            if local_img_path.exists():
                content = read_local(local_img_path)
                if content:
                    b64 = base64.b64encode(content).decode("ascii")
                    mime = get_mime_type(str(local_img_path))
                    img["src"] = f"data:{mime};base64,{b64}"
                    stats["local"] += 1
            else:
                logger.warning(f"Missing local image: {local_img_path} in {path}")
        for link in soup.find_all("link", rel="stylesheet"):
            href: str | None = link.get("href")
            if not href:
                continue
            css_text: str = ""
            base_url: str | None = None
            css_base_path: Path = path
            if is_remote(href):
                raw = fetch_remote(href)
                if raw:
                    css_text = raw.decode("utf-8", errors="ignore")
                    base_url = href
                    stats["remote"] += 1
            else:
                clean_href: str = href.split("?")[0].split("#")[0]
                local_css_path: Path = (path.parent / clean_href).resolve()
                if local_css_path.exists():
                    css_text = local_css_path.read_text(encoding="utf-8", errors="ignore")
                    css_base_path = local_css_path
                    stats["local"] += 1
                else:
                    logger.warning(f"Missing local CSS: {local_css_path} in {path}")
            if css_text:
                processed_css, c_loc, c_rem = process_css_content(css_text, css_base_path, base_url)
                stats["local"] += c_loc
                stats["remote"] += c_rem
                style_tag = soup.new_tag("style")
                style_tag.string = processed_css
                link.replace_with(style_tag)
        for script in soup.find_all("script"):
            src: str | None = script.get("src")
            if not src:
                continue
            script_text: str = ""
            if is_remote(src):
                raw = fetch_remote(src)
                if raw:
                    script_text = raw.decode("utf-8", errors="ignore")
                    stats["remote"] += 1
            else:
                clean_src = src.split("?")[0].split("#")[0]
                local_script: Path = (path.parent / clean_src).resolve()
                if local_script.exists():
                    script_text = local_script.read_text(encoding="utf-8", errors="ignore")
                    stats["local"] += 1
                else:
                    logger.warning(f"Missing local script: {local_script} in {path}")
            if script_text:
                new_script = soup.new_tag("script")
                new_script.string = script_text
                script.replace_with(new_script)
        for tag in soup.find_all(style=True):
            processed, l, r = process_css_content(tag["style"], path)
            tag["style"] = processed
            stats["local"] += l
            stats["remote"] += r
        for style in soup.find_all("style"):
            if style.string:
                processed, l, r = process_css_content(style.string, path)
                style.string = processed
                stats["local"] += l
                stats["remote"] += r
        path.write_text(str(soup), encoding="utf-8")
    except Exception as e:
        stats["status"] = f"error: {e}"
        logger.error(f"Failed to process HTML file {path}: {e}")
    stats["time"] = time.perf_counter() - start
    return stats


def process_css_file(path: Path) -> dict[str, Any]:
    stats: dict[str, Any] = {"path": str(path), "local": 0, "remote": 0, "time": 0.0, "status": "success"}
    start: float = time.perf_counter()
    try:
        content: str = path.read_text(encoding="utf-8")
        processed_css, l, r = process_css_content(content, path)
        stats["local"] += l
        stats["remote"] += r
        path.write_text(processed_css, encoding="utf-8")
    except Exception as e:
        stats["status"] = f"error: {e}"
        logger.error(f"Failed to process CSS file {path}: {e}")
    stats["time"] = time.perf_counter() - start
    return stats


def process_file(path: Path) -> dict[str, Any]:
    if path.suffix.lower() == ".html" or path.suffix.lower() == ".htm":
        return process_html_file(path)
    elif path.suffix.lower() == ".css":
        return process_css_file(path)
    return {"path": str(path), "local": 0, "remote": 0, "time": 0.0, "status": "skipped"}


def main() -> int:
    from multiprocessing import Pool

    parser = argparse.ArgumentParser(description="Standalone HTML/CSS Bundler Tool")
    parser.add_argument(
        "paths", nargs="*", default=["."], help="Files or directories to process (default: current directory)"
    )
    args = parser.parse_args()
    targets: list[Path] = []
    for p_str in args.paths:
        p = Path(p_str)
        if p.is_file() and p.suffix.lower() in (".html", ".css", ".htm"):
            targets.append(p)
        elif p.is_dir():
            targets.extend(rglob(p, "*.html"))
            targets.extend(rglob(p, "*.htm"))
            targets.extend(rglob(p, "*.css"))
    targets = list({p.resolve(): p for p in targets}.values())
    if not targets:
        logger.warning("No HTML or CSS files found to process.")
        return 0
    print(f"Processing {len(targets)} files across multiple CPU cores...\n")
    t_loc: int = 0
    t_rem: int = 0
    start_time: float = time.perf_counter()
    with Pool(processes=POOL_SIZE) as pool:
        async_results = [pool.apply_async(process_file, (p,)) for p in targets]
        for async_result in async_results:
            s: dict[str, Any] = async_result.get()
            raw_path = Path(s["path"])
            try:
                display_path: Path = raw_path.relative_to(Path.cwd())
            except ValueError:
                display_path = raw_path
            t_loc += s["local"]
            t_rem += s["remote"]
            status: str = s["status"]
            if status == "success":
                print(
                    f"[SUCCESS] {display_path} ({s['time']:.2f}s) - Embedded: {s['local']} local, {s['remote']} remote"
                )
            elif status == "skipped":
                pass
            else:
                logger.error(f"[ERROR] {display_path} - {status}")
    total_time: float = time.perf_counter() - start_time
    print(f"\nBuild Complete in {total_time:.2f}s!")
    print(f"Total globally embedded resources: {t_loc} local, {t_rem} remote.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
