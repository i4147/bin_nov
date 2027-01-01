#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Re-encode every text file below the current directory as UTF-8 with LF line endings, including inside archives.

## Goal
Normalize encodings across a tree: plain files plus archive members reached through archive_walker (max_archive_depth 3). Binary data is skipped, CRLF and lone CR become LF, non-UTF-8 bytes are decoded with a Latin-1 fallback, and files are rewritten only when the bytes actually change.

## Interface
- process_entry(entry: VirtualFile) -> None: entry.read_bytes(); if a NUL byte appears in the first 8192 bytes, return (binary skip). Decode as utf-8, falling back to latin-1 on UnicodeDecodeError. Replace CRLF then lone CR with LF, re-encode utf-8. When bytes differ, write through dh.atomic_write(entry, new_data) and log info "Converted → UTF-8 + LF: {path}"; write failures log error "Cannot write {path}: {exc}". Unreadable entries log error "Cannot read {path}: {exc}" and are skipped. Never raises.
- main() -> None: iterate AdvancedWalker(".", max_archive_depth=3) as a context manager, process every entry, then log info "Done (archives rewritten if any changes were made)." Entry: raise SystemExit(main()).

## Behavior & Invariants
- Logging is loguru to stderr, level INFO, format "time | level (8 wide) | message", after removing default handlers.
- Only changed files are written; untouched files keep their bytes exactly.

## Constraints
Third-party: archive_walker (AdvancedWalker(root, max_archive_depth=N) yielding VirtualFile entries with .path and .read_bytes(); VirtualFile objects also usable by atomic_write), dh.atomic_write(entry, bytes) for safe in-place writes, loguru. Stdlib: __future__ annotations, sys, typing.TYPE_CHECKING. Termux shebang.

## Known Issues
Entry line double-wrapped main in SystemExit so exit code was always 1; fixed entry exits 0.
"""

from __future__ import annotations
import sys
from typing import TYPE_CHECKING

from archive_walker import AdvancedWalker, VirtualFile
from dh import atomic_write
from loguru import logger


logger.remove()
logger.add(sys.stderr, level="INFO", format="{time:YYYY-MM-DD HH:mm:ss} | {level:<8} | {message}")


def process_entry(entry: VirtualFile) -> None:

    try:
        data = entry.read_bytes()
        if b"\0" in data[:8192]:
            return
    except Exception as exc:
        logger.error(f"Cannot read {entry.path}: {exc}")
        return
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    new_data = normalized.encode("utf-8")
    if new_data != data:
        try:
            atomic_write(entry, new_data)
            logger.info(f"Converted → UTF-8 + LF: {entry.path}")
        except Exception as exc:
            logger.error(f"Cannot write {entry.path}: {exc}")


def main() -> None:

    with AdvancedWalker(".", max_archive_depth=3) as walker:
        entries = list(walker)
        for entry in entries:
            process_entry(entry)
    logger.info("Done (archives rewritten if any changes were made).")


if __name__ == "__main__":
    raise SystemExit(main())
