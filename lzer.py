#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Recursively lz4-compress files in a directory tree, deleting the originals after a successful compression.

## Interface
Constants: CHUNK_SIZE = 1048576 (1 MiB); CHUNK_THRESHOLD = 5242880 (5 MiB); COMPRESSED_EXT = ".lz4"; EXT = {".gz", ".br", ".xz", ".zst", ".bz2", ".zip", ".whl", ".lz4"} (extensions never compressed).
- compress_file(src_path: Path, compression_level=lz4.frame.COMPRESSIONLEVEL_MAX) -> None: directories and already-.lz4 files return immediately. Destination is the source name plus .lz4. Files over CHUNK_THRESHOLD are compressed by streaming 1 MiB chunks through compress_chunk; smaller files are compressed whole with compress(data); in both cases the frame header (begin) is written first and flush() closes the frame, so the output is always a valid lz4 frame. On success the source file is removed. On any exception print "Failed to compress {src}: {e}" and best-effort unlink a partial destination (swallowing cleanup errors).
- compress_files_recursive(directory: str = ".") -> None: os.walk of directory; skips files whose suffix is in EXT or whose name contains ".tar."; everything else goes to compress_file.
- Entry: if __name__ == "__main__": compress_files_recursive(".") — no SystemExit wrapper.

## Behavior & Invariants
- Compression is destructive: the original is deleted only after the destination is fully written.
- Already-compressed, archived, and skipped extension files are never touched; the walk never follows into compression of directories themselves.
- Failures leave the tree in a consistent state: either the original alone or the .lz4 alone, never both partials.

## Constraints
Stdlib: __future__ annotations, os, pathlib. Third-party: lz4 (lz4.frame: LZ4FrameCompressor, COMPRESSIONLEVEL_MAX, compress_chunk, begin, compress, flush). Termux shebang.
"""

from __future__ import annotations
import os
from pathlib import Path

import lz4.frame


CHUNK_SIZE = 1024 * 1024
CHUNK_THRESHOLD = 5 * 1024 * 1024
COMPRESSED_EXT = ".lz4"
EXT = {".gz", ".br", ".xz", ".zst", ".bz2", ".zip", ".whl", ".lz4"}


def compress_file(src_path: Path, compression_level=lz4.frame.COMPRESSIONLEVEL_MAX) -> None:
    if src_path.is_dir():
        return
    if src_path.suffix == COMPRESSED_EXT:
        return
    dst_path = src_path.with_name(src_path.name + COMPRESSED_EXT)
    try:
        file_size = src_path.stat().st_size
        with open(src_path, "rb") as f_in, open(dst_path, "wb") as f_out:
            compressor = lz4.frame.LZ4FrameCompressor(compression_level=compression_level)
            if file_size > CHUNK_THRESHOLD:
                while True:
                    chunk = f_in.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    f_out.write(compressor.compress_chunk(chunk))
            else:
                data = f_in.read()
                f_out.write(compressor.begin())
                f_out.write(compressor.compress(data))
            f_out.write(compressor.flush())
        os.remove(src_path)
    except Exception as e:
        print(f"Failed to compress {src_path}: {e}")
        try:
            if dst_path.exists():
                dst_path.unlink()
        except Exception:
            pass


def compress_files_recursive(directory: str = ".") -> None:
    for root, _, files in os.walk(directory):
        for filename in files:
            path = Path(root) / filename
            if path.suffix in EXT or ".tar." in path.name:
                continue
            compress_file(path)


if __name__ == "__main__":
    compress_files_recursive(".")
