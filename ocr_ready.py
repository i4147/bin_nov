#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an in-place image preprocessor that enhances every supported image under the current directory with OpenCV (or a Pillow fallback), OCRs each with tesseract into a .txt sidecar, and runs the work across a pool of 8 processes with loguru progress logging.

## Goal

Starting from the current working directory (captured at import time), find every image with a supported extension, preprocess it for OCR (grayscale, upscale, denoise, contrast, threshold, deskew), overwrite the original image file with the processed version, and write the OCR text next to it as a .txt sidecar. Destructive by design: main warns loudly, requires ENTER to proceed, and creates no backups.

## Interface

Constants: SUPPORTED_EXT = {".jpg", ".jpeg", ".png", ".tiff", ".bmp", ".webp"}; BASE_DIR = Path.cwd() at import time; POOL_SIZE = 8; HAS_CV2, True when cv2 imports successfully, otherwise False with PIL's Image, ImageEnhance and ImageFilter imported as the fallback stack (PIL is never loaded when cv2 is available); ImageType = Union[np.ndarray, PIL image].

Functions:
- rglob(root, pattern="*", skip_dirs=None): the standard scandir walk (fnmatchcase on names, never follows symlinks, prunes the standard VCS, cache, venv and IDE skip set).
- deskew(image: np.ndarray) -> np.ndarray: the cv2 path; coordinates of pixels above 0; return unchanged when empty; angle from cv2.minAreaRect normalized (below -45 becomes -(90 + angle), otherwise negated); rotate about the image center with warpAffine, INTER_CUBIC, BORDER_REPLICATE. Without cv2 the image is returned as-is.
- preprocess_image_cv2(img_path: Path) -> np.ndarray | None: imread (None on failure), grayscale, 2x cubic upscale, fastNlMeansDenoising with strength 30, template 7, search 21, CLAHE clip 2.5 on an 8x8 grid, adaptive gaussian binary threshold block 31 offset 2, morphological open with a 1x1 kernel, then deskew.
- preprocess_image_pillow(img_path: Path) -> PIL image | None: open, convert to L, 2x bicubic resize, median filter size 3, contrast enhancement 2.0, point threshold (above 128 becomes 255, else 0), sharpen; any exception returns None.
- preprocess_image(img_path: Path) -> ImageType | None: dispatch on HAS_CV2.
- should_skip(path: Path) -> bool: True when the lowercased suffix is not in SUPPORTED_EXT.
- save_processed_image(img: ImageType, img_path: Path) -> None: an ndarray with cv2 goes to cv2.imwrite; a PIL image without cv2 goes to its save method; anything else raises ValueError "Unsupported image format".
- process_single_image(image_path: Path) -> dict[str, Any]: keys path (string), success (initially False), error (None), size_before, size_after. Stat the file, preprocess; on None record error "Failed to process image"; otherwise save over the original path, OCR via pytesseract.image_to_string(processed, config="--oem 1 --psm 6"), write the text to a .txt sidecar with the same stem in utf-8, record the post-write size and success True. All exceptions land in error and never propagate.
- get_image_files() -> list[Path]: rglob(BASE_DIR, "*") keeping regular files whose suffix is supported.
- process() -> None; main() -> None.

## Behavior and Invariants

- process: when cv2 is missing, loguru warns that the Pillow fallback is limited. No images prints "No images found to process." and returns. Otherwise print the image count, the worker count and a processing banner. A multiprocessing.Pool of POOL_SIZE workers receives apply_async per path; results are fetched in submission order; each file prints a success or failure glyph, a [done/total] counter and the path relative to BASE_DIR; result errors are logged through loguru warning, while get() exceptions count as errors and log through loguru error. The pool is closed and joined in a finally block. The summary prints totals for processed, errors and total images, and when anything succeeded the size totals in MB with two decimals and the size reduction percentage with one decimal.
- main: three loguru warnings (in-place modification, no backups, ENTER to continue), then input(); on KeyboardInterrupt print "Cancelled by user." and exit 0; otherwise run process().
- Entry: raise SystemExit(main()) under the main guard.

## Constraints


- Stdlib: fnmatch, os, pathlib, sys, typing; multiprocessing and loguru imported inside the functions that use them.
- Third-party as used: cv2 (optional, import guarded; imread, imwrite, cvtColor, resize, fastNlMeansDenoising, createCLAHE, adaptiveThreshold, morphologyEx, minAreaRect, getRotationMatrix2D, warpAffine), numpy, pytesseract.image_to_string, loguru (logger.warning, logger.error), and PIL Image, ImageEnhance, ImageFilter for the fallback path only.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
from typing import Any, Union

import numpy as np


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


try:
    import cv2

    HAS_CV2: bool = True
except ImportError:
    HAS_CV2 = False
    from PIL import Image, ImageEnhance, ImageFilter

SUPPORTED_EXT: set[str] = {".jpg", ".jpeg", ".png", ".tiff", ".bmp", ".webp"}
BASE_DIR: Path = Path.cwd()
POOL_SIZE: int = 8

ImageType = Union[np.ndarray, "Image.Image"]


def deskew(image: np.ndarray) -> np.ndarray:
    if HAS_CV2:
        coords = np.column_stack(np.where(image > 0))
        if coords.size == 0:
            return image
        angle = cv2.minAreaRect(coords)[-1]
        angle = -(90 + angle) if angle < -45 else -angle
        h, w = image.shape[:2]
        center = (w // 2, h // 2)
        M = cv2.getRotationMatrix2D(center, angle, 1.0)
        return cv2.warpAffine(image, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return image


def preprocess_image_cv2(img_path: Path) -> np.ndarray | None:
    img = cv2.imread(str(img_path))
    if img is None:
        return None
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    gray = cv2.fastNlMeansDenoising(gray, None, 30, 7, 21)
    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
    gray = clahe.apply(gray)
    thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 2)
    kernel = np.ones((1, 1), np.uint8)
    cleaned = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, kernel)
    return deskew(cleaned)


def preprocess_image_pillow(img_path: Path) -> Image.Image | None:
    try:
        img = Image.open(str(img_path))
        if img.mode != "L":
            img = img.convert("L")
        w, h = img.size
        img = img.resize((w * 2, h * 2), Image.Resampling.BICUBIC)
        img = img.filter(ImageFilter.MedianFilter(size=3))
        enhancer = ImageEnhance.Contrast(img)
        img = enhancer.enhance(2.0)
        img = img.point(lambda p: 255 if p > 128 else 0)
        img = img.filter(ImageFilter.SHARPEN)
        return img
    except Exception:
        return None


def preprocess_image(img_path: Path) -> ImageType | None:
    if HAS_CV2:
        return preprocess_image_cv2(img_path)
    return preprocess_image_pillow(img_path)


def should_skip(path: Path) -> bool:
    return path.suffix.lower() not in SUPPORTED_EXT


def save_processed_image(img: ImageType, img_path: Path) -> None:
    if HAS_CV2 and isinstance(img, np.ndarray):
        cv2.imwrite(str(img_path), img)
    elif not HAS_CV2 and not isinstance(img, np.ndarray):
        img.save(str(img_path))
    else:
        raise ValueError("Unsupported image format")


def process_single_image(image_path: Path) -> dict[str, Any]:
    import pytesseract

    result: dict[str, Any] = {
        "path": str(image_path),
        "success": False,
        "error": None,
        "size_before": 0,
        "size_after": 0,
    }
    try:
        result["size_before"] = image_path.stat().st_size
        processed = preprocess_image(image_path)
        if processed is None:
            result["error"] = "Failed to process image"
            return result
        save_processed_image(processed, image_path)
        txt_path = image_path.with_suffix(".txt")
        text = pytesseract.image_to_string(processed, config="--oem 1 --psm 6")
        txt_path.write_text(text, encoding="utf-8")
        result["size_after"] = image_path.stat().st_size
        result["success"] = True
    except Exception as e:
        result["error"] = str(e)
    return result


def get_image_files() -> list[Path]:
    image_files: list[Path] = []
    for path in rglob(BASE_DIR, "*"):
        if path.is_file() and not should_skip(path):
            image_files.append(path)
    return image_files


def process() -> None:
    import multiprocessing
    from loguru import logger

    if not HAS_CV2:
        logger.warning("OpenCV not found, using Pillow as fallback (limited functionality)")

    image_files = get_image_files()
    total_images = len(image_files)
    if total_images == 0:
        print("No images found to process.")
        return

    print(f"📊 Found {total_images} images to process")
    print(f"⚡ Using {POOL_SIZE} workers for parallel processing")
    print("🔄 Processing images in-place...\n")

    processed_count = 0
    error_count = 0
    total_before = 0
    total_after = 0

    pool = multiprocessing.Pool(processes=POOL_SIZE)
    try:
        async_results = [(path, pool.apply_async(process_single_image, (path,))) for path in image_files]
        for path, async_result in async_results:
            try:
                result = async_result.get()
                if result["success"]:
                    processed_count += 1
                    total_before += result["size_before"]
                    total_after += result["size_after"]
                    status = "✅"
                else:
                    error_count += 1
                    status = "❌"
                relative = path.relative_to(BASE_DIR)
                print(f"{status} [{processed_count + error_count}/{total_images}] {relative}")
                if result.get("error"):
                    logger.warning(f"   ⚠️ Error: {result['error']}")
            except Exception as e:
                error_count += 1
                logger.error(f"❌ [{processed_count + error_count}/{total_images}] {path.name}: {e}")
    finally:
        pool.close()
        pool.join()

    print("=" * 40)
    print("📊 Processing Summary:")
    print(f"   ✅ Successfully processed: {processed_count} images")
    print(f"   ❌ Errors: {error_count} images")
    print(f"   📁 Total images: {total_images}")
    if processed_count > 0:
        size_reduction = (total_before - total_after) / total_before * 100 if total_before > 0 else 0
        print(f"   📦 Total size before: {total_before / (1024 * 1024):.2f} MB")
        print(f"   📦 Total size after: {total_after / (1024 * 1024):.2f} MB")
        print(f"   📉 Size reduction: {size_reduction:.1f}%")
    print("-" * 40)


def main() -> None:
    from loguru import logger

    logger.warning("⚠️  WARNING: This script will MODIFY original image files in-place!")
    logger.warning("⚠️  NO BACKUPS will be created.")
    logger.warning("⚠️  CTRL+C to cancel, ENTER to continue...")
    try:
        input()
    except KeyboardInterrupt:
        print("\n❌ Cancelled by user.")
        sys.exit(0)
    process()


if __name__ == "__main__":
    raise SystemExit(main())
