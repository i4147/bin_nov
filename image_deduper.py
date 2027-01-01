#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement image_deduper.py, a Termux CLI tool that finds visually duplicate images with perceptual hashing and keeps the largest copy.

## Goal
Compute the imagehash pHash of every JPEG, PNG, WebP, and TIFF image below the current directory, group images whose hashes are identical, and within each group keep the copy with the most pixels (ties broken by larger byte size) and delete the rest. DRY_RUN is True by default: only the report is printed; when set False the duplicates are actually removed.

## Interface
Constants: DRY_RUN: bool = True; IMAGE_EXT: tuple of suffixes (".webp", ".jpg", ".jpeg", ".png", ".tiff", ".tif"), matched case-insensitively. main() -> None is the only function; entry under the main guard: raise SystemExit(main()). imagehash and PIL.Image are imported inside main.

## Behavior and Invariants
Scan with os.walk(".") recursively. Every file whose lowercase name ends with IMAGE_EXT counts toward a processed-images counter, even if unreadable. For each readable image record its pHash, pixel count (width times height), and file size in bytes in a defaultdict keyed by hash. Unreadable images (any Exception while opening or hashing) print a warning line "Could not read image: {path}" and are skipped, still counted in the total. After scanning, print the total processed count and an analysis banner. For every hash group with more than one instance: sort by (pixels, size) descending, print a group header with the hash, print the keeper line marked KEEP with pixels and byte size, print each duplicate marked DUP the same way, and collect duplicates. Then print "Found {n} duplicate images". If DRY_RUN: print that no files were deleted and instruct the user to set DRY_RUN = False in the script to delete permanently. Otherwise print a deletion banner and os.remove each duplicate, printing "Deleted: {path}" or an error line with the exception message on failure. Report lines may use emoji prefixes (keep, duplicate, folder, warning).

## Constraints
; from __future__ import annotations. Stdlib: collections (defaultdict), os, pathlib. Third-party, imported lazily inside main: imagehash (phash(image) -> hash object usable as dict key and printable) and Pillow PIL.Image (Image.open context manager with .size).

## Spec Gaps
Exact emoji glyphs and banner wording beyond the strings quoted above were not fully pinned; reproduce the quoted strings exactly and keep similar short emoji-prefixed lines for the rest.
"""

from __future__ import annotations
from collections import defaultdict
import os
from pathlib import Path


DRY_RUN: bool = True
IMAGE_EXT: tuple[str, ...] = (".webp", ".jpg", ".jpeg", ".png", ".tiff", ".tif")


def main() -> None:

    import imagehash
    from PIL import Image

    hash_groups = defaultdict(list)
    print("Scanning directories recursively for images...")
    image_count = 0
    for root, dirs, files in os.walk("."):
        for file_name in files:
            if file_name.lower().endswith(IMAGE_EXT):
                image_count += 1
                file_path = Path(root).joinpath(file_name)
                try:
                    with Image.open(file_path) as img:
                        v_hash = imagehash.phash(img)
                        width, height = img.size
                        total_pixels = width * height
                        file_size = Path(file_path).stat().st_size
                        hash_groups[v_hash].append((file_path, total_pixels, file_size))
                except Exception:
                    print(f"⚠️ Could not read image: {file_path}")
                    continue
    print(f"\nScan complete. Processed {image_count} images.")
    print("Analyzing visual duplicates...\n")
    duplicates_to_remove = []
    for v_hash, instances in hash_groups.items():
        if len(instances) > 1:
            instances.sort(key=lambda x: (x[1], x[2]), reverse=True)
            keep_path, keep_pixels, keep_size = instances[0]
            print(f"🖼️  Visual Group [Hash: {v_hash}]")
            print(f"   ✅ KEEP: {keep_path} ({keep_pixels} px, {keep_size} bytes)")
            for dup_path, dup_pixels, dup_size in instances[1:]:
                duplicates_to_remove.append(dup_path)
                print(f"   ❌ DUP : {dup_path} ({dup_pixels} px, {dup_size} bytes)")
            print("-" * 50)
    print(f"\n--- Found {len(duplicates_to_remove)} duplicate images ---")
    if DRY_RUN:
        print("[DRY-RUN] No files were deleted.")
        print("👉 Set 'DRY_RUN = False' inside the script to permanently delete duplicate copies.")
    else:
        print("Deleting duplicate images, preserving highest resolutions...")
        for dup in duplicates_to_remove:
            try:
                os.remove(dup)
                print(f"Deleted: {dup}")
            except Exception as e:
                print(f"📁 Error deleting {dup}: {e}")


if __name__ == "__main__":
    raise SystemExit(main())
