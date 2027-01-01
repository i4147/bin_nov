#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI that batch-converts images to a target format by auto-detecting or forcing one of four backends (OpenCV, scikit-image, Pillow, ImageMagick), converting in parallel with alpha-flattening, quality mapping, collision-safe outputs, keep/force modes and dry-run or listing modes.

## Goal
Convert every image under the given files or directories (default current directory) to an output extension (default jpg) at a chosen quality, replacing sources unless told to keep them, and summarize processed, error and skip counts plus disk-space deltas. Works entirely from whatever libraries are installed; absence of all backends is a clean error, not a crash.

## Interface
Module state: placeholders cv2, np, ski_io, ski_color and Image, each None until its optional import succeeds, plus _HAS, a dict with keys cv2, skimage, pillow, imagemagick set True when the corresponding import or binary detection succeeds (ImageMagick when a magick or convert executable is on PATH). TARGET_EXTS maps each backend to its writable extension set: cv2 (jpg, jpeg, png, bmp, tiff, tif, webp), skimage (same without webp), pillow (plus gif), imagemagick (plus gif, avif, heic). PRIORITY is the fixed auto-detection order cv2, skimage, pillow, imagemagick.

Functions:
- detect_backend(preferred: Optional[str] = None) -> str. A preferred name is lowercased and must be a known key and installed, else "none"; automatic mode returns the first installed name in PRIORITY order, else "none".
- unique_path(path: Path) -> Path. Returns the path when free, otherwise stem_1, stem_2, ... within the same parent.
- collect_images(paths: Sequence[Path], exts: Sequence[str], recursive: bool) -> list[Path]. Extension set is lowercased and given leading dots; file arguments are included when their suffix matches; directories are walked with os.walk not following symlinks when recursive, otherwise scanned one level deep with os.scandir (symlinks excluded, OSError suppressed); unresolvable or missing entries contribute nothing.
- _normalize_to(to: str) -> str. Lowercased with leading dots stripped; jpg and jpeg fold to .jpg; tif and tiff fold to .tiff; anything else becomes a dot-prefixed extension.
- process_cv2(src, dst, quality, to_ext) -> bool. Reads unchanged; a grayscale image passes through; a four-channel image composites its alpha over a white background into three channels; JPEG uses the quality parameter, PNG derives a 0 to 9 compression level as (100 minus quality) integer-divided by 10 clamped, WEBP uses the quality parameter; returns the writer's boolean.
- process_skimage(src, dst, quality, to_ext) -> bool. Reads via skimage io; four-channel input converts rgba2rgb then scales to 0 to 255 uint8; JPEG passes quality to imsave; returns True after saving, False on a None read.
- process_pillow(src, dst, quality, to_ext) -> bool. Transparency-aware: RGBA, LA or palette-with-transparency images keep alpha for alpha-capable targets (png, webp, gif, tiff) and otherwise paste onto a white RGB background using the alpha channel as mask; JPEG forces RGB conversion; save kwargs are quality plus optimize for JPEG, quality plus method 4 for WEBP, optimize for PNG; the explicit format name map covers jpg, jpeg, png, bmp, tiff, tif, webp, gif with an uppercased extension fallback.
- process_imagemagick(src, dst, quality, to_ext) -> bool. Prefers magick over convert; runs src, -background white, -alpha remove, -alpha off, -quality value, dst with 120 second timeout and captured output; CalledProcessError, TimeoutExpired and OSError return False; success requires the destination file to exist.
- process_file(path, backend, to_ext: str = ".jpg", quality: int = 95, keep: bool = False, force: bool = False) -> tuple[str, Optional[int], Optional[int]]. Returns a message string prefixed ok:, skip: or error: plus the before and after byte sizes (None unless ok). Skips non-files and, without force, files already in the target format. The output path is the source path with the new suffix, or a unique_path variant when it exists and force is off; with force it overwrites. An unusable backend or a backend exception yields an error result; a failed or missing encode deletes any partial output; success deletes the source unless keep is set. The ok message shows both sizes via dh.fsz.
- parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace.
- main(argv: Optional[Sequence[str]] = None) -> int.

## Behavior & Invariants
CLI: description "Convert images to a target format (default: jpg)", RawDescriptionHelpFormatter, epilog listing installed backends as a space-joined string or "(none)". Positional paths (nargs star, Path type, default current directory). Flags: -b/--backend choices from PRIORITY, default None meaning auto, metavar NAME; -o/--to default jpg, metavar EXT; -q/--quality int default 95; -r/--recursive; -k/--keep; -f/--force (overwrite existing targets and convert already-matching files); -e/--ext append action adding extra source extensions, repeatable; -v/--verbose; -d/--dry-run; -l/--list-targets; -L/--list-backends. -L prints a yes/no status line per backend in priority order and exits 0. Without an installed backend exit 2 with a specific message (naming the forced backend, or the four candidates when auto). --list-targets prints the backend name and its sorted target set and exits 0. A requested target outside the backend's set exits 2 listing the available targets. Quality clamps to 1 through 100. Source extensions default to webp, bmp, png, tiff, tif, jpeg, jpg, gif, extended by -e values and deduplicated preserving order. Files already in the target format are filtered out unless force. Empty result prints "no images found" and exits 0; dry-run prints the file list plus a count summary and exits 0. Concurrency: dh.MAX_WORKERS jobs (zero means cpu count, floor 1); a single job runs sequentially, otherwise a pool is used (Python 3.14 or later prefers InterpreterPoolExecutor when available, else ProcessPoolExecutor). Results print per file when verbose; otherwise only error messages go to stderr. The summary line reports backend, target extension, processed, errors and skipped counts; a nonzero net size change prints a space change line; when scanning the current directory (no path arguments) the tool compares dh.gsz of the directory before and after and prints the freed amount. Exit code 1 when any conversion errored, else 0.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python" with from __future__ import annotations. Third-party, all optional and guarded: opencv-python (cv2), numpy, scikit-image (color and io), Pillow; ImageMagick used as an external binary. External dh as used: MAX_WORKERS (default parallel jobs, 0 meaning automatic), fsz(value) human-readable byte formatting, gsz(path) total size of a directory tree. Stdlib: argparse, contextlib, os, pathlib, shutil, subprocess, sys, typing; concurrent.futures imported in main. Keep the graceful optional-import design, per-backend alpha flattening rules and the unique-path collision avoidance.
"""

from __future__ import annotations
import argparse
import contextlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import TYPE_CHECKING, Any, Callable, Optional, Sequence

from dh import MAX_WORKERS, fsz, gsz


cv2: Any = None
np: Any = None
ski_io: Any = None
ski_color: Any = None
Image: Any = None
_HAS: dict[str, bool] = {"cv2": False, "skimage": False, "pillow": False, "imagemagick": False}
try:
    import cv2 as _cv2
    import numpy as _np

    cv2 = _cv2
    np = _np
    _HAS["cv2"] = True
except ImportError:
    pass
try:
    import numpy as _np
    from skimage import (
        color as _ski_color,
        io as _ski_io,
    )

    ski_io = _ski_io
    ski_color = _ski_color
    if np is None:
        np = _np
    _HAS["skimage"] = True
except ImportError:
    pass
try:
    from PIL import Image as _Image

    Image = _Image
    _HAS["pillow"] = True
except ImportError:
    pass
if shutil.which("convert") or shutil.which("magick"):
    _HAS["imagemagick"] = True
TARGET_EXTS: dict[str, set[str]] = {
    "cv2": {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp"},
    "skimage": {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif"},
    "pillow": {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp", ".gif"},
    "imagemagick": {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp", ".gif", ".avif", ".heic"},
}
PRIORITY: tuple[str, str, str, str] = ("cv2", "skimage", "pillow", "imagemagick")


def detect_backend(preferred: Optional[str] = None) -> str:
    if preferred:
        preferred = preferred.lower()
        if preferred not in _HAS:
            return "none"
        if _HAS[preferred]:
            return preferred
        return "none"
    for name in PRIORITY:
        if _HAS[name]:
            return name
    return "none"


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    parent = path.parent
    n = 1
    while True:
        candidate = parent / f"{stem}_{n}{suffix}"
        if not candidate.exists():
            return candidate
        n += 1


def collect_images(paths: Sequence[Path], exts: Sequence[str], recursive: bool) -> list[Path]:

    found: list[Path] = []
    ext_set = {e.lower() if e.startswith(".") else f".{e.lower()}" for e in exts}
    for p in paths:
        p = p.resolve()
        if p.is_file():
            if p.suffix.lower() in ext_set:
                found.append(p)
        elif p.is_dir():
            if recursive:
                for root, _, files in os.walk(p, followlinks=False):
                    for name in files:
                        fp = Path(root) / name
                        if fp.suffix.lower() in ext_set:
                            found.append(fp)
            else:
                try:
                    with os.scandir(p) as it:
                        for entry in it:
                            if entry.is_file(follow_symlinks=False):
                                fp = Path(entry.path)
                                if fp.suffix.lower() in ext_set:
                                    found.append(fp)
                except OSError:
                    pass
    return found


def _normalize_to(to: str) -> str:
    to = to.lower().lstrip(".")
    if to in ("jpg", "jpeg"):
        return ".jpg"
    if to in ("tif", "tiff"):
        return ".tiff"
    return f".{to}"


def process_cv2(src: Path, dst: Path, quality: int, to_ext: str) -> bool:
    img = cv2.imread(str(src), cv2.IMREAD_UNCHANGED)
    if img is None:
        return False
    if img.ndim == 2:
        final = img
    elif img.shape[2] == 4:
        b, g, r, a = cv2.split(img)
        alpha = a.astype(np.float32) / 255.0
        white = 255.0
        b = (b.astype(np.float32) * alpha + white * (1.0 - alpha)).astype(np.uint8)
        g = (g.astype(np.float32) * alpha + white * (1.0 - alpha)).astype(np.uint8)
        r = (r.astype(np.float32) * alpha + white * (1.0 - alpha)).astype(np.uint8)
        final = cv2.merge((b, g, r))
    else:
        final = img
    params: list[int] = []
    if to_ext in (".jpg", ".jpeg"):
        params = [int(cv2.IMWRITE_JPEG_QUALITY), quality]
    elif to_ext == ".png":
        params = [int(cv2.IMWRITE_PNG_COMPRESSION), max(0, min(9, (100 - quality) // 10))]
    elif to_ext == ".webp":
        params = [int(cv2.IMWRITE_WEBP_QUALITY), quality]
    return bool(cv2.imwrite(str(dst), final, params))


def process_skimage(src: Path, dst: Path, quality: int, to_ext: str) -> bool:
    img = ski_io.imread(str(src))
    if img is None:
        return False
    if img.ndim == 2:
        rgb = img
    elif img.shape[-1] == 4:
        rgb = ski_color.rgba2rgb(img)
        rgb = (np.clip(rgb, 0, 1) * 255).astype(np.uint8)
    else:
        rgb = img
    kwargs = {}
    if to_ext in (".jpg", ".jpeg"):
        kwargs["quality"] = quality
    ski_io.imsave(str(dst), rgb, **kwargs)
    return True


def process_pillow(src: Path, dst: Path, quality: int, to_ext: str) -> bool:
    with Image.open(src) as img:
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            if to_ext in (".png", ".webp", ".gif", ".tiff", ".tif"):
                final = img.convert("RGBA") if img.mode != "RGBA" else img
            else:
                background = Image.new("RGB", img.size, (255, 255, 255))
                if img.mode == "P":
                    img = img.convert("RGBA")
                background.paste(img, mask=img.split()[-1] if img.mode in ("RGBA", "LA") else None)
                final = background
        elif to_ext in (".jpg", ".jpeg") and img.mode != "RGB":
            final = img.convert("RGB")
        else:
            final = img
        save_kwargs = {}
        if to_ext in (".jpg", ".jpeg"):
            save_kwargs = {"quality": quality, "optimize": True}
        elif to_ext == ".webp":
            save_kwargs = {"quality": quality, "method": 4}
        elif to_ext == ".png":
            save_kwargs = {"optimize": True}
        fmt = {
            ".jpg": "JPEG",
            ".jpeg": "JPEG",
            ".png": "PNG",
            ".bmp": "BMP",
            ".tiff": "TIFF",
            ".tif": "TIFF",
            ".webp": "WEBP",
            ".gif": "GIF",
        }.get(to_ext, to_ext[1:].upper())
        final.save(dst, fmt, **save_kwargs)
    return True


def process_imagemagick(src: Path, dst: Path, quality: int, to_ext: str) -> bool:

    cmd = shutil.which("magick") or shutil.which("convert")
    if not cmd:
        return False
    try:
        args = [
            cmd,
            str(src),
            "-background",
            "white",
            "-alpha",
            "remove",
            "-alpha",
            "off",
            "-quality",
            str(quality),
            str(dst),
        ]
        subprocess.run(args, check=True, capture_output=True, timeout=120)
        return dst.is_file()
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
        return False


def process_file(
    path: str | Path, backend: str, to_ext: str = ".jpg", quality: int = 95, keep: bool = False, force: bool = False
) -> tuple[str, Optional[int], Optional[int]]:

    path = Path(path)
    if not path.is_file():
        return (f"skip: {path.name} (not a file)", None, None)
    if path.suffix.lower() == to_ext and not force:
        return (f"skip: {path.name} (already {to_ext})", None, None)
    before = path.stat().st_size
    out = path.with_suffix(to_ext)
    if out.exists() and not force:
        out = unique_path(out)
    success = False
    try:
        if backend == "cv2":
            success = process_cv2(path, out, quality, to_ext)
        elif backend == "skimage":
            success = process_skimage(path, out, quality, to_ext)
        elif backend == "pillow":
            success = process_pillow(path, out, quality, to_ext)
        elif backend == "imagemagick":
            success = process_imagemagick(path, out, quality, to_ext)
        else:
            return (f"error: {path.name} (no backend available)", None, None)
    except Exception as exc:
        return (f"error: {path.name} ({exc})", None, None)
    if not success or not out.is_file():
        if out.exists():
            with contextlib.suppress(OSError):
                out.unlink()
        return (f"error: {path.name} (encode failed)", None, None)
    after = out.stat().st_size
    if not keep:
        with contextlib.suppress(OSError):
            path.unlink()
    return (f"ok: {path.name} → {out.name} ({fsz(before)} → {fsz(after)})", before, after)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:

    installed = [n for n in PRIORITY if _HAS[n]]
    installed_str = " ".join(installed) or "(none)"
    p = argparse.ArgumentParser(
        description="Convert images to a target format (default: jpg)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f"installed backends: {installed_str}",
    )
    p.add_argument("paths", nargs="*", type=Path, help="files or directories (default: current dir)")
    p.add_argument(
        "-b",
        "--backend",
        choices=list(PRIORITY),
        default=None,
        metavar="NAME",
        help=f"force backend (default: auto). installed: {installed_str}",
    )
    p.add_argument("-o", "--to", default="jpg", metavar="EXT", help="output format/extension (default: jpg)")
    p.add_argument(
        "-q", "--quality", type=int, default=95, metavar="Q", help="quality 1-100 where applicable (default 95)"
    )
    p.add_argument("-r", "--recursive", action="store_true", help="recurse into directories")
    p.add_argument("-k", "--keep", action="store_true", help="keep original files")
    p.add_argument("-f", "--force", action="store_true", help="overwrite existing targets / convert already-matching")
    p.add_argument(
        "-e",
        "--ext",
        action="append",
        default=None,
        metavar="EXT",
        help="extra source extension to include (can repeat)",
    )
    p.add_argument("-v", "--verbose", action="store_true", help="print per-file results")
    p.add_argument("-d", "--dry-run", action="store_true", help="list files that would be processed and exit")
    p.add_argument(
        "-l",
        "--list-targets",
        action="store_true",
        help="print available target extensions for selected/auto backend and exit",
    )
    p.add_argument("-L", "--list-backends", action="store_true", help="print installed backends and exit")
    return p.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:

    import concurrent.futures

    args = parse_args(argv)
    if args.list_backends:
        print("installed backends:")
        for name in PRIORITY:
            status = "yes" if _HAS[name] else "no"
            print(f"  {name}: {status}")
        return 0
    backend = detect_backend(args.backend)
    if backend == "none":
        if args.backend:
            print(f"error: backend '{args.backend}' is not installed", file=sys.stderr)
        else:
            print("error: no image backend available (need cv2 / skimage / pillow / imagemagick)", file=sys.stderr)
        return 2
    available_targets = TARGET_EXTS.get(backend, set())
    if args.list_targets:
        print(f"backend: {backend}")
        print("available targets:", " ".join(sorted(available_targets)) or "(none)")
        return 0
    to_ext = _normalize_to(args.to)
    if to_ext not in available_targets:
        print(
            f"error: target '{to_ext}' not supported by backend '{backend}'. "
            f"available: {' '.join(sorted(available_targets))}",
            file=sys.stderr,
        )
        return 2
    quality = max(1, min(100, args.quality))
    jobs = MAX_WORKERS
    if jobs == 0:
        jobs = os.cpu_count() or 1
    jobs = max(1, jobs)
    default_exts = [".webp", ".bmp", ".png", ".tiff", ".tif", ".jpeg", ".jpg", ".gif"]
    if args.ext:
        default_exts.extend(args.ext)
    exts = list(dict.fromkeys(e.lower() if e.startswith(".") else f".{e.lower()}" for e in default_exts))
    search_paths = args.paths or [Path.cwd()]
    files = collect_images(search_paths, exts, args.recursive)
    files = [f for f in files if f.suffix.lower() != to_ext or args.force]
    if not files:
        print("no images found")
        return 0
    if args.dry_run:
        for f in files:
            print(f)
        print(f"\n{len(files)} file(s) would be processed → {to_ext} (backend={backend})")
        return 0
    cwd = Path.cwd()
    size_before = gsz(cwd) if not args.paths else 0
    results: list[tuple[str, Optional[int], Optional[int]]] = []
    worker: Callable = lambda p: process_file(
        p, backend=backend, to_ext=to_ext, quality=quality, keep=args.keep, force=args.force
    )
    if jobs == 1:
        for f in files:
            res = worker(f)
            results.append(res)
            if args.verbose:
                print(res[0])
    else:
        py_ver = sys.version_info
        if py_ver >= (3, 14) and hasattr(concurrent.futures, "InterpreterPoolExecutor"):
            Executor = concurrent.futures.InterpreterPoolExecutor
        else:
            Executor = concurrent.futures.ProcessPoolExecutor
        with Executor(max_workers=jobs) as ex:
            futs = {ex.submit(worker, f): f for f in files}
            for fut in concurrent.futures.as_completed(futs):
                res = fut.result()
                results.append(res)
                if args.verbose:
                    print(res[0])
    ok = sum(1 for r in results if r[0].startswith("ok:"))
    err = sum(1 for r in results if r[0].startswith("error:"))
    skip = sum(1 for r in results if r[0].startswith("skip:"))
    total_saved = 0
    for msg, b, a in results:
        if b is not None and a is not None:
            total_saved += b - a
    if not args.verbose:
        for msg, _, _ in results:
            if msg.startswith("error:"):
                print(msg, file=sys.stderr)
    print(f"backend={backend}  to={to_ext}  processed={ok}  errors={err}  skipped={skip}")
    if total_saved:
        print(f"space change: {fsz(total_saved)}")
    if not args.paths:
        size_after = gsz(cwd)
        freed = size_before - size_after
        if freed:
            print(f"cwd space freed: {fsz(freed)}")
    return 1 if err else 0


if __name__ == "__main__":
    raise SystemExit(main())
