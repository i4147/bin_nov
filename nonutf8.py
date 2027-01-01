#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement an encoding auditor that recursively reports every file under the current directory whose encoding is not UTF-8, optionally converting those files to UTF-8 in place.

## Goal

Scan the current directory tree, guess each file's text encoding from its BOM or by decoding attempts, list the non-UTF-8 files with their detected encodings, and with the write flag rewrite them as UTF-8 (atomic write) while leaving binary and already-UTF-8 files untouched. Termux/Android CLI; importable.

## Interface

- _RGLIB_SKIP_DIRS: set of heavy directory names (VCS dirs, caches, venvs, node_modules, site-packages, build/dist/target, editor dirs) skipped while scanning.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive fnmatch matcher; skips symlinks and skip_dirs; silently tolerates unreadable directories; patterns containing a slash delegate to pathlib rglob; the root itself is never returned.
- BOMS: ordered tuple mapping byte-order marks to codec names: UTF-8 BOM to "utf-8", UTF-32 LE and BE BOMs to "utf-32", UTF-16 LE and BE BOMs to "utf-16" (checked in that order).
- detect_encoding(data: bytes) -> Optional[str]: a leading BOM decides immediately; a NUL byte within the first 8192 bytes marks the data as binary and returns None; otherwise try decoding the whole buffer as "utf-8", then "cp1252", then "latin-1", returning the first that succeeds; None when all fail.
- iter_files(root: Path) -> Iterator[Path]: yields every regular file below root from rglob("*"), skipping symlinks and anything whose path contains a ".git" component.
- main() -> int: argparse with prog "encoding-report" and description "Report files whose encoding is not UTF-8, recursively."; single flag -w/--write, action store_true, help "convert detected non-UTF-8 files to UTF-8 in place". The scan root is always the current working directory. Walk iter_files in sorted order; per file read the bytes (an OSError prints "error {relative path}: {exception}" and continues). Skip files whose detected encoding is None or "utf-8". For each remaining file count it as found; in write mode decode the bytes with the detected encoding, re-encode as UTF-8, atomically replace the file via dh.atomic_write(path, data) (bytes mode), and print "converted {rel} ({enc} -> utf-8)"; in report mode print "non-utf8 {rel} ({enc})". Finish with a summary on stdout: "scanned {root}, non-utf8 found: {found}" plus ", converted: {converted}" in write mode. Always returns 0. Entry point: raise SystemExit(main()) under the main guard.

## Behavior & Invariants

- Detection never mutates a file; only the write flag does, and conversion always re-encodes from the detected codec rather than assuming any fallback.
- Binary files (NUL bytes near the start) are silently excluded from both report and conversion.
- Relative paths in all output are relative to the scan root; the summary names the absolute root.
- Unreadable files produce an error line but never abort the scan.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: argparse, codecs, fnmatch, os, pathlib, typing. Third-party: dh (atomic_write(path, content) supporting both str and bytes content, replacing files atomically).
- cp1252 is required in the decode-attempt chain before latin-1 so common Windows-1252 text is detected as such rather than the lossless latin-1 catch-all.

## Known Issues

- The module docstring advertises "-a/--apply" and positional path arguments with usage "nonutf8 [-a] [paths ...]", but the implemented flag is -w/--write and the scan root is fixed to the current directory. The implemented interface above is the contract; the docstring must be corrected, not the flag set expanded.
"""

from __future__ import annotations
import argparse
import codecs
from fnmatch import fnmatchcase
import os
from pathlib import Path
from typing import TYPE_CHECKING, Iterator, Optional

from dh import atomic_write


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


BOMS: tuple[tuple[bytes, str], ...] = (
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF32_LE, "utf-32"),
    (codecs.BOM_UTF32_BE, "utf-32"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)


def detect_encoding(data: bytes) -> Optional[str]:
    for bom, enc in BOMS:
        if data.startswith(bom):
            return enc
    if b"\x00" in data[:8192]:
        return None
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            data.decode(enc)
        except UnicodeDecodeError:
            continue
        return enc
    return None


def iter_files(root: Path) -> Iterator[Path]:
    for p in rglob(root, "*"):
        if p.is_symlink() or ".git" in p.parts:
            continue
        if p.is_file() and not p.is_symlink():
            yield p


def main() -> int:

    parser = argparse.ArgumentParser(
        prog="encoding-report", description="Report files whose encoding is not UTF-8, recursively."
    )
    parser.add_argument("-w", "--write", action="store_true", help="convert detected non-UTF-8 files to UTF-8 in place")
    args = parser.parse_args()
    root: Path = Path.cwd()
    found: int = 0
    converted: int = 0
    for path in sorted(iter_files(root)):
        try:
            data: bytes = path.read_bytes()
        except OSError as exc:
            print(f"error {path.relative_to(root)}: {exc}")
            continue
        enc: Optional[str] = detect_encoding(data)
        if enc is None or enc == "utf-8":
            continue
        rel: Path = path.relative_to(root)
        found += 1
        if args.write:
            text: str = data.decode(enc)
            atomic_write(path, text.encode("utf-8"))
            converted += 1
            print(f"converted {rel} ({enc} -> utf-8)")
        else:
            print(f"non-utf8 {rel} ({enc})")
    if args.write:
        print(f"scanned {root}, non-utf8 found: {found}, converted: {converted}")
    else:
        print(f"scanned {root}, non-utf8 found: {found}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
