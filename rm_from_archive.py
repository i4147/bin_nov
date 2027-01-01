#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement rm_from_archive.py, a Termux CLI tool that deletes one member from a zstd-compressed tar archive by building a new archive rather than modifying the original.

## Goal
Given an archive path and a member name, decompress the archive, rebuild the tar without that member, recompress, and write the result next to the original as "{base}_modified.tar.zst" (for a .zst archive) or "{archive}_modified" otherwise. The original archive is never altered.

## Interface
- delete_from_tar_zst(archive_path, file_to_delete): performs the whole operation; missing archives and unmatched members are handled with stderr messages and sys.exit(1).
- main(): requires exactly two arguments, else prints two usage lines ("Usage: python script.py <archive.tar.zst> <file-to-delete>" and an example line using archive.tar.zst 0/document.pdf) and exits 1; otherwise calls delete_from_tar_zst(argv[1], argv[2]). Entry: raise SystemExit(main()) under the main guard.

## Behavior and Invariants
Missing archive: print "Error: Archive '{path}' not found" to stderr and exit 1. Announce "Reading archive: {path}" and "Deleting: {member}". Read the whole compressed file and decompress it in memory with zstandard's ZstdDecompressor; spill the tar bytes into a NamedTemporaryFile (delete False, .tar suffix). Open with tarfile in uncompressed read mode, get all members, and search for one whose name exactly equals the requested member. Not found: print "Warning: '{member}' not found in archive" to stderr, copy the original archive to the output path with copy2, print "Original archive copied to: {output}", and return. Found: build a fresh tar in a second temp file, copying every member except the deleted one in original order; regular members are written from their extracted file object, members without file content (directories, links) are added with metadata only. Then remove that temp file, recompress the new tar bytes with ZstdCompressor(level=3), and write the output file. Print a success line with the new archive path and a size line in bytes. The first temporary tar file is always removed in a finally block.

## Constraints
; from __future__ import annotations. Stdlib: os, shutil, sys, tempfile, tarfile (imported lazily inside the function). Third-party: zstandard imported as zstd inside the function - ZstdDecompressor().decompress(bytes) and ZstdCompressor(level=3).compress(bytes).
"""

from __future__ import annotations
import os
import shutil
import sys
import tempfile


def delete_from_tar_zst(archive_path, file_to_delete):
    import tarfile
    import zstandard as zstd

    if not os.path.exists(archive_path):
        print(f"Error: Archive '{archive_path}' not found", file=sys.stderr)
        sys.exit(1)
    base, ext = os.path.splitext(archive_path)
    if ext == ".zst":
        output_path = f"{base}_modified.tar.zst"
    else:
        output_path = f"{archive_path}_modified"
    print(f"Reading archive: {archive_path}")
    print(f"Deleting: {file_to_delete}")
    with open(archive_path, "rb") as f:
        compressed_data = f.read()
    decompressor = zstd.ZstdDecompressor()
    tar_data = decompressor.decompress(compressed_data)
    with tempfile.NamedTemporaryFile(delete=False, suffix=".tar") as tmp_tar:
        tmp_tar.write(tar_data)
        tmp_path = tmp_tar.name
    try:
        with tarfile.open(tmp_path, "r:") as tar:
            members = tar.getmembers()
            found = False
            for member in members:
                if member.name == file_to_delete:
                    found = True
                    break
            if not found:
                print(f"Warning: '{file_to_delete}' not found in archive", file=sys.stderr)
                shutil.copy2(archive_path, output_path)
                print(f"Original archive copied to: {output_path}")
                return
            with tempfile.NamedTemporaryFile(delete=False, suffix=".tar") as new_tar:
                with tarfile.open(new_tar.name, "w") as new_tarf:
                    for member in members:
                        if member.name != file_to_delete:
                            f = tar.extractfile(member)
                            if f is not None:
                                new_tarf.addfile(member, f)
                            else:
                                new_tarf.addfile(member)
                new_tar_path = new_tar.name
            with open(new_tar_path, "rb") as f:
                new_tar_data = f.read()
            os.unlink(new_tar_path)
        compressor = zstd.ZstdCompressor(level=3)
        compressed_output = compressor.compress(new_tar_data)
        with open(output_path, "wb") as f:
            f.write(compressed_output)
        print(f"✅ Success! New archive created: {output_path}")
        print(f"   Size: {os.path.getsize(output_path)} bytes")
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def main():
    if len(sys.argv) != 3:
        print("Usage: python script.py <archive.tar.zst> <file-to-delete>")
        print("Example: python script.py archive.tar.zst 0/document.pdf")
        sys.exit(1)
    archive_path = sys.argv[1]
    file_to_delete = sys.argv[2]
    delete_from_tar_zst(archive_path, file_to_delete)


if __name__ == "__main__":
    raise SystemExit(main())
