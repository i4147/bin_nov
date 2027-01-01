#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement img2txt.py, a Termux CLI tool that OCRs images with pytesseract and saves the recognized text next to each image.

## Goal
Either OCR the image files passed as arguments or scan the current directory for common image extensions, then for each image write the recognized text to a sibling .txt file. Exit 0 in all normal cases; per-file failures print status lines instead of raising.

## Interface
- mpf(process_function: Callable, files: list[Path], **kwargs): lazily imports joblib Parallel and delayed, converts paths to strings, and runs the function over the file list with n_jobs=2, returning the collected results.
- get_files(path: str | Path, ext: list[str] | None = None) -> list[Path]: breadth-first walk using a deque; skips symlinks; queues subdirectories except the skip set (".git", "__pycache__", "node_modules"); unreadable or missing directories are silently skipped (PermissionError, OSError, FileNotFoundError); collects regular files, filtered by lowercase suffix membership in ext when ext is given.
- extract_text(image_path: Path) -> str: lazily imports PIL Image and pytesseract.image_to_string; opens the image, converting to RGB unless the mode is already L or RGB; OCR with lang "eng" and config "--oem 1 --psm 6"; prints a 40-dash rule and the stripped result (or "[No text detected]" when empty) and returns the stripped text; any exception prints "Error processing {name}: {error}" and returns the empty string.
- process_file(path: Path) -> None: target is path.with_suffix(".txt"); an existing target prints a check-mark "already processed" line; otherwise print an arrow "Processing {name}" line, extract, and when text is longer than 5 characters write it as utf-8 (print "Saved {txtfile.name}" on success, "Failed to write {txtfile.name}: {error}" on failure), else print a warning "No significant text in {name}".
- main() -> None. Entry: raise SystemExit(main()) under the main guard.

## Behavior and Invariants
With command-line arguments, files are the argument paths that exist as regular files (missing ones silently dropped); without arguments print "Scanning directory for images..." and scan with extensions .jpg, .jpeg, .png, .tiff, .bmp, .webp. No files prints "No image files found." Otherwise print "Found {n} image(s). Starting OCR..." and a blank line; a single file is processed directly, multiple files print "Using 2 worker(s) for memory safety..." and run through mpf.

## Constraints
; from __future__ import annotations. Stdlib: collections (deque), collections.abc (Callable), pathlib, sys. Third-party, lazily imported: joblib (Parallel, delayed), PIL (Image), pytesseract (image_to_string).
"""

from __future__ import annotations
from collections import deque
from collections.abc import Callable
from pathlib import Path
import sys


def mpf(process_function: Callable, files: list[Path], **kwargs):

    from joblib import Parallel, delayed

    file_strings = [str(f) for f in files]
    return Parallel(n_jobs=2)(delayed(process_function)(file_str, **kwargs) for file_str in file_strings)


def get_files(path: str | Path, ext: list[str] | None = None) -> list[Path]:
    path = Path(path)
    skip_dirs = {".git", "__pycache__", "node_modules"}
    queue = deque([path])
    files = []
    while queue:
        current = queue.popleft()
        try:
            for item in current.iterdir():
                if item.is_symlink():
                    continue
                if item.is_dir() and item.name not in skip_dirs:
                    queue.append(item)
                elif item.is_file() and (ext is None or item.suffix.lower() in ext):
                    files.append(item)
        except (PermissionError, OSError, FileNotFoundError):
            continue
    return files


def extract_text(image_path: Path) -> str:
    from PIL import Image
    from pytesseract import image_to_string

    try:
        with Image.open(image_path) as img:
            if img.mode not in ("L", "RGB"):
                img = img.convert("RGB")
            result = image_to_string(img, lang="eng", config="--oem 1 --psm 6")
        print("-" * 40)
        print(result.strip() or "[No text detected]")
        return result.strip()
    except Exception as e:
        print(f"Error processing {image_path.name}: {e}")
        return ""


def process_file(path: Path) -> None:
    path = Path(path)
    txtfile = path.with_suffix(".txt")
    if txtfile.exists():
        print(f"✓ {path.name} already processed")
        return
    print(f"→ Processing {path.name}")
    text = extract_text(path)
    if text and len(text) > 5:
        try:
            txtfile.write_text(text, encoding="utf-8")
            print(f"✓ Saved {txtfile.name}")
        except Exception as e:
            print(f"✗ Failed to write {txtfile.name}: {e}")
    else:
        print(f"⚠ No significant text in {path.name}")


def main() -> None:
    cwd = Path.cwd()
    args = sys.argv[1:]
    if args:
        files = [Path(p) for p in args if Path(p).is_file()]
    else:
        print("Scanning directory for images...")
        files = get_files(cwd, ext=[".jpg", ".jpeg", ".png", ".tiff", ".bmp", ".webp"])
    if not files:
        print("No image files found.")
        return
    print(f"Found {len(files)} image(s). Starting OCR...\n")
    max_workers = 2
    if len(files) == 1:
        process_file(files[0])
    else:
        print(f"Using {max_workers} worker(s) for memory safety...")
        mpf(process_file, files)


if __name__ == "__main__":
    raise SystemExit(main())
