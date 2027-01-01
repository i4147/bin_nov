#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux face-detection image organizer that scans the current directory for images, detects faces with OpenCV Haar cascades, and moves face-less images into a noface folder while preserving their relative paths.

## Goal

Running from any directory on Android/Termux, find all image files below the working directory (excluding the destination folder itself), run Haar-cascade face detection on each, keep images that contain a face where they are, and move images without faces to /sdcard/DCIM/noface under their relative subpath. Console shows progress (tqdm) and a summary block; a loguru log captures per-image warnings and errors to a home-directory log file and stderr. The process exits 0 only when a full scan completed.

## Interface

Constants (part of the contract):
- IMAGE_EXTENSIONS: {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".webp"}; matched against path.suffix.lower().
- MAX_DIMENSION: 640
- CASCADE_DIR: "/data/data/com.termux/files/home/.local/share/opencv4/haarcascades/"
- cascade_path: ordered list of Haar cascade filenames starting with "frontalface_default.xml" (then frontalface_alt.xml, frontalface_alt2.xml, frontalface_alt_tree.xml); the first entry is the one loaded.
- FACE_DETECTION_AVAILABLE: bool set at import time by a guarded cv2 import.

Logging setup at import: remove the default loguru sink, then add a file sink at Path.home() / "face_detection.log" and a stderr sink, both level INFO with format "{time:YYYY-MM-DD HH:mm:ss,SSS} - {level} - {message}".

Functions:
- rglob(root, pattern: str = "*", skip_dirs=None) -> list[Path]: recursive fnmatch walker built on os.scandir; never follows or returns symlinks; prunes directory names found in skip_dirs (defaulting to the corpus skip table: .git, __pycache__, node_modules, venvs, caches, and similar); OSError while listing a directory silently ends that branch; patterns containing a slash delegate to pathlib rglob.
- is_image_file(path: Path) -> bool
- create_face_detector(cascade_path) -> callable or None: loads cv2.CascadeClassifier(CASCADE_DIR + cascade_path[0]); if the classifier is empty, log an error and return None; otherwise return a detect_face(image_path: Path) -> bool closure.
- process_image_batch(args) -> tuple: args = (image_path, current_dir, noface_dir, cascade_path); returns a 4-tuple (image_path, destination or None, moved: bool, has_face: bool).
- collect_images(directory: Path, exclude_dir: Path) -> list
- process_images(num_workers: int | None = None) -> bool
- main() -> None (terminates via sys.exit)

## Behavior & Invariants

- detect_face: read with cv2.imread; an unreadable image logs a warning and returns True (treated as having a face). If the larger of width or height exceeds MAX_DIMENSION, downscale proportionally with cv2.resize and INTER_AREA. Convert BGR to grayscale, apply cv2.equalizeHist, then detectMultiScale with scaleFactor=1.1, minNeighbors=5, minSize=(30, 30), flags=cv2.CASCADE_SCALE_IMAGE. Return True iff at least one face was found. Any exception logs an error and returns True. Conservative invariant: unreadable or failing images always stay in place.
- Batch: builds a fresh detector per item (never shares classifier state across items or processes). If the detector is unavailable or the image no longer exists, return (path, None, False, True). For a no-face image, compute its path relative to the current directory (bare filename if outside it), move it with shutil.move to noface_dir / relative path after creating the destination parent (parents=True, exist_ok=True), and return (path, destination, True, False). Face images return (path, None, False, True). Any processing exception logs and returns (path, None, False, True).
- collect_images: enumerate rglob(directory, "*"), drop anything inside exclude_dir (direct child or deeper via a parents check), keep only existing files with a recognized image suffix; a scan error logs and returns the list gathered so far.
- process_images: scan root is Path.cwd(); destination is the fixed /sdcard/DCIM/noface, created with exist_ok=True (failure prints an ERROR line and returns False). An empty scan prints "No images found!" and returns False. Worker count: None means min(cpu_count(), len(images), 4), then always clamped to the range 1 through 4. With more than one worker, use a multiprocessing Pool with imap_unordered and a tqdm progress bar (desc "Processing images", unit "img"); otherwise process sequentially under tqdm. Print a summary: total images, with faces, without faces, moved count, elapsed seconds (2 decimals), speed in images/second (1 decimal), and, when anything moved, the destination line. Return True when the run completes.
- CLI: no argparse; if sys.argv has a first argument it is parsed as an int worker count, and a non-numeric value prints "Invalid worker count: {arg}, using auto-detection" and falls back to auto. main prints a cascade-check line and a banner describing the with-faces-stay / without-faces-move policy, runs process_images, and exits 0 on success, 1 otherwise. Entry point: raise SystemExit(main()) under the __main__ guard.
- Import-time cv2 guard: if cv2 cannot be imported, print "OpenCV not installed. Install with: pkg install opencv" and exit 1 before any other work.

## Constraints

- ; from __future__ import annotations first.
- Stdlib: fnmatch.fnmatchcase, os, pathlib.Path, shutil, sys, time; multiprocessing Pool and cpu_count plus tqdm are imported inside process_images.
- Third-party: loguru (file and stderr sinks as specified), opencv-python cv2 (only the calls listed above), tqdm (progress display). cv2 and tqdm are pinned dependencies.
- Keep the scandir-based walker, per-item detector construction, and the 4-worker cap.

## Known Issues

- main validates cascades by testing the truthiness of the hardcoded non-empty filename list, which can never fail, so a missing cascade file goes undetected until the classifier loads empty. Intended behavior: before starting, verify the cascade file actually exists on disk under CASCADE_DIR; when it does not, print "Cascade file not found!" plus the pkg install hint and exit 1.
- The FACE_DETECTION_AVAILABLE re-check inside main is unreachable because the import-time guard already exits the process. Keep the import-time guard as the authoritative OpenCV availability check.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
import sys
import time

from loguru import logger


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


logger.remove()
logger.add(
    Path.home() / "face_detection.log", level="INFO", format="{time:YYYY-MM-DD HH:mm:ss,SSS} - {level} - {message}"
)
logger.add(sys.stderr, level="INFO", format="{time:YYYY-MM-DD HH:mm:ss,SSS} - {level} - {message}")
try:
    import cv2

    FACE_DETECTION_AVAILABLE = True
except ImportError:
    FACE_DETECTION_AVAILABLE = False
    print("❌ OpenCV not installed. Install with: pkg install opencv")
    sys.exit(1)
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".webp"}
MAX_DIMENSION = 640
CASCADE_DIR = "/data/data/com.termux/files/home/.local/share/opencv4/haarcascades/"
cascade_path = ["frontalface_default.xml", "frontalface_alt.xml", "frontalface_alt2.xml", "frontalface_alt_tree.xml"]


def is_image_file(path: Path) -> bool:
    return path.suffix.lower() in IMAGE_EXTENSIONS


def create_face_detector(cascade_path):
    face_cascade = cv2.CascadeClassifier(CASCADE_DIR + cascade_path[0])
    if face_cascade.empty():
        logger.error("Failed to load cascade classifier")
        return None

    def detect_face(image_path: Path) -> bool:
        try:
            image = cv2.imread(str(image_path))
            if image is None:
                logger.warning(f"Cannot read image: {image_path.name}")
                return True
            h, w = image.shape[:2]
            max_dim = max(h, w)
            if max_dim > MAX_DIMENSION:
                scale = MAX_DIMENSION / max_dim
                new_w, new_h = int(w * scale), int(h * scale)
                image = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            gray = cv2.equalizeHist(gray)
            faces = face_cascade.detectMultiScale(
                gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30), flags=cv2.CASCADE_SCALE_IMAGE
            )
            return len(faces) > 0
        except Exception as e:
            logger.error(f"Face detection error for {image_path.name}: {e}")
            return True

    return detect_face


def process_image_batch(args):
    image_path, current_dir, noface_dir, cascade_path = args
    detect_face = create_face_detector(cascade_path)
    if detect_face is None:
        return image_path, None, False, True
    try:
        if not image_path.exists():
            return image_path, None, False, True
        has_face = detect_face(image_path)
        if not has_face:
            try:
                relative_path = image_path.relative_to(current_dir)
            except ValueError:
                relative_path = image_path.name
            destination = noface_dir / relative_path
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(image_path), str(destination))
            return image_path, destination, True, has_face
        else:
            return image_path, None, False, has_face
    except Exception as e:
        logger.error(f"Error processing {image_path.name}: {e}")
        return image_path, None, False, True


def collect_images(directory: Path, exclude_dir: Path) -> list:
    images = []
    try:
        for path in rglob(directory, "*"):
            if exclude_dir in path.parents or path.parent == exclude_dir:
                continue
            if path.is_file() and is_image_file(path):
                images.append(path)
    except Exception as e:
        logger.error(f"Error scanning directory: {e}")
    return images


def process_images(num_workers: int | None = None):
    from multiprocessing import Pool, cpu_count
    from tqdm import tqdm

    current_dir = Path.cwd()
    noface_dir = Path("/sdcard/DCIM/noface")
    try:
        noface_dir.mkdir(exist_ok=True)
    except Exception as e:
        print(f"❌ ERROR: Cannot create directory {noface_dir}: {e}")
        return False
    print("\n🔍 Scanning for images...")
    images = collect_images(current_dir, noface_dir)
    if not images:
        print("⚠️ No images found!")
        return False
    print(f"📸 Found {len(images)} images")
    if num_workers is None:
        num_workers = min(cpu_count(), len(images), 4)
    num_workers = max(1, min(num_workers, 4))
    print(f"⚙️ Using {num_workers} worker processes\n")
    args_list = [(img, current_dir, noface_dir, cascade_path) for img in images]
    results = []
    start_time = time.time()
    if num_workers > 1:
        with Pool(processes=num_workers) as pool:
            for result in tqdm(
                pool.imap_unordered(process_image_batch, args_list),
                total=len(images),
                desc="Processing images",
                unit="img",
            ):
                results.append(result)
    else:
        for args in tqdm(args_list, desc="Processing images", unit="img"):
            results.append(process_image_batch(args))
    elapsed_time = time.time() - start_time
    total = len(results)
    moved = sum(1 for _, _, moved, _ in results if moved)
    noface_count = sum(1 for _, _, _, has_face in results if not has_face)
    has_face_count = total - noface_count
    print("\n" + "=" * 40)
    print("📊 SUMMARY")
    print("-" * 40)
    print(f"Total images:     {total}")
    print(f"With faces:       {has_face_count}")
    print(f"Without faces:    {noface_count}")
    print(f"Moved to noface: {moved}")
    print(f"Time elapsed:     {elapsed_time:.2f} seconds")
    print(f"Speed:            {total / elapsed_time:.1f} images/second")
    if moved > 0:
        print(f"\n📁 Moved to: {noface_dir}")
    print("-" * 40)
    return True


def main():
    print("🔍 Checking for Haar cascade file...")
    if not cascade_path:
        print("❌ Cascade file not found!")
        print("Install OpenCV with: pkg install opencv")
        sys.exit(1)
    print(f"✅ CASCADE FOUND: {cascade_path}")
    if not FACE_DETECTION_AVAILABLE:
        sys.exit(1)
    print("\n" + "=" * 40)
    print("📸 FACE DETECTION IMAGE ORGANIZER")
    print("-" * 40)
    print(f"Working directory: {Path.cwd()}")
    print("Images WITH faces → stay in place")
    print("Images WITHOUT faces → moved to 'noface/'")
    print("-" * 40)
    num_workers = None
    if len(sys.argv) > 1:
        try:
            num_workers = int(sys.argv[1])
            print(f"\n⚙️ Using {num_workers} workers (from command line)")
        except ValueError:
            print(f"\n⚠️ Invalid worker count: {sys.argv[1]}, using auto-detection")
    success = process_images(num_workers)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    raise SystemExit(main())
