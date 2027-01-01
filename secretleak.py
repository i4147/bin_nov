#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a pre-push secret scanner that sweeps the current directory tree with ten case-insensitive regex secret patterns using an 8-worker pool and exits 1 when leaks are found, 0 when clean, 2 on error or interrupt.

## Goal
No CLI options: it always scans Path("."). Output: a banner "SECRET LEAK DETECTOR - Pre-GitHub Push Scanner" framed by 40-dash rules, per-file leak blocks, then "Scan Complete!" with "Files scanned:", "Leaks found:", "Files with leaks:" counts, and a final loguru verdict line.

## Interface
- SECRET_PATTERNS (ordered dict name -> regex, matched with re.IGNORECASE): AWS Key (AKIA plus 16 more alphanumerics), Private Key (PEM header for RSA, DSA, EC, or OPENSSH), GitHub Token (ghp_ plus 36 to 255 identifier characters), Generic API Key (api key assignment with a 20-plus character value), Database URL (mysql, postgresql, or mongodb scheme URLs), Slack Token (xox[baprs] followed by two numeric groups), Generic Password (password assignment with an 8-plus character value), AWS Secret (aws_secret_access_key with 40 base64-style characters), Google API Key (AIza plus 35 characters), JWT Token (three dot-separated segments beginning eyJ).
- SKIP_EXTENSIONS: .pyc .so .o .a .exe .dll .dylib .jpg .png .gif .pdf .zip .tar .gz .git .svg .lock .bin .class. SKIP_PATTERNS: path-part names .git, .venv, venv, __pycache__, node_modules, .env.example. SKIP_CONTENT_SIGNATURES: nine text markers of zip brute-forcers and pdfminer-based extractors (for example "Optimized Zip Brute-Forcer for Python 3.12", "def brute_force_zip(", "CrackResult", "pdfminer.high_level"). SCRIPT_PATH is the resolved module file; POOL_SIZE = 8.
- _read_file_text(path) -> str | None (UTF-8, errors ignored, None on OSError); _contains_skip_signature(content) -> bool.
- should_skip_file(path: Path) -> bool: skip when it is the script itself, its lowercased suffix is in SKIP_EXTENSIONS, any SKIP_PATTERNS entry equals a path part, it is a symlink, or its content contains a skip signature.
- scan_file(path: Path) -> tuple[str, list[dict[str, Any]]]: leak dicts with keys secret_type, line_number (1-based), matched_text (capped at 50 chars with an ellipsis), line_content (capped at 80 chars with an ellipsis).
- get_all_files(root_dir: Path = Path(".")) -> list[Path]; check_secrets(root_dir: Path = Path(".")) -> tuple[int, int, int] returning files scanned, total leaks, files with leaks; main() -> int.

## Behavior & Invariants
- Discovery uses the rglob helper over "*"; PermissionError during discovery is swallowed.
- Empty file set -> print "No files found to scan." and return (0, 0, 0); otherwise print "Scanning {n} files for secrets..." then run a Pool of POOL_SIZE processes with apply_async per file, collecting results in submission order.
- Leak reporting via loguru warnings: "Found {n} secret(s) in: {path}" then one block per leak with the type and line, the matched text, and the line content.
- Exits: leaks -> loguru error lines stating secrets were detected and must not be pushed, exit 1; clean -> loguru success "No secrets detected. Safe to push!", exit 0; KeyboardInterrupt -> loguru warning "Scan interrupted by user." exit 2; any other exception -> loguru error "Error during scan: {e}" exit 2.

## Constraints
Stdlib fnmatch, os, pathlib, re, sys, typing, multiprocessing. Third-party loguru imported lazily inside check_secrets and main. rglob helper with the standard skip-dir set. ; no from __future__ import.
"""

from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys
from typing import Any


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


SECRET_PATTERNS: dict[str, str] = {
    "AWS Key": "AKIA[0-9A-Z]{16}",
    "Private Key": "-----BEGIN (?:RSA|DSA|EC|OPENSSH) PRIVATE KEY-----",
    "GitHub Token": "ghp_[A-Za-z0-9_]{36,255}",
    "Generic API Key": "api[_-]?key['\\\"]?\\s*[:=]\\s*['\\\"]?[A-Za-z0-9\\-_]{20,}",
    "Database URL": "(?:mysql|postgresql|mongodb)://[^\\s]+",
    "Slack Token": "xox[baprs]-[0-9]{10,13}-[0-9]{10,13}[A-Za-z0-9-]*",
    "Generic Password": "password['\\\"]?\\s*[:=]\\s*['\\\"]?[A-Za-z0-9\\-_!@#$%]{8,}",
    "AWS Secret": "aws_secret_access_key['\\\"]?\\s*[:=]\\s*['\\\"]?[A-Za-z0-9/+=]{40}",
    "Google API Key": "AIza[0-9A-Za-z\\-_]{35}",
    "JWT Token": "eyJ[A-Za-z0-9_-]+\\.eyJ[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+",
}

SKIP_EXTENSIONS: set[str] = {
    ".pyc",
    ".so",
    ".o",
    ".a",
    ".exe",
    ".dll",
    ".dylib",
    ".jpg",
    ".png",
    ".gif",
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".git",
    ".svg",
    ".lock",
    ".bin",
    ".class",
}

SKIP_PATTERNS: set[str] = {".git", ".venv", "venv", "__pycache__", "node_modules", ".env.example"}

SKIP_CONTENT_SIGNATURES: tuple[str, ...] = (
    "Optimized Zip Brute-Forcer for Python 3.12",
    "def brute_force_zip(",
    "def check_password_batch(",
    "CrackResult",
    "extract_text_from_page",
    "extract_pages",
    "no-laparams",
    "float_or_disabled",
    "pdfminer.high_level",
)

SCRIPT_PATH: Path = Path(__file__).resolve()

POOL_SIZE: int = 8


def _read_file_text(path: Path) -> str | None:
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            return f.read()
    except OSError:
        return None


def _contains_skip_signature(content: str) -> bool:
    return any(sig in content for sig in SKIP_CONTENT_SIGNATURES)


def should_skip_file(path: Path) -> bool:
    if path.resolve() == SCRIPT_PATH:
        return True
    if path.suffix.lower() in SKIP_EXTENSIONS:
        return True
    for pattern in SKIP_PATTERNS:
        if pattern in path.parts:
            return True
    if path.is_symlink():
        return True
    content = _read_file_text(path)
    return bool(content is not None and _contains_skip_signature(content))


def scan_file(path: Path) -> tuple[str, list[dict[str, Any]]]:
    leaks: list[dict[str, Any]] = []
    content: str | None = _read_file_text(path)
    if content is None:
        return str(path), leaks

    for secret_name, pattern in SECRET_PATTERNS.items():
        matches = re.finditer(pattern, content, re.IGNORECASE)
        for match in matches:
            line_num: int = content[: match.start()].count("\n") + 1
            lines: list[str] = content.split("\n")
            line_content: str = lines[line_num - 1] if line_num <= len(lines) else ""
            matched_text: str = match.group(0)
            leaks.append({
                "secret_type": secret_name,
                "line_number": line_num,
                "matched_text": matched_text[:50] + "..." if len(matched_text) > 50 else matched_text,
                "line_content": line_content[:80] + "..." if len(line_content) > 80 else line_content,
            })
    return str(path), leaks


def get_all_files(root_dir: Path = Path(".")) -> list[Path]:
    files: list[Path] = []
    try:
        for path in rglob(root_dir, "*"):
            if path.is_file() and not should_skip_file(path):
                files.append(path)
    except PermissionError:
        pass
    return files


def check_secrets(root_dir: Path = Path(".")) -> tuple[int, int, int]:
    from multiprocessing import Pool
    from loguru import logger

    files: list[Path] = get_all_files(root_dir)
    if not files:
        print("No files found to scan.")
        return 0, 0, 0

    print(f"Scanning {len(files)} files for secrets...\n")

    total_leaks: int = 0
    files_with_leaks: int = 0

    with Pool(processes=POOL_SIZE) as pool:
        async_results = [pool.apply_async(scan_file, (file,)) for file in files]

        for async_result in async_results:
            path, leaks = async_result.get()
            if leaks:
                files_with_leaks += 1
                logger.warning(f"⚠️  Found {len(leaks)} secret(s) in: {path}")
                for leak in leaks:
                    logger.warning(f"   - {leak['secret_type']} at line {leak['line_number']}")
                    logger.warning(f"     Matched: {leak['matched_text']}")
                    logger.warning(f"     Content: {leak['line_content']}\n")
                total_leaks += len(leaks)

    return len(files), total_leaks, files_with_leaks


def main() -> int:
    from loguru import logger

    print("-" * 40)
    print("SECRET LEAK DETECTOR - Pre-GitHub Push Scanner")
    print("-" * 40)
    print()
    try:
        total_files, total_leaks, files_affected = check_secrets()
        print("-" * 40)
        print("Scan Complete!")
        print(f"Files scanned: {total_files}")
        print(f"Leaks found: {total_leaks}")
        print(f"Files with leaks: {files_affected}")
        print("-" * 40)
        if total_leaks > 0:
            logger.error("\n❌ SECRETS DETECTED! DO NOT PUSH TO GITHUB!")
            logger.error("Please review and remove the secrets before committing.\n")
            return 1
        else:
            logger.success("\n✅ No secrets detected. Safe to push!\n")
            return 0
    except KeyboardInterrupt:
        logger.warning("\n\nScan interrupted by user.")
        return 2
    except Exception as e:
        logger.error(f"\n❌ Error during scan: {e}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
