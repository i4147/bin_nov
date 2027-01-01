#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement xbase64_assets.py, a Termux utility that scans HTML, CSS, and JavaScript-family source files for embedded base64 data URIs, decodes each payload, identifies its file type from content signatures, saves the decoded bytes into categorized asset folders under content-hashed names, and rewrites the source files to reference the extracted assets with relative paths.

## Goal

Input: one or more path strings from the command line (default: the current directory). Output: an assets directory (named assets, relative to the working directory) with images, fonts, videos, and data subfolders holding the decoded payloads; the matched source files are rewritten in place with the data URIs replaced by asset references; a summary of counts, replacements, timing, and per-category asset statistics prints to stdout. Processing runs concurrently: file discovery uses a thread pool and per-file processing uses a multiprocessing pool sized by the shared MAX_WORKERS constant. Individual failures (unreadable files, undecodable payloads, undetectable types) are logged and never abort the run.

## Interface

No argparse: main() takes paths from sys.argv[1:], defaulting to a single dot entry; it returns None and the script entry raises SystemExit around it, so the process exits 0 after a normal run. On startup logging is configured by resetting loguru and adding two handlers: a stdout handler at INFO level with a colored timestamp, level, module:function:line, and message format, and a rotating file handler named extract_base64_assets.log at DEBUG level with a plain timestamp format, ten-megabyte rotation, and one-week retention.

Constants: SUPPORTED_EXT = the set .html, .css, .js, .jsx, .tsx, .ts; ASSETS_DIR = the relative Path assets; CHUNK_SIZE = 8192; MAX_FILE_SIZE = 104857600 (one hundred MiB); BASE64_SIGNATURES, a mapping of MIME type to (signature bytes, extension, category) triples.

Data classes (all slotted): Base64Match with fields path (Path), start_pos (int), end_pos (int), base64_str (str), context (str, the full matched text), match_type (str, the pattern name); ExtractedAsset with original_file, asset_path, asset_url, base64_match, extracted_bytes; ProcessingResult with path, success, extracted_count, replaced_count, error (optional str), duration (float seconds, default 0.0).

Public API:

- detect_base64_mime_type(data: bytes) -> tuple of three optionals (mime, extension, category), cached with an lru_cache of 256 entries: data shorter than four bytes yields three Nones. The ordered checks are authoritative and must be preserved: the PNG signature (bytes 89 50 4E 47 0D 0A 1A 0A) gives image/png with .png in images; JPEG (FF D8 FF) gives image/jpeg .jpg; either GIF signature (GIF87a or GIF89a) gives image/gif .gif; RIFF with WEBP at byte offset eight gives image/webp .webp; a document starting with the XML declaration or an svg tag within the first 100 bytes gives image/svg+xml .svg; the WOFF2 marker wOF2 gives font/woff2 .woff2 and wOFF gives font/woff .woff, both fonts; the TTF signature (00 01 00 00) or the literal true gives font/ttf .ttf; OTTO gives font/otf .otf; a leading brace or bracket gives application/json .json in data; the MP4 ftyp box (either the 24-byte or 32-byte length variant followed by ftypmp42) gives video/mp4 .mp4 in videos; the icon signature (00 00 01 00) gives image/x-icon .ico; BM gives image/bmp .bmp; finally a text heuristic over the first 256 bytes (more than 80 percent printable ASCII plus tab, newline, carriage return) gives text/plain .txt in data; anything else returns three Nones.
- Base64PatternDetector with a PATTERNS dict of five compiled case-insensitive verbose regexes named url, src, href, data_uri, and background. All five match a data URI of the form data: followed by a MIME token, optional parameters, the base64 marker, and a payload of base64 alphabet characters with at most two trailing equals signs. Their contexts differ: url wraps in a CSS url() call with optional quotes; src and href require the attribute name, an equals sign, and a quoted value; data_uri matches bare anywhere; background requires a background or background-image declaration containing a url() call. find_all_base64(text: str, path: Path) -> list[Base64Match] iterates the patterns in definition order, keeps only valid base64 payloads, deduplicates identical payloads across patterns by their md5 digest, skips payloads shorter than 64 characters, and records the span, payload, matched text, and pattern name. is_valid_base64(s: str) -> bool pads the string with equals signs to a multiple of four when needed and decodes with validation enabled; any failure is invalid.
- TreeSitterParser: constructed with available False and an empty parser table; parse_file(path) reads the file as UTF-8 ignoring decode errors and returns the text or None with the read error logged. It performs plain text extraction, no grammar parsing.
- AssetExtractor(assets_dir: Path = ASSETS_DIR): construction creates the assets directory with parents and the four subfolders images, fonts, videos, data. extract_asset(match: Base64Match) -> ExtractedAsset | None: normalizes the payload by removing embedded newline and carriage-return characters and padding to a multiple of four, decodes with validation, detects the type; an undetected type logs a warning and falls back to deriving an extension from the data URI's MIME prefix via mimetypes.guess_extension (defaulting to .bin) with category data. The asset file name is the first sixteen hex characters of the sha256 of the decoded bytes followed by the extension, placed under the category folder; an existing file is reused without rewriting (making extraction idempotent and safe under concurrent workers with equal content); otherwise the bytes are written. asset_url is the posix-style relative path from the source file's parent directory to the asset file; on any exception the failure is logged and None returned.
- FileProcessor(asset_extractor): process_file(path: Path) -> ProcessingResult measures duration from construction of the result; a missing file, a file over the size cap, or a read failure returns a failed result carrying a descriptive error. Content is read as UTF-8 ignoring errors; no matches returns a successful zero-count result. Each match is extracted; successful extractions build a replacement reference by file type: CSS files get url('asset_url'); HTML files get href="asset_url" when the matched context contains an href attribute, otherwise src="asset_url"; every other extension gets a plain quoted "asset_url". The original matched text is replaced with the new reference throughout the content (plain string replacement, so identical contexts are replaced everywhere), and the modified content is written back atomically through the shared atomic_write helper; a per-file progress line prints extracted and replaced counts. Any unexpected exception yields a failed result with the error string.
- FileDiscovery.discover_files(paths: list[str]) -> list[Path]: each path string is resolved; missing paths log a warning and are skipped; a file path is kept when its lowercased suffix is supported; a directory is searched on a ThreadPoolExecutor with MAX_WORKERS workers, where the directory walk uses the rglob helper, skips any path containing a shared SKIP_DIRS component, skips symlinks, and keeps supported files; discovery errors are logged and partial results kept. The combined list is deduplicated preserving first-seen order and returned sorted.
- process_file_task(args: tuple[Path, AssetExtractor]) -> ProcessingResult: the worker entry point; builds a FileProcessor from the (pickled) shared extractor and processes one file.
- Base64AssetExtractor(paths: list[str] | None = None): defaults paths to the dot entry, builds its AssetExtractor at construction, and accumulates results. run(): prints a banner and the searched paths, discovers files, and returns early with a warning when none are found; otherwise prints the supported-file count with thousands separators and the worker count, submits one task per file to a multiprocessing Pool of MAX_WORKERS processes, and collects results in submission order with a sixty-second get timeout, logging retrieval errors, printing a progress line every ten files and at completion, then printing the summary. _print_summary(): prints totals of processed, successful, and failed files, extracted and replaced counts with thousands separators, and total processing time; failed files are listed with path and error; a detailed block sorted by extracted count descending lists each file with any activity in fixed-width columns; finally the resolved assets directory is printed with a total asset count and per-category file counts and kilobyte sizes for non-empty categories.

## Behavior & Invariants

- Content-hash naming guarantees the same payload always maps to the same asset file, so repeated runs and parallel workers converge instead of duplicating assets; existing assets are never rewritten.
- Source rewrites are atomic (temporary file plus rename through the shared helper) and preserve everything outside the matched contexts.
- The pipeline never raises out of a per-file unit: read errors, decode errors, and worker exceptions degrade to failed ProcessingResults or logged warnings.
- Duration accounting is per file, summed in the summary.

## Constraints

- ; module starts with from __future__ import annotations.
- Stdlib modules: base64, dataclasses, datetime, fnmatch, functools (lru_cache), hashlib, mimetypes, os, pathlib, re, sys, typing; concurrent.futures and multiprocessing imported locally by their consumers.
- External dependencies as used: the dh helper library providing MAX_WORKERS (int worker count), SKIP_DIRS (set of directory names to prune), and atomic_write(path, content, encoding="utf-8") performing an atomic file write; loguru for logging (debug, info, warning, error, plus handler configuration with rotation and retention), imported locally at each use site.
- Keep the regex-first detection design, the ordered signature table for type detection, the per-type replacement formatting, and the two-level concurrency model (thread-pool discovery, process-pool processing).

## Known Issues

- The module docstring promises tree-sitter-based detection and a JSON report; the actual contract is regex-only detection and a printed text summary. Implement the printed summary; do not invent a JSON report or a tree-sitter grammar path.
- BASE64_SIGNATURES contains duplicate dictionary keys (two GIF entries, two svg entries, two woff entries, and a woff entry whose signature is the WOFF2 marker), so earlier entries collapse away; the authoritative behavior is detect_base64_mime_type's ordered check chain, which also handles WOFF2 versus WOFF correctly. Keep the constant only as documentation.
- The asset URL is computed with Path.relative_to between a possibly absolute source path and the relative ASSETS_DIR, which raises ValueError whenever the scanned paths were resolved to absolute form (the default behavior of the discovery step), causing every extraction to fail silently. The intended behavior: relativize after resolving both the asset path and the source file's parent (for example with an os.path.relpath-style computation) so a correct posix relative URL is always produced.
- The replacement step uses plain string replacement of the matched context, which also rewrites identical occurrences matched by other patterns; this is accepted behavior, but implementations must be aware that one data URI can be counted once and replaced everywhere it appears.
- CHUNK_SIZE is defined but unused; keep the constant for compatibility.
"""

from __future__ import annotations
import base64
from dataclasses import dataclass
from datetime import datetime
from fnmatch import fnmatchcase
from functools import lru_cache
import hashlib
import mimetypes
import os
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Any

from dh import MAX_WORKERS, SKIP_DIRS, atomic_write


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


SUPPORTED_EXT: set[str] = {".html", ".css", ".js", ".jsx", ".tsx", ".ts"}
ASSETS_DIR: Path = Path("assets")
CHUNK_SIZE: int = 8192
MAX_FILE_SIZE: int = 100 * 1024 * 1024
BASE64_SIGNATURES: dict[str, tuple[bytes, str, str]] = {
    "image/png": (b"\x89PNG\r\n\x1a\n", ".png", "images"),
    "image/jpeg": (b"\xff\xd8\xff", ".jpg", "images"),
    "image/gif": (b"GIF87a", ".gif", "images"),
    "image/gif": (b"GIF89a", ".gif", "images"),
    "image/webp": (b"RIFF", ".webp", "images"),
    "image/svg+xml": (b"<?xml", ".svg", "images"),
    "image/svg+xml": (b"<svg", ".svg", "images"),
    "font/woff": (b"wOF2", ".woff2", "fonts"),
    "font/woff": (b"wOF2", ".woff2", "fonts"),
    "font/ttf": (b"\x00\x01\x00\x00", ".ttf", "fonts"),
    "application/x-font-ttf": (b"\x00\x01\x00\x00", ".ttf", "fonts"),
    "application/json": (b"{", ".json", "data"),
    "text/plain": (b"text", ".txt", "data"),
}


@dataclass(slots=True)
class Base64Match:
    path: Path
    start_pos: int
    end_pos: int
    base64_str: str
    context: str
    match_type: str


@dataclass(slots=True)
class ExtractedAsset:
    original_file: Path
    asset_path: Path
    asset_url: str
    base64_match: Base64Match
    extracted_bytes: bytes


@dataclass(slots=True)
class ProcessingResult:
    path: Path
    success: bool
    extracted_count: int
    replaced_count: int
    error: str | None = None
    duration: float = 0.0


@lru_cache(maxsize=256)
def detect_base64_mime_type(data: bytes) -> tuple[str | None, str | None, str | None]:
    if not data or len(data) < 4:
        return (None, None, None)
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ("image/png", ".png", "images")
    if data.startswith(b"\xff\xd8\xff"):
        return ("image/jpeg", ".jpg", "images")
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ("image/gif", ".gif", "images")
    if data.startswith(b"RIFF") and len(data) > 12 and data[8:12] == b"WEBP":
        return ("image/webp", ".webp", "images")
    if b"<?xml" in data[:100] or b"<svg" in data[:100]:
        return ("image/svg+xml", ".svg", "images")
    if data.startswith(b"wOF2"):
        return ("font/woff2", ".woff2", "fonts")
    if data.startswith(b"wOFF"):
        return ("font/woff", ".woff", "fonts")
    if data.startswith((b"\x00\x01\x00\x00", b"true")):
        return ("font/ttf", ".ttf", "fonts")
    if data.startswith(b"OTTO"):
        return ("font/otf", ".otf", "fonts")
    if data.startswith((b"{", b"[")):
        return ("application/json", ".json", "data")
    if data.startswith((b"\x00\x00\x00\x18ftypmp42", b"\x00\x00\x00 ftypmp42")):
        return ("video/mp4", ".mp4", "videos")
    if data.startswith(b"\x00\x00\x01\x00"):
        return ("image/x-icon", ".ico", "images")
    if data.startswith(b"BM"):
        return ("image/bmp", ".bmp", "images")
    try:
        text_chars = sum(1 for b in data[:256] if 32 <= b < 127 or b in (9, 10, 13))
        if text_chars / min(256, len(data)) > 0.8:
            return ("text/plain", ".txt", "data")
    except Exception:
        pass
    return (None, None, None)


class Base64PatternDetector:
    BASE64 = r"[A-Za-z0-9+/]+={0,2}"
    PATTERNS: dict[str, re.Pattern] = {
        "url": re.compile(
            rf"""
            url\s*\(\s*["']?
            data:
            (?P<mime>[^;,)\s]+)
            (?:;[^,)]*)?
            ;base64\s*,\s*
            (?P<data>{BASE64})
            ["']?\s*\)
            """,
            re.IGNORECASE | re.VERBOSE,
        ),
        "src": re.compile(
            rf"""
            \bsrc\s*=\s*["']
            data:
            (?P<mime>[^;,]+)
            (?:;[^,]*)?
            ;base64\s*,\s*
            (?P<data>{BASE64})
            ["']
            """,
            re.IGNORECASE | re.VERBOSE,
        ),
        "href": re.compile(
            rf"""
            \bhref\s*=\s*["']
            data:
            (?P<mime>[^;,]+)
            (?:;[^,]*)?
            ;base64\s*,\s*
            (?P<data>{BASE64})
            ["']
            """,
            re.IGNORECASE | re.VERBOSE,
        ),
        "data_uri": re.compile(
            rf"""
            data:
            (?P<mime>[^;,]+)
            (?:;[^,]*)?
            ;base64\s*,\s*
            (?P<data>{BASE64})
            """,
            re.IGNORECASE | re.VERBOSE,
        ),
        "background": re.compile(
            rf"""
            \bbackground(?:-image)?\s*:\s*
            url\s*\(\s*["']?
            data:
            (?P<mime>[^;,)\s]+)
            (?:;[^,)]*)?
            ;base64\s*,\s*
            (?P<data>{BASE64})
            ["']?\s*\)
            """,
            re.IGNORECASE | re.VERBOSE,
        ),
    }

    @staticmethod
    def find_all_base64(text: str, path: Path) -> list[Base64Match]:

        matches: list[Base64Match] = []
        seen_hashes: set[str] = set()
        for pattern_name, pattern in Base64PatternDetector.PATTERNS.items():
            for match in pattern.finditer(text):
                mime_type = match.group("mime")
                base64_str = match.group("data")
                if not Base64PatternDetector.is_valid_base64(base64_str):
                    continue
                hash_key = hashlib.md5(base64_str.encode()).hexdigest()
                if hash_key in seen_hashes:
                    continue
                seen_hashes.add(hash_key)
                if len(base64_str) < 64:
                    continue
                matches.append(
                    Base64Match(
                        path=path,
                        start_pos=match.start(),
                        end_pos=match.end(),
                        base64_str=base64_str,
                        context=match.group(0),
                        match_type=pattern_name,
                    )
                )
        return matches

    @staticmethod
    def is_valid_base64(s: str) -> bool:

        try:
            s_bytes = bytes(s, "utf-8") if isinstance(s, str) else s
            if len(s_bytes) % 4 != 0:
                s_bytes = s_bytes + b"=" * (4 - len(s_bytes) % 4)
            base64.b64decode(s_bytes, validate=True)
            return True
        except Exception:
            return False


class TreeSitterParser:
    def __init__(self) -> None:
        self.available = False
        self.parsers: dict[str, Any] = {}

    def parse_file(self, path: Path) -> str | None:

        from loguru import logger

        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                return f.read()
        except Exception as e:
            logger.error(f"Error reading file {path}: {e}")
            return None


class AssetExtractor:
    def __init__(self, assets_dir: Path = ASSETS_DIR) -> None:
        self.assets_dir = assets_dir
        self.extracted_assets: list[ExtractedAsset] = []
        self._ensure_assets_dir()

    def _ensure_assets_dir(self) -> None:
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        for subdir in ["images", "fonts", "videos", "data"]:
            (self.assets_dir / subdir).mkdir(exist_ok=True)

    def extract_asset(self, match: Base64Match) -> ExtractedAsset | None:

        from loguru import logger

        try:
            base64_data = match.base64_str.replace("\n", "").replace("\r", "")
            padding = 4 - (len(base64_data) % 4)
            if padding != 4:
                base64_data += "=" * padding
            decoded_bytes = base64.b64decode(base64_data, validate=True)
            mime_type, ext, category = detect_base64_mime_type(decoded_bytes)
            if not mime_type:
                logger.warning(f"Could not detect MIME type for base64 in {match.path}")
                if "data:" in match.context:
                    try:
                        hint = match.context.split("data:")[1].split(";")[0]
                        ext = mimetypes.guess_extension(hint) or ".bin"
                        category = "data"
                    except Exception:
                        ext = ".bin"
                        category = "data"
                else:
                    ext = ".bin"
                    category = "data"
            file_hash = hashlib.sha256(decoded_bytes).hexdigest()[:16]
            filename = f"{file_hash}{ext}"
            asset_path = self.assets_dir / (category or "data") / filename
            if asset_path.exists():
                logger.debug(f"Asset already exists: {asset_path}")
                asset_url = asset_path.relative_to(match.path.parent).as_posix()
                return ExtractedAsset(
                    original_file=match.path,
                    asset_path=asset_path,
                    asset_url=asset_url,
                    base64_match=match,
                    extracted_bytes=decoded_bytes,
                )
            with open(asset_path, "wb") as f:
                f.write(decoded_bytes)
            logger.debug(f"Extracted asset: {asset_path} ({len(decoded_bytes)} bytes)")
            asset_url = asset_path.relative_to(match.path.parent).as_posix()
            return ExtractedAsset(
                original_file=match.path,
                asset_path=asset_path,
                asset_url=asset_url,
                base64_match=match,
                extracted_bytes=decoded_bytes,
            )
        except Exception as e:
            logger.error(f"Failed to extract asset from {match.path}: {e}")
            return None


class FileProcessor:
    def __init__(self, asset_extractor: AssetExtractor) -> None:
        self.extractor = asset_extractor
        self.parser = TreeSitterParser()

    def process_file(self, path: Path) -> ProcessingResult:

        from loguru import logger

        start_time = datetime.now()
        try:
            if not path.exists():
                return ProcessingResult(
                    path=path,
                    success=False,
                    extracted_count=0,
                    replaced_count=0,
                    error=f"File not found: {path}",
                    duration=(datetime.now() - start_time).total_seconds(),
                )
            if path.stat().st_size > MAX_FILE_SIZE:
                return ProcessingResult(
                    path=path,
                    success=False,
                    extracted_count=0,
                    replaced_count=0,
                    error=f"File too large: {path.stat().st_size} bytes",
                    duration=(datetime.now() - start_time).total_seconds(),
                )
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
            except Exception as e:
                return ProcessingResult(
                    path=path,
                    success=False,
                    extracted_count=0,
                    replaced_count=0,
                    error=f"Failed to read file: {e}",
                    duration=(datetime.now() - start_time).total_seconds(),
                )
            matches = Base64PatternDetector.find_all_base64(content, path)
            if not matches:
                logger.debug(f"No base64 found in {path}")
                return ProcessingResult(
                    path=path,
                    success=True,
                    extracted_count=0,
                    replaced_count=0,
                    duration=(datetime.now() - start_time).total_seconds(),
                )
            replacements: list[tuple[str, str]] = []
            extracted_count = 0
            for match in matches:
                extracted_asset = self.extractor.extract_asset(match)
                if extracted_asset:
                    extracted_count += 1
                    if path.suffix.lower() == ".css":
                        new_reference = f"url('{extracted_asset.asset_url}')"
                    elif path.suffix.lower() in {".html", ".htm"}:
                        if "href=" in match.context:
                            new_reference = f'href="{extracted_asset.asset_url}"'
                        else:
                            new_reference = f'src="{extracted_asset.asset_url}"'
                    else:
                        new_reference = f'"{extracted_asset.asset_url}"'
                    replacements.append((match.context, new_reference))
            if not replacements:
                return ProcessingResult(
                    path=path,
                    success=True,
                    extracted_count=0,
                    replaced_count=0,
                    duration=(datetime.now() - start_time).total_seconds(),
                )
            modified_content = content
            for old_ref, new_ref in replacements:
                modified_content = modified_content.replace(old_ref, new_ref)
            self._write_file_atomic(path, modified_content)
            print(f"Processed {path.name}: extracted={extracted_count}, replaced={len(replacements)}")
            return ProcessingResult(
                path=path,
                success=True,
                extracted_count=extracted_count,
                replaced_count=len(replacements),
                duration=(datetime.now() - start_time).total_seconds(),
            )
        except Exception as e:
            logger.error(f"Unexpected error processing {path}: {e}")
            return ProcessingResult(
                path=path,
                success=False,
                extracted_count=0,
                replaced_count=0,
                error=str(e),
                duration=(datetime.now() - start_time).total_seconds(),
            )

    @staticmethod
    def _write_file_atomic(path: Path, content: str) -> None:

        from loguru import logger

        atomic_write(path, content, encoding="utf-8")
        logger.debug(f"Updated file: {path}")


class FileDiscovery:
    @staticmethod
    def discover_files(paths: list[str]) -> list[Path]:

        from concurrent.futures import ThreadPoolExecutor
        from loguru import logger

        discovered: list[Path] = []
        seen: set[Path] = set()
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            futures = []
            for path_str in paths:
                path = Path(path_str).resolve()
                if not path.exists():
                    logger.warning(f"Path not found: {path}")
                    continue
                if path.is_file():
                    if path.suffix.lower() in SUPPORTED_EXT:
                        discovered.append(path)
                else:
                    futures.append(executor.submit(FileDiscovery._discover_in_directory, path))
            for future in futures:
                try:
                    discovered.extend(future.result())
                except Exception as e:
                    logger.error(f"Error during file discovery: {e}")
        unique_files = []
        for f in discovered:
            if f not in seen:
                unique_files.append(f)
                seen.add(f)
        return sorted(unique_files)

    @staticmethod
    def _discover_in_directory(directory: Path) -> list[Path]:

        from loguru import logger

        files: list[Path] = []
        try:
            for item in rglob(directory, "*"):
                if any(part in SKIP_DIRS for part in item.parts):
                    continue
                if item.is_symlink():
                    continue
                if item.is_file() and item.suffix.lower() in SUPPORTED_EXT:
                    files.append(item)
        except Exception as e:
            logger.error(f"Error discovering files in {directory}: {e}")
        return files


def process_file_task(args: tuple[Path, AssetExtractor]) -> ProcessingResult:
    path, asset_extractor = args
    processor = FileProcessor(asset_extractor)
    return processor.process_file(path)


class Base64AssetExtractor:
    def __init__(self, paths: list[str] | None = None) -> None:
        self.paths = paths or ["."]
        self.asset_extractor = AssetExtractor()
        self.results: list[ProcessingResult] = []

    def run(self) -> None:

        from multiprocessing import Pool
        from loguru import logger

        print("=" * 70)
        print("Base64 Asset Extractor")
        print("=" * 70)
        print(f"Discovering files in: {', '.join(self.paths)}")
        files = FileDiscovery.discover_files(self.paths)
        if not files:
            logger.warning("No supported files found")
            return
        print(f"Found {len(files):,} supported files")
        print(f"Processing with {MAX_WORKERS} workers...")
        tasks = [(f, self.asset_extractor) for f in files]
        with Pool(MAX_WORKERS) as pool:
            async_results = []
            for task in tasks:
                result = pool.apply_async(process_file_task, (task,))
                async_results.append(result)
            for i, async_result in enumerate(async_results, 1):
                try:
                    result = async_result.get(timeout=60)
                    self.results.append(result)
                    if i % 10 == 0 or i == len(async_results):
                        print(f"Progress: {i}/{len(async_results)} files")
                except Exception as e:
                    logger.error(f"Error retrieving result: {e}")
        self._print_summary()

    def _print_summary(self) -> None:
        print("=" * 70)
        print("SUMMARY")
        print("=" * 70)
        successful = sum(1 for r in self.results if r.success)
        failed = len(self.results) - successful
        total_extracted = sum(r.extracted_count for r in self.results)
        total_replaced = sum(r.replaced_count for r in self.results)
        total_duration = sum(r.duration for r in self.results)
        print(f"Total files processed: {len(self.results)}")
        print(f"  ✓ Successful: {successful}")
        print(f"  ✗ Failed: {failed}")
        print(f"Total base64 assets extracted: {total_extracted:,}")
        print(f"Total replacements made: {total_replaced:,}")
        print(f"Total processing time: {total_duration:.2f}s")
        if failed > 0:
            print("\nFailed files:")
            for result in self.results:
                if not result.success:
                    print(f"  - {result.path}: {result.error}")
        if self.results:
            print("\nDetailed results:")
            for result in sorted(self.results, key=lambda r: r.extracted_count, reverse=True):
                if result.extracted_count > 0 or result.replaced_count > 0:
                    print(
                        f"  {result.path.name:40} "
                        f"extracted={result.extracted_count:3} "
                        f"replaced={result.replaced_count:3} "
                        f"time={result.duration:.3f}s"
                    )
        print(f"\nAssets saved to: {ASSETS_DIR.resolve()}")
        if ASSETS_DIR.exists():
            asset_count = sum(1 for _ in rglob(ASSETS_DIR, "*") if _.is_file())
            if asset_count > 0:
                print(f"Total asset files: {asset_count}")
                for category in ["images", "fonts", "videos", "data"]:
                    cat_dir = ASSETS_DIR / category
                    if cat_dir.exists():
                        count = sum(1 for _ in cat_dir.iterdir() if _.is_file())
                        if count > 0:
                            size = sum(_.stat().st_size for _ in cat_dir.iterdir() if _.is_file())
                            print(f"  {category:8}: {count:4} files ({size / 1024:.1f} KB)")


def main() -> None:

    from loguru import logger

    logger.remove()
    logger.add(
        sys.stdout,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
        "<level>{level: <8}</level> | "
        "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
        "<level>{message}</level>",
        level="INFO",
    )
    logger.add(
        "extract_base64_assets.log",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
        level="DEBUG",
        rotation="10 MB",
        retention="1 week",
    )
    if len(sys.argv) > 1:
        paths = sys.argv[1:]
    else:
        paths = ["."]
    extractor = Base64AssetExtractor(paths)
    extractor.run()


if __name__ == "__main__":
    raise SystemExit(main())
