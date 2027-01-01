#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI tool that recursively converts image files to JPEG in place, deleting originals on success, using the best available imaging backend and optional jpegoptim post-optimization.

## Goal
Given a root directory (default: current directory), find every image file below it (skipping junk/venv/build directories and symlinks), convert each non-JPEG image to a sibling .jpg at quality 75, re-optimize it with jpegoptim at quality 70 when that binary exists, delete the original after a successful conversion, and print a live per-file report plus a final summary of counts and space freed. Typical context: cleaning photo/screenshot folders on Android/Termux where opencv-python, scikit-image, or Pillow may or may not be installed.

## Interface
- Constants: SKIP_DIRS (frozenset: .git .hg .svn node_modules __pycache__ .venv venv env .env .tox .mypy_cache .pytest_cache .ruff_cache .cache dist build .egg-info .idea .vscode site-packages .ipynb_checkpoints); IMAGE_EXTS (frozenset of lowercase extensions: .png .bmp .gif .tif .tiff .webp .ico .ppm .pgm .pbm .pnm .jp2 .j2k .jfif .jpe .jpeg .jpg .heic .heif); JPG_EXTS (frozenset: .jpg .jpeg .jpe .jfif); INTERMEDIATE_QUALITY = 75; JPEGOPTIM_QUALITY = 70; BACKEND (module global, default "pillow", set per worker by init_worker).
- detect_backend() -> str: name of the first importable backend among cv2, skimage, pillow; none available -> SystemExit("No imaging backend available. Install opencv-python, scikit-image, or pillow.").
- init_worker(backend: str) -> None: set the BACKEND global (used as pool initializer).
- walk_images(root: str): generator yielding Path objects for every matching image below root.
- _pil_to_rgb(im): convert a PIL image to RGB, compositing RGBA/LA/palette-with-transparency over a white background.
- _load_save_cv2(src: Path, dst: Path) -> None; _load_save_skimage(src: Path, dst: Path) -> None; _load_save_pillow(src: Path, dst: Path) -> None: backend converters writing JPEG at INTERMEDIATE_QUALITY.
- load_save(src: Path, dst: Path) -> None: dispatch on BACKEND.
- optimize_jpg(path: Path) -> bool: run jpegoptim on the file; True only on return code 0.
- convert_one(src_path_str: str) -> tuple[str, int, int, str, str]: (path, original bytes, new bytes, status in ok/skip/error, message).
- main() -> None. CLI: no argparse; optional argv[1] is the root, default ".".

## Behavior & Invariants
- Walker: stack-based os.scandir traversal; symlink entries are never yielded or descended; directory names in SKIP_DIRS are pruned; unreadable directories and entries are silently skipped; extension matching is case-insensitive.
- convert_one skip rules (status skip): extension already in JPG_EXTS (message "already jpg"); the .jpg sibling produced by with_suffix(".jpg") already exists (message "target exists"). A stat failure yields status error with the OSError text.
- Conversion flow: the backend writes the JPEG, jpegoptim runs best-effort (its return value is ignored), the new size is read from the written file, and the original is unlinked only afterward. Unlink failure -> status error "unlink: ..." with no data loss (JPEG kept). Any conversion exception -> the partial destination is deleted and status error carries str(exception).
- cv2 backend: imread with IMREAD_UNCHANGED (None -> ValueError); uint16 data is shifted down to uint8, floats scaled by 255 and clipped; 4-channel images are alpha-composited over white; imwrite failure -> ValueError. skimage backend: arrays are converted through PIL (4-channel via _pil_to_rgb, 3-channel as RGB, 2-D as grayscale); other shapes -> ValueError. Pillow backend: Image.open plus an explicit load(), then _pil_to_rgb and save.
- optimize_jpg command: jpegoptim --quiet --strip-all -m 70 on the path, capture_output, timeout 60 seconds; FileNotFoundError and TimeoutExpired -> False.
- main: prints header lines "Backend:   {backend}", "jpegoptim: yes" or "jpegoptim: no (optimization skipped)", "Root:      {resolved root}", then a blank line; runs a multiprocessing.Pool with initializer=init_worker and initargs=(backend,), consuming imap_unordered over the walker; each result prints flushed as "[OK]   {path}  {orig}B -> {new}B ({tag})", "[SKIP] {path}: {msg}", or "[ERR]  {path}: {msg}", where tag is "saved X.X%" when smaller or "grew X.X%" when larger. Final block: "Total: {n}  converted: {ok}  skipped: {s}  errors: {e}" followed by a space-delta line in bytes/KiB/MiB ("Space freed:", "Space OCCUPIED MORE:", or "Space change:        0 bytes", labels aligned).
- Empty or nonexistent root: the walker yields nothing and totals are zero.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python. No __future__ import.
- Stdlib: os, pathlib, shutil, subprocess, sys; multiprocessing imported inside main only.
- Third-party (all lazy imports inside functions): cv2 and numpy (cv2 backend), skimage.io (skimage backend), PIL.Image (pillow backend and shared compositing). Nothing imaging-related is imported at module import time.

## Known Issues
The original detect_backend returned backend names without actually importing anything, so it always reported cv2 and workers without opencv crashed at conversion time. The required behavior is real import attempts in the order cv2, skimage, pillow, returning the first that succeeds.
"""

import os
from pathlib import Path
import shutil
import subprocess
import sys

import PIL.Image


SKIP_DIRS = frozenset({
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    ".env",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".cache",
    "dist",
    "build",
    ".egg-info",
    ".idea",
    ".vscode",
    "site-packages",
    ".ipynb_checkpoints",
})

IMAGE_EXTS = frozenset({
    ".png",
    ".bmp",
    ".gif",
    ".tif",
    ".tiff",
    ".webp",
    ".ico",
    ".ppm",
    ".pgm",
    ".pbm",
    ".pnm",
    ".jp2",
    ".j2k",
    ".jfif",
    ".jpe",
    ".jpeg",
    ".jpg",
    ".heic",
    ".heif",
})

# Anything that is already JPEG-family: don't re-encode (avoid quality loss).
JPG_EXTS = frozenset({".jpg", ".jpeg", ".jpe", ".jfif"})

INTERMEDIATE_QUALITY = 75  # quality when writing via backend
JPEGOPTIM_QUALITY = 70  # final quality target for jpegoptim

BACKEND = "pillow"  # overwritten in each worker by init_worker()


def detect_backend() -> str:
    try:
        return "cv2"
    except ImportError:
        pass
    try:
        return "skimage"
    except ImportError:
        pass
    try:
        return "pillow"
    except ImportError:
        raise SystemExit("No imaging backend available. Install opencv-python, scikit-image, or pillow.")


def init_worker(backend: str) -> None:
    global BACKEND
    BACKEND = backend


# ---------- filesystem walker ----------


def walk_images(root: str):
    """Generator: yield Path of every image under root.

    Uses os.scandir, skips symlinks and common junk/venv/build dirs.
    """
    stack = [root]
    while stack:
        cur = stack.pop()
        try:
            it = os.scandir(cur)
        except OSError:
            continue
        with it:
            for entry in it:
                try:
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name not in SKIP_DIRS:
                            stack.append(entry.path)
                    elif entry.is_file(follow_symlinks=False):
                        ext = os.path.splitext(entry.name)[1].lower()
                        if ext in IMAGE_EXTS:
                            yield Path(entry.path)
                except OSError:
                    continue


# ---------- backend implementations ----------


def _pil_to_rgb(im):

    from PIL import Image

    if im.mode == "RGB":
        return im
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        if im.mode != "RGBA":
            im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[3])
        return bg
    return im.convert("RGB")


def _load_save_cv2(src: Path, dst: Path) -> None:

    import cv2
    import numpy as np

    img = cv2.imread(str(src), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ValueError("cv2.imread returned None")
    if img.dtype != np.uint8:
        if img.dtype == np.uint16:
            img = (img >> 8).astype(np.uint8)
        elif np.issubdtype(img.dtype, np.floating):
            img = np.clip(img * 255, 0, 255).astype(np.uint8)
        else:
            img = img.astype(np.uint8)
    if img.ndim == 3 and img.shape[2] == 4:
        alpha = img[..., 3:4].astype(np.float32) / 255.0
        rgb = img[..., :3].astype(np.float32)
        white = np.full_like(rgb, 255.0)
        img = (rgb * alpha + white * (1.0 - alpha)).astype(np.uint8)
    ok = cv2.imwrite(str(dst), img, [cv2.IMWRITE_JPEG_QUALITY, INTERMEDIATE_QUALITY])
    if not ok:
        raise ValueError("cv2.imwrite failed")


def _load_save_skimage(src: Path, dst: Path) -> None:

    import numpy as np
    from PIL import Image
    from skimage import io as skio

    img = skio.imread(str(src))
    if img.dtype != np.uint8:
        if np.issubdtype(img.dtype, np.floating):
            img = np.clip(img * 255, 0, 255).astype(np.uint8)
        elif img.dtype == np.uint16:
            img = (img >> 8).astype(np.uint8)
        else:
            img = img.astype(np.uint8)
    if img.ndim == 3 and img.shape[2] == 4:
        pil = _pil_to_rgb(Image.fromarray(img, "RGBA"))
    elif img.ndim == 3 and img.shape[2] == 3:
        pil = Image.fromarray(img, "RGB")
    elif img.ndim == 2:
        pil = Image.fromarray(img, "L")
    else:
        raise ValueError(f"unsupported array shape {img.shape}")
    pil.save(str(dst), "JPEG", quality=INTERMEDIATE_QUALITY)


def _load_save_pillow(src: Path, dst: Path) -> None:

    from PIL import Image

    with Image.open(src) as im:
        im.load()
        rgb = _pil_to_rgb(im)
        rgb.save(str(dst), "JPEG", quality=INTERMEDIATE_QUALITY)


def load_save(src: Path, dst: Path) -> None:
    if BACKEND == "cv2":
        _load_save_cv2(src, dst)
    elif BACKEND == "skimage":
        _load_save_skimage(src, dst)
    else:
        _load_save_pillow(src, dst)


def optimize_jpg(path: Path) -> bool:
    try:
        r = subprocess.run(
            ["jpegoptim", "--quiet", "--strip-all", "-m", str(JPEGOPTIM_QUALITY), str(path)],
            capture_output=True,
            timeout=60,
        )
        return r.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


# ---------- worker ----------


def convert_one(src_path_str: str):
    """Return (path, orig_bytes, new_bytes, status, msg)."""
    src = Path(src_path_str)
    ext = src.suffix.lower()

    if ext in JPG_EXTS:
        return (str(src), 0, 0, "skip", "already jpg")
    dst = src.with_suffix(".jpg")
    if dst.exists():
        return (str(src), 0, 0, "skip", "target exists")

    try:
        orig_size = src.stat().st_size
    except OSError as e:
        return (str(src), 0, 0, "error", f"stat: {e}")

    try:
        load_save(src, dst)
        optimize_jpg(dst)
        new_size = dst.stat().st_size
        try:
            src.unlink()
        except OSError as e:
            # jpg is fine, original still there -> no data loss, just wasted space
            return (str(src), orig_size, new_size, "error", f"unlink: {e}")
        return (str(src), orig_size, new_size, "ok", "")
    except Exception as e:
        # clean up partial output
        try:
            if dst.exists():
                dst.unlink()
        except OSError:
            pass
        return (str(src), 0, 0, "error", str(e))


# ---------- main ----------


def main() -> None:
    import multiprocessing as mp

    root = sys.argv[1] if len(sys.argv) > 1 else "."
    backend = detect_backend()
    have_jpegoptim = shutil.which("jpegoptim") is not None

    print(f"Backend:   {backend}")
    print(f"jpegoptim: {'yes' if have_jpegoptim else 'no (optimization skipped)'}")
    print(f"Root:      {Path(root).resolve()}")
    print(flush=True)

    total = ok = skipped = errors = 0
    total_orig = total_new = 0

    with mp.Pool(initializer=init_worker, initargs=(backend,)) as pool:
        for result in pool.imap_unordered(convert_one, walk_images(root)):
            path, orig, new, status, msg = result
            total += 1

            if status == "ok":
                ok += 1
                total_orig += orig
                total_new += new
                saved = orig - new
                pct = (saved / orig * 100.0) if orig else 0.0
                tag = f"saved {pct:.1f}%" if pct >= 0 else f"grew {-pct:.1f}%"
                print(f"[OK]   {path}  {orig}B -> {new}B ({tag})", flush=True)
            elif status == "skip":
                skipped += 1
                print(f"[SKIP] {path}: {msg}", flush=True)
            else:
                errors += 1
                print(f"[ERR]  {path}: {msg}", flush=True)

    print()
    print(f"Total: {total}  converted: {ok}  skipped: {skipped}  errors: {errors}")
    diff = total_orig - total_new
    if diff > 0:
        print(f"Space freed:         {diff} bytes ({diff / 1024:.2f} KiB, {diff / 1024 / 1024:.2f} MiB)")
    elif diff < 0:
        print(f"Space OCCUPIED MORE: {-diff} bytes ({-diff / 1024:.2f} KiB, {-diff / 1024 / 1024:.2f} MiB)")
    else:
        print("Space change:        0 bytes")


if __name__ == "__main__":
    main()
