#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement imgtool, a Termux CLI that converts images between formats with Pillow or OpenCV, extracts GIF frames to JPEGs, inverts image colors in place, and renders HTML to PNG via WeasyPrint, with parallel workers and per-file logging.

## Goal
prog imgtool; subcommands to-jpg (alias jpg), to-png (png), gif-to-jpg (gif), invert, html-to-png (html). Inputs are files, directories, or (html-to-png only) inline HTML strings; default input is the current directory. Outputs are JPEG/PNG files written next to each source or into an output directory. Designed for Android/Termux with feature-detected optional dependencies. Exit codes: 0 success or nothing to do, 1 when any file failed, 2 when no subcommand was given, 130 on Ctrl-C.

## Interface
Feature flags (set by guarded imports): _HAS_PIL, _HAS_NUMPY, _HAS_CV2, _HAS_CAIROSVG, _HAS_WEASYPRINT, _HAS_PDF2IMAGE, _HAS_HEIF; when pillow_heif imports, register its HEIF opener so Pillow can read .heic/.avif.

Constants: DEFAULT_EXCLUDE_DIRS frozenset (.git, .hg, .svn, dist, build, __pycache__, .venv, venv, env, node_modules, .idea, .vscode); JPG_INPUT_EXTS (png, bmp, tiff, tif, webp, ico, jpeg, jpg, avif, aviff, heif, heic, ppm, pgm); PNG_INPUT_EXTS (jpg, jpeg, bmp, tif, tiff, webp, gif, ppm, pgm, svg, ico); INVERT_EXTS (jpg, jpeg, png, bmp, tiff, tif, webp, gif).

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir walk, skips symlinks and heavy dirs (VCS, caches, venvs, node_modules, build/dist/target, IDE dirs); slashed patterns delegate to Path.rglob; unreadable dirs yield nothing.
- setup_logging(verbose: bool = False) -> None: loguru stdout sink, DEBUG when verbose else INFO.
- find_files(roots: Sequence[Path], extensions: Optional[Iterable[str]] = None, recursive: bool = True, exclude_dirs: frozenset[str] = DEFAULT_EXCLUDE_DIRS) -> list[Path]: files pass through the extension filter, directories are walked recursively or one level, any path component in exclude_dirs is skipped, dedupe by resolved path, return sorted.
- dir_size(path: Path) -> int; human_size(n: int) -> str (signed, B through PB, two decimals).
- flatten_to_rgb(im: Image.Image, bg=(255, 255, 255)) -> Image.Image: RGBA/LA/P-with-transparency composited over the background color; other non-RGB modes converted; RGB returned unchanged.
- save_jpeg(src: Path, dst: Path, quality: int = 95, backend: str = "auto") -> None
- save_png(src: Path, dst: Path, backend: str = "auto", preserve_alpha: bool = False) -> None
- _run_parallel(worker, tasks: list, workers: int) -> list: serial when workers == 1, else ProcessPoolExecutor with as_completed, worker exceptions logged and skipped.
- cmd_to_jpg, cmd_to_png, cmd_gif_to_jpg, cmd_invert, cmd_html_to_png(args: argparse.Namespace) -> int
- build_parser() -> argparse.ArgumentParser; main(argv: Optional[Sequence[str]] = None) -> int

CLI: every conversion subcommand (to-jpg, to-png, gif-to-jpg, invert) shares: positional paths (nargs *), -r/--recursive (store_true, default True) with --no-recursive (store_false into recursive), -o/--output (None = alongside the source), --overwrite (store_true), -w/--workers (int, 0 = CPU count, 1 = sequential), -v/--verbose. to-jpg adds --ext (nargs *, default JPG_INPUT_EXTS), --quality (int, 95), --backend (auto|cv2|pil), --delete-source (store_true). to-png adds --ext (default PNG_INPUT_EXTS), --backend, --delete-source, --preserve-alpha (store_true). gif-to-jpg adds --quality (90), --dup-mean (float, 8.0), --dup-frac (float, 0.005), --keep-duplicates (store_false into drop_dupes, default True). invert adds --ext (default INVERT_EXTS) and --dry-run (store_true). html-to-png has its own parser: paths (nargs *, HTML files, directories, or inline HTML strings), -o/--output (default current directory), --method (cairosvg|pdf2image, default pdf2image), --width (int, None, cairosvg only), --dpi (int, 150), --scale (float, 2.0), -v/--verbose.

## Behavior & Invariants
Conversion backends: save_jpeg tries cv2 first when backend is auto or cv2 and cv2 is importable, reading unchanged; 4-channel images are alpha-composited over white before writing with the JPEG quality flag; a cv2 write failure falls through to Pillow unless backend was explicitly cv2, which raises IOError; without Pillow, JPEG output raises RuntimeError. save_png routes .svg input to cairosvg (RuntimeError when missing); otherwise the same cv2 path applies, flattening alpha onto white unless preserve_alpha; the Pillow path keeps alpha when preserve_alpha (unusual modes converted to RGBA) or flattens to RGB, then saves PNG.

Conversion commands (to-jpg, to-png): collect files via find_files with the command's extension set; empty set of matches warns and exits 0. Inputs already in the target format (.jpg/.jpeg for to-jpg, .png for to-png) are skipped. Destination is output_dir/stem.ext or same-directory suffix replacement; existing destinations are skipped unless --overwrite. When nothing remains, log Nothing to do and exit 0. Tasks run through the process pool; each worker converts and optionally deletes the source, reporting failures as (path, False, message) — including the case where the output was written but the source could not be deleted. Summary logs succeeded/failed counts; exit 0 only when nothing failed.

GIF extraction: requires Pillow and numpy (RuntimeError otherwise). Frames are rendered onto a white RGB canvas honoring GIF disposal methods: disposal 3 restores the previous canvas, disposal 2 resets to white, otherwise the canvas accumulates; non-animated images yield a single frame. Consecutive near-duplicate frames (same shape, mean absolute diff below --dup-mean, and fraction of pixels differing by more than 10 below --dup-frac) are dropped; --keep-duplicates is accepted but the dedup is unconditional (known issue). Unreadable files log an error and yield the frames collected so far. Output names: a single frame becomes stem.jpg, multiple frames stem_frameN.jpg with N zero-padded to the frame-count width; existing outputs are skipped per frame unless --overwrite; the GIF is never modified. A GIF counts as succeeded when frames were extracted, even if all frames were skipped as existing.

Invert: open each image, convert anything not RGB or L to RGB, apply point-wise 255 - value, and save in place (JPEG quality 95 optimize flags where applicable); --dry-run only logs would-invert lines; missing Pillow is a per-file failure.

HTML rendering: requires weasyprint (missing module exits 1 with an install hint). Inputs starting with an angle bracket after stripping leading whitespace are treated as inline HTML strings, directories contribute their sorted, non-recursive *.html files, everything else is a file path. Output name stem.png, with inline strings named inline.png, written to --output or the current directory; the stem of a string input that is not inline is its path stem. Rendering converts HTML to PDF bytes via WeasyPrint, then either rasterizes with cairosvg (output width and scale honored) or with pdf2image at the given DPI, vertically stacking multiple pages on a white canvas into one PNG; per-input failures are logged and counted.

main resolves no subcommand to help plus exit 2, normalizes workers <= 0 to the CPU count (minimum 1), configures logging, and maps Ctrl-C to exit 130.

## Constraints

- Stdlib: argparse, fnmatch, os, pathlib, sys, typing, concurrent.futures (imported in helpers).
- Third-party, feature-detected: Pillow (required for image work; its absence yields per-file RuntimeErrors), numpy (GIF frames), opencv-python cv2 (preferred JPEG/PNG backend), pillow-heif (HEIF/AVIF opener registration), cairosvg (SVG and cairosvg HTML path), weasyprint (HTML to PDF), pdf2image (PDF to images), loguru (logging, imported in helpers).
- Keep: process-pool conversion with per-task result tuples, white-background alpha flattening in both backends, GIF disposal-aware canvas rendering, and in-place invert semantics.

## Known Issues
- --keep-duplicates on gif-to-jpg is dead: the parsed drop_dupes flag is never passed to the workers, so near-duplicate frames are always dropped. Correct behavior: honor the flag by disabling deduplication when it is given.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
from typing import Iterable, Optional, Sequence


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
    from PIL import Image, UnidentifiedImageError  # type: ignore

    _HAS_PIL = True
except ImportError:  # pragma: no cover
    Image = None  # type: ignore
    UnidentifiedImageError = Exception  # type: ignore
    _HAS_PIL = False

try:
    import numpy as np  # type: ignore

    _HAS_NUMPY = True
except ImportError:  # pragma: no cover
    np = None  # type: ignore
    _HAS_NUMPY = False

try:
    import cv2  # type: ignore

    _HAS_CV2 = True
except ImportError:  # pragma: no cover
    cv2 = None  # type: ignore
    _HAS_CV2 = False

try:
    import pillow_heif  # type: ignore

    pillow_heif.register_heif_opener()
    _HAS_HEIF = True
except ImportError:  # pragma: no cover
    _HAS_HEIF = False

try:
    import cairosvg  # type: ignore

    _HAS_CAIROSVG = True
except ImportError:  # pragma: no cover
    cairosvg = None  # type: ignore
    _HAS_CAIROSVG = False

try:
    from weasyprint import HTML  # type: ignore

    _HAS_WEASYPRINT = True
except ImportError:  # pragma: no cover
    HTML = None  # type: ignore
    _HAS_WEASYPRINT = False

try:
    from pdf2image import convert_from_bytes  # type: ignore

    _HAS_PDF2IMAGE = True
except ImportError:  # pragma: no cover
    convert_from_bytes = None  # type: ignore
    _HAS_PDF2IMAGE = False


def setup_logging(verbose: bool = False) -> None:
    from loguru import logger

    logger.remove()
    logger.add(sys.stdout, level="DEBUG" if verbose else "INFO", format="{time:HH:mm:SS}  {level:<8}  {message}")


DEFAULT_EXCLUDE_DIRS: frozenset[str] = frozenset({
    ".git",
    ".hg",
    ".svn",
    "dist",
    "build",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    "node_modules",
    ".idea",
    ".vscode",
})

JPG_INPUT_EXTS: frozenset[str] = frozenset({
    ".png",
    ".bmp",
    ".tiff",
    ".tif",
    ".webp",
    ".ico",
    ".jpeg",
    ".jpg",
    ".avif",
    ".aviff",
    ".heif",
    ".heic",
    ".ppm",
    ".pgm",
})

PNG_INPUT_EXTS: frozenset[str] = frozenset({
    ".jpg",
    ".jpeg",
    ".bmp",
    ".tif",
    ".tiff",
    ".webp",
    ".gif",
    ".ppm",
    ".pgm",
    ".svg",
    ".ico",
})

INVERT_EXTS: frozenset[str] = frozenset({".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp", ".gif"})


def find_files(
    roots: Sequence[Path],
    extensions: Optional[Iterable[str]] = None,
    recursive: bool = True,
    exclude_dirs: frozenset[str] = DEFAULT_EXCLUDE_DIRS,
) -> list[Path]:
    from loguru import logger

    exts = {e.lower() for e in extensions} if extensions else None
    results: list[Path] = []
    seen: set[Path] = set()

    def _add(p: Path) -> None:
        try:
            rp = p.resolve()
        except OSError:
            return
        if rp in seen:
            return
        seen.add(rp)
        results.append(p)

    for root in roots:
        if root.is_file():
            if exts is None or root.suffix.lower() in exts:
                _add(root)
            continue
        if not root.is_dir():
            logger.warning("Not a file or directory: {}", root)
            continue

        iterator = rglob(root, "*") if recursive else root.iterdir()
        for f in iterator:
            try:
                if not f.is_file():
                    continue
            except OSError:
                continue
            if any(part in exclude_dirs for part in f.parts):
                continue
            if exts is not None and f.suffix.lower() not in exts:
                continue
            _add(f)

    results.sort()
    return results


def dir_size(path: Path) -> int:
    if path.is_file():
        try:
            return path.stat().st_size
        except OSError:
            return 0
    total = 0
    for p in rglob(path, "*"):
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError:
            continue
    return total


def human_size(n: int) -> str:
    sign = "-" if n < 0 else ""
    n = abs(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{sign}{n:.2f} {unit}"
        n /= 1024.0
    return f"{sign}{n:.2f} PB"


def _run_parallel(worker, tasks: list, workers: int) -> list:
    from concurrent.futures import ProcessPoolExecutor, as_completed
    from loguru import logger

    if not tasks:
        return []
    if workers == 1:
        return [worker(t) for t in tasks]

    results: list = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(worker, t) for t in tasks]
        for fut in as_completed(futures):
            try:
                results.append(fut.result())
            except Exception as exc:  # pragma: no cover
                logger.error("Worker raised: {}", exc)
    return results


def flatten_to_rgb(im: "Image.Image", bg=(255, 255, 255)) -> "Image.Image":
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        canvas = Image.new("RGB", im.size, bg)
        canvas.paste(im, mask=im.split()[-1])
        return canvas
    if im.mode != "RGB":
        return im.convert("RGB")
    return im


def save_jpeg(src: Path, dst: Path, quality: int = 95, backend: str = "auto") -> None:

    if backend in ("auto", "cv2") and _HAS_CV2:
        img = cv2.imread(str(src), cv2.IMREAD_UNCHANGED)
        if img is not None:
            if img.ndim == 3 and img.shape[2] == 4:
                b, g, r, a = cv2.split(img)
                alpha = a.astype("float") / 255.0
                bg = np.full(img.shape[:2], 255, dtype=np.uint8).astype("float")
                b = (b.astype("float") * alpha + bg * (1 - alpha)).astype("uint8")
                g = (g.astype("float") * alpha + bg * (1 - alpha)).astype("uint8")
                r = (r.astype("float") * alpha + bg * (1 - alpha)).astype("uint8")
                img = cv2.merge((b, g, r))
            ok = cv2.imwrite(str(dst), img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
            if ok:
                return
            if backend == "cv2":
                raise IOError(f"cv2 failed to write {dst}")

    if not _HAS_PIL:
        raise RuntimeError("Pillow is required for JPEG output")
    with Image.open(src) as im:
        im = flatten_to_rgb(im)
        im.save(dst, "JPEG", quality=quality, optimize=True)


def save_png(src: Path, dst: Path, backend: str = "auto", preserve_alpha: bool = False) -> None:

    if src.suffix.lower() == ".svg":
        if not _HAS_CAIROSVG:
            raise RuntimeError("cairosvg is required to render SVG files")
        cairosvg.svg2png(url=str(src), write_to=str(dst))
        return

    if backend in ("auto", "cv2") and _HAS_CV2:
        img = cv2.imread(str(src), cv2.IMREAD_UNCHANGED)
        if img is not None:
            if img.ndim == 3 and img.shape[2] == 4 and not preserve_alpha:
                b, g, r, a = cv2.split(img)
                alpha = a.astype("float") / 255.0
                bg = np.full(img.shape[:2], 255, dtype=np.uint8).astype("float")
                b = (b.astype("float") * alpha + bg * (1 - alpha)).astype("uint8")
                g = (g.astype("float") * alpha + bg * (1 - alpha)).astype("uint8")
                r = (r.astype("float") * alpha + bg * (1 - alpha)).astype("uint8")
                img = cv2.merge((b, g, r))
            if cv2.imwrite(str(dst), img):
                return
            if backend == "cv2":
                raise IOError(f"cv2 failed to write {dst}")

    if not _HAS_PIL:
        raise RuntimeError("Pillow is required for PNG output")
    with Image.open(src) as im:
        if not preserve_alpha:
            im = flatten_to_rgb(im)
        elif im.mode not in ("RGB", "RGBA", "L", "LA", "P"):
            im = im.convert("RGBA")
        im.save(dst, "PNG")


def _worker_jpg(task):
    src, dst, quality, backend, delete_source = task
    try:
        save_jpeg(src, dst, quality=quality, backend=backend)
    except Exception as exc:
        return (str(src), False, f"{src.name} -> {dst.name}: {exc}")
    if delete_source:
        try:
            src.unlink()
        except OSError as exc:
            return (str(src), False, f"wrote {dst.name} but could not delete {src.name}: {exc}")
    return (str(src), True, f"{src.name} -> {dst.name}")


def _worker_png(task):
    src, dst, backend, delete_source, preserve_alpha = task
    try:
        save_png(src, dst, backend=backend, preserve_alpha=preserve_alpha)
    except Exception as exc:
        return (str(src), False, f"{src.name} -> {dst.name}: {exc}")
    if delete_source:
        try:
            src.unlink()
        except OSError as exc:
            return (str(src), False, f"wrote {dst.name} but could not delete {src.name}: {exc}")
    return (str(src), True, f"{src.name} -> {dst.name}")


def _worker_invert(task):
    src, dry_run = task
    if dry_run:
        return (str(src), True, f"[DRY RUN] would invert {src}")
    if not _HAS_PIL:
        return (str(src), False, "Pillow is required for invert")
    try:
        with Image.open(src) as im:
            if im.mode not in ("RGB", "L"):
                im = im.convert("RGB")
            out = im.point(lambda p: 255 - p)
            out.save(src, quality=95, optimize=True)
        return (str(src), True, f"inverted {src}")
    except Exception as exc:
        return (str(src), False, f"failed {src}: {exc}")


def _extract_gif_frames(path: Path, dup_mean: float, dup_frac: float) -> list["np.ndarray"]:
    from loguru import logger

    if not (_HAS_PIL and _HAS_NUMPY):
        raise RuntimeError("Pillow + numpy are required for GIF extraction")

    def is_dup(a, b) -> bool:
        if a.shape != b.shape:
            return False
        diff = np.abs(a.astype(np.int16) - b.astype(np.int16))
        return diff.mean() < dup_mean and (diff > 10).any(axis=-1).mean() < dup_frac

    frames: list = []
    try:
        with Image.open(path) as img:
            if not hasattr(img, "n_frames"):
                canvas = Image.new("RGB", img.size, (255, 255, 255))
                if img.mode in ("RGBA", "P"):
                    rgba = img.convert("RGBA")
                    canvas.paste(rgba, mask=rgba.split()[3])
                else:
                    canvas.paste(img.convert("RGB"))
                frames.append(np.asarray(canvas))
                return frames

            canvas = Image.new("RGB", img.size, (255, 255, 255))
            prev = None
            for idx in range(img.n_frames):
                img.seek(idx)
                disposal = img.info.get("disposal", 0)
                if disposal == 3 and prev is not None:
                    canvas = prev.copy()
                elif disposal == 2:
                    canvas = Image.new("RGB", img.size, (255, 255, 255))
                prev = canvas.copy()
                rgba = img.convert("RGBA")
                canvas.paste(rgba, mask=rgba.split()[3])
                arr = np.asarray(canvas.convert("RGB"))
                if frames and is_dup(frames[-1], arr):
                    logger.debug("  skipping near-duplicate frame {} in {}", idx, path.name)
                    continue
                frames.append(arr)
    except (UnidentifiedImageError, OSError) as exc:
        logger.error("Cannot open {}: {}", path, exc)
    return frames


def _worker_gif(task):
    from loguru import logger

    src, quality, dup_mean, dup_frac, overwrite = task
    try:
        frames = _extract_gif_frames(src, dup_mean, dup_frac)
    except Exception as exc:
        return (str(src), False, f"{src.name}: {exc}")
    if not frames:
        return (str(src), False, f"no usable frames in {src}")

    stem = src.stem
    parent = src.parent
    pad = len(str(len(frames)))
    written = 0
    for idx, arr in enumerate(frames):
        if len(frames) == 1:
            dst = parent / f"{stem}.jpg"
        else:
            dst = parent / f"{stem}_frame{idx:0{pad}d}.jpg"
        if dst.exists() and not overwrite:
            continue
        try:
            im = Image.fromarray(arr, mode="RGB")
            im.save(dst, format="JPEG", quality=quality, optimize=True)
            written += 1
        except OSError as exc:
            logger.error("Failed to save {}: {}", dst, exc)
    return (str(src), True, f"{src.name}: {written} frame(s) -> JPG")


def cmd_to_jpg(args: argparse.Namespace) -> int:
    from loguru import logger

    paths = [Path(p) for p in args.paths] if args.paths else [Path.cwd()]
    exts = {e.lower() for e in args.ext} if args.ext else set(JPG_INPUT_EXTS)

    files = find_files(paths, exts, recursive=args.recursive)
    if not files:
        logger.warning("No matching input files found.")
        return 0

    out_dir = Path(args.output) if args.output else None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)

    tasks = []
    for src in files:
        if src.suffix.lower() in (".jpg", ".jpeg"):
            continue
        dst = (out_dir / (src.stem + ".jpg")) if out_dir else src.with_suffix(".jpg")
        if dst.exists() and not args.overwrite:
            logger.debug("skip (exists): {}", dst)
            continue
        tasks.append((src, dst, args.quality, args.backend, args.delete_source))

    if not tasks:
        logger.info("Nothing to do.")
        return 0

    logger.info("Converting {} file(s) to JPEG ({} worker(s))…", len(tasks), args.workers)
    results = _run_parallel(_worker_jpg, tasks, args.workers)

    ok = sum(1 for _, s, _ in results if s)
    fail = len(results) - ok
    logger.info("Done. {} succeeded, {} failed.", ok, fail)
    return 0 if fail == 0 else 1


def cmd_to_png(args: argparse.Namespace) -> int:
    from loguru import logger

    paths = [Path(p) for p in args.paths] if args.paths else [Path.cwd()]
    exts = {e.lower() for e in args.ext} if args.ext else set(PNG_INPUT_EXTS)

    files = find_files(paths, exts, recursive=args.recursive)
    if not files:
        logger.warning("No matching input files found.")
        return 0

    out_dir = Path(args.output) if args.output else None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)

    tasks = []
    for src in files:
        if src.suffix.lower() == ".png":
            continue
        dst = (out_dir / (src.stem + ".png")) if out_dir else src.with_suffix(".png")
        if dst.exists() and not args.overwrite:
            logger.debug("skip (exists): {}", dst)
            continue
        tasks.append((src, dst, args.backend, args.delete_source, args.preserve_alpha))

    if not tasks:
        logger.info("Nothing to do.")
        return 0

    logger.info("Converting {} file(s) to PNG ({} worker(s))…", len(tasks), args.workers)
    results = _run_parallel(_worker_png, tasks, args.workers)

    ok = sum(1 for _, s, _ in results if s)
    fail = len(results) - ok
    logger.info("Done. {} succeeded, {} failed.", ok, fail)
    return 0 if fail == 0 else 1


def cmd_gif_to_jpg(args: argparse.Namespace) -> int:
    from loguru import logger

    paths = [Path(p) for p in args.paths] if args.paths else [Path.cwd()]
    files = find_files(paths, {".gif"}, recursive=args.recursive)
    if not files:
        logger.info("No GIF files found.")
        return 0

    logger.info("Found {} GIF file(s). Converting…", len(files))
    tasks = [(f, args.quality, args.dup_mean, args.dup_frac, args.overwrite) for f in files]
    results = _run_parallel(_worker_gif, tasks, args.workers)

    ok = sum(1 for _, s, _ in results if s)
    fail = len(results) - ok
    logger.info("Done. {} GIF(s) processed, {} failed.", ok, fail)
    return 0 if fail == 0 else 1


def cmd_invert(args: argparse.Namespace) -> int:
    from loguru import logger

    paths = [Path(p) for p in args.paths] if args.paths else [Path.cwd()]
    exts = {e.lower() for e in args.ext} if args.ext else set(INVERT_EXTS)

    files = find_files(paths, exts, recursive=args.recursive)
    if not files:
        logger.warning("No image files found to invert.")
        return 0

    logger.info(
        "Inverting {} file(s) ({} worker(s)){}…", len(files), args.workers, " [DRY RUN]" if args.dry_run else ""
    )
    tasks = [(f, args.dry_run) for f in files]
    results = _run_parallel(_worker_invert, tasks, args.workers)

    ok = sum(1 for _, s, _ in results if s)
    fail = len(results) - ok
    logger.info("Done. {} succeeded, {} failed.", ok, fail)
    return 0 if fail == 0 else 1


def _html_to_png(src: str, dst: Path, method: str, width: Optional[int], dpi: int, scale: float) -> None:
    if not _HAS_WEASYPRINT:
        raise RuntimeError("weasyprint is required for HTML rendering")

    if src.lstrip().startswith("<"):
        html = HTML(string=src)
    else:
        html = HTML(filename=src)

    pdf_bytes = html.write_pdf()

    if method == "cairosvg":
        if not _HAS_CAIROSVG:
            raise RuntimeError("cairosvg is required for method='cairosvg'")
        cairosvg.svg2png(bytestring=pdf_bytes, write_to=str(dst), output_width=width, scale=scale)
    elif method == "pdf2image":
        if not _HAS_PDF2IMAGE:
            raise RuntimeError("pdf2image is required for method='pdf2image'")
        pages = convert_from_bytes(pdf_bytes, dpi=dpi)
        if len(pages) > 1:
            total_h = sum(p.height for p in pages)
            max_w = max(p.width for p in pages)
            canvas = Image.new("RGB", (max_w, total_h), (255, 255, 255))
            y = 0
            for page in pages:
                canvas.paste(page, (0, y))
                y += page.height
            canvas.save(dst, "PNG")
        else:
            pages[0].save(dst, "PNG")
    else:
        raise ValueError(f"Unknown HTML render method: {method}")


def cmd_html_to_png(args: argparse.Namespace) -> int:
    from loguru import logger

    if not _HAS_WEASYPRINT:
        logger.error("weasyprint is required for html-to-png (pip install weasyprint)")
        return 1

    paths = [Path(p) for p in args.paths] if args.paths else [Path.cwd()]
    out_dir = Path(args.output) if args.output else None

    inputs: list[str] = []
    for p in paths:
        if isinstance(p, Path) and p.is_dir():
            for f in sorted(p.glob("*.html")):
                inputs.append(str(f))
        elif isinstance(p, Path) and p.is_file():
            inputs.append(str(p))
        else:
            inputs.append(str(p))

    if not inputs:
        logger.warning("No HTML inputs found.")
        return 0

    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)

    ok = fail = 0
    for src in inputs:
        if src.startswith("<"):
            stem = "inline"
        else:
            stem = Path(src).stem
        dst = (out_dir / f"{stem}.png") if out_dir else Path(f"{stem}.png")
        try:
            _html_to_png(src, dst, args.method, args.width, args.dpi, args.scale)
            logger.info("PNG saved to: {}", dst)
            ok += 1
        except Exception as exc:
            logger.error("Failed to render {}: {}", src, exc)
            fail += 1

    logger.info("Done. {} succeeded, {} failed.", ok, fail)
    return 0 if fail == 0 else 1


def _add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("paths", nargs="*", help="Files or directories (default: current directory).")
    p.add_argument(
        "-r", "--recursive", action="store_true", default=True, help="Recurse into subdirectories (default)."
    )
    p.add_argument("--no-recursive", dest="recursive", action="store_false", help="Do not recurse into subdirectories.")
    p.add_argument("-o", "--output", default=None, help="Output directory (default: alongside the source).")
    p.add_argument("--overwrite", action="store_true", help="Overwrite existing output files.")
    p.add_argument("-w", "--workers", type=int, default=0, help="Worker processes (0 = CPU count, 1 = sequential).")
    p.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="imgtool",
        description="Unified image & HTML conversion toolkit.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  imgtool to-jpg photos/ --delete-source\n"
            "  imgtool to-jpg avif_images --output jpg_images --ext .avif .aviff\n"
            "  imgtool to-png svg_dir --ext .svg\n"
            "  imgtool gif-to-jpg anim/\n"
            "  imgtool invert ./pics --dry-run -w 4\n"
            "  imgtool html-to-png page.html --method pdf2image --dpi 200\n"
        ),
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging.")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("to-jpg", aliases=["jpg"], help="Convert images to JPEG.")
    _add_common(p)
    p.add_argument("--ext", nargs="*", default=None, help="Input extensions (default: common raster + avif/heif).")
    p.add_argument("--quality", type=int, default=95, help="JPEG quality 1-100 (default: 95).")
    p.add_argument("--backend", choices=("auto", "cv2", "pil"), default="auto", help="Image backend (default: auto).")
    p.add_argument("--delete-source", action="store_true", help="Delete the source file after a successful conversion.")
    p.set_defaults(func=cmd_to_jpg)

    p = sub.add_parser("to-png", aliases=["png"], help="Convert images to PNG.")
    _add_common(p)
    p.add_argument("--ext", nargs="*", default=None, help="Input extensions (default: common raster + svg).")
    p.add_argument("--backend", choices=("auto", "cv2", "pil"), default="auto", help="Image backend (default: auto).")
    p.add_argument("--delete-source", action="store_true", help="Delete the source file after a successful conversion.")
    p.add_argument("--preserve-alpha", action="store_true", help="Keep alpha channel instead of flattening onto white.")
    p.set_defaults(func=cmd_to_png)

    p = sub.add_parser("gif-to-jpg", aliases=["gif"], help="Extract GIF frames as JPEGs.")
    _add_common(p)
    p.add_argument("--quality", type=int, default=90, help="JPEG quality (default: 90).")
    p.add_argument("--dup-mean", type=float, default=8.0, help="Mean-diff threshold for dup detection (default: 8.0).")
    p.add_argument(
        "--dup-frac",
        type=float,
        default=0.005,
        help="Fraction of large-diff pixels for dup detection (default: 0.005).",
    )
    p.add_argument(
        "--keep-duplicates",
        dest="drop_dupes",
        action="store_false",
        default=True,
        help="Keep near-duplicate frames (disable deduplication).",
    )
    p.set_defaults(func=cmd_gif_to_jpg)

    p = sub.add_parser("invert", help="Invert image colours (negative) in place.")
    _add_common(p)
    p.add_argument("--ext", nargs="*", default=None, help="Extensions to process (default: common image types).")
    p.add_argument("--dry-run", action="store_true", help="Show what would be processed without modifying files.")
    p.set_defaults(func=cmd_invert)

    p = sub.add_parser("html-to-png", aliases=["html"], help="Render HTML (file, dir, or inline string) to PNG.")
    p.add_argument("paths", nargs="*", help="HTML files, directories, or inline HTML strings.")
    p.add_argument("-o", "--output", default=None, help="Output directory (default: current directory).")
    p.add_argument(
        "--method",
        choices=("cairosvg", "pdf2image"),
        default="pdf2image",
        help="Rendering pipeline (default: pdf2image).",
    )
    p.add_argument("--width", type=int, default=None, help="Output width in pixels (cairosvg method only).")
    p.add_argument("--dpi", type=int, default=150, help="Rendering DPI for pdf2image (default: 150).")
    p.add_argument("--scale", type=float, default=2.0, help="cairosvg scale factor (default: 2.0).")
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(func=cmd_html_to_png)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    from loguru import logger

    parser = build_parser()
    args = parser.parse_args(argv)

    if not getattr(args, "command", None):
        parser.print_help()
        return 2

    if hasattr(args, "workers") and (args.workers is None or args.workers <= 0):
        try:
            args.workers = os.cpu_count() or 1
        except Exception:  # pragma: no cover
            args.workers = 1

    setup_logging(getattr(args, "verbose", False))
    try:
        return args.func(args)
    except KeyboardInterrupt:  # pragma: no cover
        logger.warning("Interrupted.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
