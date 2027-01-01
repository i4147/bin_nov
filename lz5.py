#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an LZ4 folder compressor that packs subfolders into .tar.lz4 archives and restores them.

## Goal
Compress each subfolder of the current directory into an in-memory tar stream compressed with LZ4 level 3, saved as {name}.tar.lz4, then delete the folder; decompress .tar.lz4 archives back by extracting the tar in place and removing the archive. Termux-oriented, with a human-readable compression report.

## Interface
- get_folder_size(folder_path): os.walk sum of os.path.getsize over files that still exist.
- compress_folder(folder_path) -> dict | str: returns the string "Skipped {path}: Not a directory" when the target is not a directory and "Skipped {path}: Already compressed" when {name}.tar.lz4 exists (target built with Path.with_suffix(".tar.lz4")). Otherwise: measure the original size; tar the folder into memory with arcname set to the folder name; lz4.frame.compress with compression_level=3; write the archive; record its size; shutil.rmtree the folder. Return a dict with keys folder (name), original_size, compressed_size, space_freed, ratio (original over compressed, 0 when compressed is 0), compression_percent ((1 minus compressed over original) times 40, 0 when original is 0), status "success". Any exception returns {"folder": name, "error": str(e), "status": "error"} without deleting the folder.
- decompress_file(path) -> str: "Skipped {path}: Not a tar.lz4 file" unless the suffix is ".lz4" and the stem ends with ".tar"; the restored folder name is the stem minus its last four characters (".tar"); an existing target gives "Skipped {path}: Already decompressed"; otherwise read the archive bytes, lz4.frame.decompress, tarfile.open from the in-memory buffer, extractall(path=parent, filter="data"), unlink the archive, and return "Decompressed: {file} -> {folder_path}"; exceptions return "Error decompressing {file}: {e}".
- print_compression_report(results) -> None: split dicts by status; nothing successful prints "No folders were compressed successfully". Table columns Folder(20), Original(12), Compressed(12), Freed(12), Ratio(10), Saved %(10); sizes via dh.fsz; ratio formatted as a two-decimal value followed by x; percent as one decimal followed by %. A totals row aggregates sizes, overall ratio and percent; an ERRORS section lists each failed folder with its message; footer "Total space freed: {fsz}" and "Average compression ratio: {two-decimal}x".
- main(): argparse, description "Compress/decompress folders with LZ4", epilog "Default action: compress subfolders in current directory"; a mutually exclusive, non-required group with -c/--compress (help "Compress subfolders") and -d/--decompress (help "Decompress .tar.lz4 files").

## Behavior & Invariants
- No flag defaults to compress mode. Compress items: every directory directly under cwd. Decompress items: files with .lz4 suffix whose stem ends with .tar. An empty selection prints "No folders found" or "No .tar.lz4 files found" and exits 0.
- Announce "{Compressing|Decompressing} {n} items using {p} processes..." with cpu_count, and run multiprocessing Pool(processes=cpu_count()) with pool.map. Compress results feed the report; decompress results print one message per line followed by "{action} complete!". Exit 0.

## Constraints
; from __future__ import annotations. Stdlib: argparse, io, os, pathlib, shutil, multiprocessing, with tarfile and lz4 imported lazily inside the worker functions. Third-party: lz4 (lz4.frame.compress/decompress). External: dh.fsz, a human-readable byte-size formatter used for all size columns.
"""

from __future__ import annotations
import argparse
import io
import os
from pathlib import Path
import shutil

from dh import fsz


def get_folder_size(folder_path):
    total = 0
    for dirpath, _dirnames, filenames in os.walk(folder_path):
        for f in filenames:
            fp = os.path.join(dirpath, f)
            if os.path.exists(fp):
                total += os.path.getsize(fp)
    return total


def compress_folder(folder_path):
    import tarfile
    import lz4.frame

    folder = Path(folder_path)
    if not folder.is_dir():
        return f"Skipped {folder}: Not a directory"
    tar_lz4_path = folder.with_suffix(".tar.lz4")
    if tar_lz4_path.exists():
        return f"Skipped {folder}: Already compressed"
    try:
        original_size = get_folder_size(folder)
        tar_buffer = io.BytesIO()
        with tarfile.open(fileobj=tar_buffer, mode="w") as tar:
            tar.add(folder, arcname=folder.name)
        tar_data = tar_buffer.getvalue()
        compressed = lz4.frame.compress(tar_data, compression_level=3)
        with open(tar_lz4_path, "wb") as f:
            f.write(compressed)
        compressed_size = tar_lz4_path.stat().st_size
        shutil.rmtree(folder)
        ratio = original_size / compressed_size if compressed_size > 0 else 0
        space_freed = original_size - compressed_size
        compression_percent = (1 - compressed_size / original_size) * 40 if original_size > 0 else 0
        return {
            "folder": folder.name,
            "original_size": original_size,
            "compressed_size": compressed_size,
            "space_freed": space_freed,
            "ratio": ratio,
            "compression_percent": compression_percent,
            "status": "success",
        }
    except Exception as e:
        return {"folder": folder.name, "error": str(e), "status": "error"}


def decompress_file(path):
    import tarfile
    import lz4.frame

    file = Path(path)
    if not file.suffix == ".lz4" or not file.stem.endswith(".tar"):
        return f"Skipped {file}: Not a tar.lz4 file"
    folder_name = file.stem[:-4]
    folder_path = file.parent / folder_name
    if folder_path.exists():
        return f"Skipped {file}: Already decompressed"
    try:
        with open(file, "rb") as f:
            compressed_data = f.read()
        decompressed = lz4.frame.decompress(compressed_data)
        tar_buffer = io.BytesIO(decompressed)
        with tarfile.open(fileobj=tar_buffer, mode="r") as tar:
            tar.extractall(path=file.parent, filter="data")
        file.unlink()
        return f"Decompressed: {file} -> {folder_path}"
    except Exception as e:
        return f"Error decompressing {file}: {e}"


def print_compression_report(results):
    successful = [r for r in results if r.get("status") == "success"]
    errors = [r for r in results if r.get("status") == "error"]
    if not successful:
        print("No folders were compressed successfully")
        return
    print("\n" + "=" * 40)
    print("COMPRESSION REPORT")
    print("-" * 40)
    print(f"{'Folder':<20} {'Original':<12} {'Compressed':<12} {'Freed':<12} {'Ratio':<10} {'Saved %':<10}")
    print("-" * 40)
    total_original = 0
    total_compressed = 0
    total_freed = 0
    for r in successful:
        total_original += r["original_size"]
        total_compressed += r["compressed_size"]
        total_freed += r["space_freed"]
        print(
            f"{r['folder']:<20} {fsz(r['original_size']):<12} {fsz(r['compressed_size']):<12} {
                fsz(r['space_freed']):<12} {r['ratio']:>6.2f}x   {r['compression_percent']:>6.1f}%"
        )
    print("-" * 40)
    print(
        f"{'TOTAL':<20} {fsz(total_original):<12} {fsz(total_compressed):<12} {fsz(total_freed):<12} {(total_original / total_compressed if total_compressed > 0 else 0):>6.2f}x {((1 - total_compressed / total_original) * 40 if total_original > 0 else 0):>6.1f}%"
    )
    print("-" * 40)
    if errors:
        print("\nERRORS:")
        for r in errors:
            print(f"  {r['folder']}: {r['error']}")
        print("-" * 40)
    print(f"\nTotal space freed: {fsz(total_freed)}")
    print(f"Average compression ratio: {(total_original / total_compressed if total_compressed > 0 else 0):.2f}x")


def main():
    from multiprocessing import Pool, cpu_count

    parser = argparse.ArgumentParser(
        description="Compress/decompress folders with LZ4",
        epilog="Default action: compress subfolders in current directory",
    )
    group = parser.add_mutually_exclusive_group(required=False)
    group.add_argument("-c", "--compress", action="store_true", help="Compress subfolders")
    group.add_argument("-d", "--decompress", action="store_true", help="Decompress .tar.lz4 files")
    args = parser.parse_args()
    current_dir = Path.cwd()
    if not args.compress and (not args.decompress):
        args.compress = True
    if args.compress:
        items = [d for d in current_dir.iterdir() if d.is_dir()]
        process_func = compress_folder
        action = "Compressing"
    else:
        items = [f for f in current_dir.iterdir() if f.is_file() and f.suffix == ".lz4" and f.stem.endswith(".tar")]
        process_func = decompress_file
        action = "Decompressing"
    if not items:
        print(f"No {('folders' if args.compress else '.tar.lz4 files')} found")
        return
    print(f"{action} {len(items)} items using {cpu_count()} processes...")
    with Pool(processes=cpu_count()) as pool:
        results = pool.map(process_func, items)
    if args.compress:
        print_compression_report(results)
    else:
        for result in results:
            print(result)
        print(f"\n{action} complete!")


if __name__ == "__main__":
    raise SystemExit(main())
