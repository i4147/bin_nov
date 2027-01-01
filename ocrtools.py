#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement ocr_toolkit.py, a Termux CLI that unifies six OCR workflows (enhance, prepare, grid-variants, grid-search, ocr, translate) behind one argparse front end.

## Goal

A single-file command-line toolkit for Android/Termux that finds images (or text files, for translation), runs Tesseract OCR or image pre-processing on them, and writes results next to the inputs or into an output directory. Typical use: OCR-ing scans/photos on-device, binarising them for better recognition, and sweeping oem/psm/dpi parameter grids to find the best Tesseract config. All heavy lifting happens through third-party libraries; the module only orchestrates.

## Interface

File name: ocr_toolkit.py. Shebang `#!/data/data/com.termux/files/usr/bin/env python`, then `from __future__ import annotations`.

CLI contract (prog `ocr_toolkit.py`, subcommand required):

- `enhance [paths...]` — flags: `--backend {auto,cv,skimage}` default auto; `--variants {auto,pil,cv,both}` default auto; `--workers INT` default None. Positionals are image files or directories (default cwd), non-recursive.
- `prepare [paths...]` — `-r/--recursive` store_true; `-v/--verbose` store_true; `--backend {auto,cv,pillow}` default auto; `--workers INT` default DEFAULT_PREPARE_WORKERS (8).
- `grid-variants IMAGE` — `-o/--out PATH` default `ocr_output`; `--psm INT...` default list(DEFAULT_GRID_VARIANTS_PSM) = [3, 4, 6, 11]; `--oem INT...` default [1, 3]; `--dpi INT...` default [150, 300].
- `grid-search [paths...]` — `-o/--out PATH` default `ocr_results`; `--oem INT...` default [0, 1, 2, 3]; `--psm INT...` default [3, 4, 6, 11, 12, 13]; `--lang` default `eng`.
- `ocr [paths...]` — `-l/--lang STR` default None; `-w/--workers INT` default None; `-j/--json PATH` default None; `-s/--silent` store_true; `-r/--recursive` store_true.
- `translate INPUT_PATH` — `--lang` default `auto`; `--chunk-size INT` default DEFAULT_TRANSLATE_CHUNK (32768).

Exit codes: 0 success (also 0 when enhance/grid-search find no images, printing a message); 1 on AppError, on prepare/ocr failures, or when ocr finds no images; 130 on KeyboardInterrupt (prints `interrupted` to stderr). AppError prints `error: <msg>` to stderr from main.

Public API: `AppError(RuntimeError)`; `IMAGE_EXTENSIONS` = {.png, .jpg, .jpeg, .tiff, .tif, .bmp, .gif, .webp}; `TEXT_EXTENSIONS` = {.txt, .md, .csv, .json, .py}; `PHOTO_EXTENSIONS` = {.jpg, .jpeg, .png}; `DEFAULT_PREPARE_WORKERS = 8`; `DEFAULT_TRANSLATE_CHUNK = 32768`; the DEFAULT_GRID_* lists above. Functions (keep these signatures): `rglob(root, pattern='*', skip_dirs=None)`; `find_images(paths, *, recursive=False, extensions=IMAGE_EXTENSIONS) -> list[Path]`; `main(argv=None) -> int`. Internal helpers `_fmt_size`, `_dir_size`, `_pmap`, `_pick_backend`, `_require_tesseract`, `_write_csv`, plus per-command `cmd_*` functions taking an argparse.Namespace and returning int.

## Behavior & Invariants

- Capability probes at import time set HAS_CV2, HAS_NUMPY, HAS_PIL, HAS_SKIMAGE, HAS_TESS, HAS_LOGURU; every missing library degrades to None plus the flag. Without loguru, a fallback logger prints [DEBUG]/[INFO] to stdout and [WARN]/[ERROR] to stderr, with no-op `remove()`/`add()`. langdetect and deep_translator are imported lazily inside their helpers.
- `rglob` is an os.scandir-based recursive matcher: skips symlinks entirely (never follows), skips directories whose name is in the skip set (.git, __pycache__, node_modules, venvs, caches, build/dist/target, IDE dirs), silently returns nothing when a directory cannot be scanned; patterns containing a slash delegate to Path.rglob.
- `find_images` accepts files and directories, matches case-insensitive suffixes against the extension set, de-duplicates paths (first occurrence wins, order of input preserved until the final `sorted()`), and scans directories one level (glob) or recursively (rglob).
- `_pmap(fn, items, workers)`: multiprocessing.Pool; empty items return []; worker count is `workers or cpu_count() or 1` clamped to len(items); runs sequentially when the clamp yields 1 or there is a single item.
- enhance: backend auto resolves cv, then skimage, then pillow; pillow cannot perform this operation, so an explicit `--backend pillow` (or auto resolving to it) must fail with a clear AppError. Each image gets a grayscaled, Gaussian-blurred, unsharp-masked, adaptive-thresholded copy written as `<stem><suffix>` beside the original (suffix `_enhanced_pil` or `_enhanced_cv` depending on the variants choice; auto means `_enhanced_pil` for one file, both suffixes for many). Unreadable images log an error and count as failure without aborting the batch. At the end print `space saved: <x>` where x is the cwd total size before minus after, human-formatted (B/KB/MB/GB/TB, one decimal).
- prepare: in-place cleaning — OpenCV backend: grayscale, Gaussian blur, adaptive threshold, fastNlMeans denoise, overwrite the file; Pillow backend: convert to L, contrast x2.0, sharpness x2.0, GaussianBlur 0.5, threshold at 128, overwrite. `-v` reconfigures loguru to DEBUG on stderr when loguru is present. Prints a found-count, then a summary block (success/failed/total) and exits 1 if any file failed; missing images print the supported-extension list and exit 1.
- grid-variants: needs cv2 + numpy + pytesseract (else AppError). Produces five PIL variants from the input: original, grayscale, rescaled (2x, cubic), deskewed (minAreaRect angle, normalized to [-45, 45) convention), rotated_90. For each variant x each (psm, oem, dpi) triple of the Cartesian product, run `pytesseract.image_to_string` with config `--psm P --oem O -c user_defined_dpi=D` and write `<tag>.txt` plus `<tag>.json` (json holding image_variant, source_file, and the tesseract params and text) under `<out>/<variant>/`; finish by writing `<out>/index.json`, a list of {variant, psm, oem, dpi, text_file} entries, and print the run count.
- grid-search: needs cv2 + pytesseract. Preprocesses each image (grayscale, fastNlMeansDenoising h=15, adaptive threshold block 31, deskew via minAreaRect of nonzero pixels; unreadable image prints a failure line and is skipped). For each (oem, psm) pair run OCR with `--oem O --psm P -l LANG`, time it, catch tesseract exceptions into the error field, write `<stem>__oemO_psmP.txt` into out dir, and collect rows {image, config, oem, psm, duration_sec, error, text}. Write `ocr_summary.csv` via csv.DictWriter (fieldnames from the first row; empty rows means no CSV).
- ocr: single image — grayscale via cv2 when available, else Pillow L; writes text to `<stem>.txt` beside the image, warns when no text detected; return 1 on any failure. Multiple images — parallel via `_pmap`, each result dict {file, success, char_count, line_count, error, preview (first 200 chars)}; per-file lines unless `--silent`; a summary block; `--json` writes a report {timestamp (ISO), total_files, successful, failed, results} with ensure_ascii=False; exit 1 if any failure or if no images found.
- translate: text-extension input is read as UTF-8; photo-extension input is OCR-ed after Pillow pre-processing (L, contrast 2.0, binarize threshold 160, median filter 3) and the OCR text is saved as `<stem>_ocr.txt`; other extensions raise AppError. Language `auto` uses langdetect (seed fixed to 0, first 500 chars, `unknown` on empty/error). Text is translated to English with deep_translator.GoogleTranslator in fixed-size character chunks and the pieces joined. Output file: `<stem>_eng.txt` for photos, `<stem>_eng<ext>` for text files.

## Constraints

Stdlib: argparse, csv, datetime, fnmatch, itertools, json, os, pathlib, sys, time, typing, multiprocessing (lazy). Third parties, all optional-at-import as described: opencv-python (cv2), numpy, Pillow, scikit-image (color/filters/io, threshold_local, img_as_ubyte), pytesseract, loguru, langdetect, deep_translator. Keep the scandir-based rglob with its skip table, the multiprocessing.Pool batching in `_pmap`, and the lazy imports of langdetect/deep_translator. Shebang and `from __future__ import annotations` required; guard CLI entry with `if __name__ == "__main__": raise SystemExit(main())`.

## Known Issues

The shared auto backend resolver can return `skimage`; prepare maps any non-cv backend to the Pillow worker, so `prepare --backend auto` with cv2 absent but scikit-image present would silently use Pillow. Intended behavior: prepare's auto resolution must consider only cv and pillow. Similarly, enhance must reject a pillow resolution with an explicit error instead of failing mid-batch.
"""

from __future__ import annotations
import argparse
import csv
from datetime import datetime
from fnmatch import fnmatchcase
from itertools import product
import json
import os
from pathlib import Path
import sys
import time
from typing import Any, Callable, Iterable, Sequence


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

    HAS_CV2 = True
except ImportError:
    cv2 = None  # type: ignore[assignment]
    HAS_CV2 = False

try:
    import numpy as np

    HAS_NUMPY = True
except ImportError:
    np = None  # type: ignore[assignment]
    HAS_NUMPY = False

try:
    from PIL import Image, ImageEnhance, ImageFilter

    HAS_PIL = True
except ImportError:
    Image = None  # type: ignore[assignment]
    HAS_PIL = False

try:
    from skimage import (
        color as skcolor,
        filters as skfilters,
        io as skiio,
    )
    from skimage.filters import threshold_local
    from skimage.util import img_as_ubyte

    HAS_SKIMAGE = True
except ImportError:
    HAS_SKIMAGE = False

try:
    import pytesseract

    HAS_TESS = True
except ImportError:
    pytesseract = None  # type: ignore[assignment]
    HAS_TESS = False

try:
    from loguru import logger

    HAS_LOGURU = True
except ImportError:
    HAS_LOGURU = False

    class _FallbackLogger:
        def debug(self, m: Any, *a: Any, **k: Any) -> None:
            print(f"[DEBUG] {m}")

        def info(self, m: Any, *a: Any, **k: Any) -> None:
            print(f"[INFO] {m}")

        def warning(self, m: Any, *a: Any, **k: Any) -> None:
            print(f"[WARN] {m}", file=sys.stderr)

        def error(self, m: Any, *a: Any, **k: Any) -> None:
            print(f"[ERROR] {m}", file=sys.stderr)

        def remove(self) -> None:
            pass

        def add(self, *a: Any, **k: Any) -> None:
            pass

    logger = _FallbackLogger()  # type: ignore[assignment]

IMAGE_EXTENSIONS: set[str] = {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp", ".gif", ".webp"}
TEXT_EXTENSIONS: set[str] = {".txt", ".md", ".csv", ".json", ".py"}
PHOTO_EXTENSIONS: set[str] = {".jpg", ".jpeg", ".png"}

DEFAULT_PREPARE_WORKERS = 8
DEFAULT_GRID_VARIANTS_PSM = [3, 4, 6, 11]
DEFAULT_GRID_VARIANTS_OEM = [1, 3]
DEFAULT_GRID_VARIANTS_DPI = [150, 300]
DEFAULT_GRID_SEARCH_OEM = [0, 1, 2, 3]
DEFAULT_GRID_SEARCH_PSM = [3, 4, 6, 11, 12, 13]
DEFAULT_TRANSLATE_CHUNK = 32768


class AppError(RuntimeError):
    pass


def _fmt_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"


def _dir_size(p: Path) -> int:
    return sum(f.stat().st_size for f in rglob(p, "*") if f.is_file())


def _pmap(fn: Callable[[Any], Any], items: Sequence[Any], workers: int | None = None) -> list[Any]:
    from multiprocessing import Pool, cpu_count

    items = list(items)
    if not items:
        return []
    desired = workers or cpu_count() or 1
    n = max(1, min(desired, len(items)))
    if n <= 1 or len(items) == 1:
        return [fn(i) for i in items]
    with Pool(processes=n) as pool:
        return pool.map(fn, items)


def find_images(
    paths: Iterable[Path], *, recursive: bool = False, extensions: set[str] = IMAGE_EXTENSIONS
) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            if p.suffix.lower() in extensions and p not in seen:
                seen.add(p)
                out.append(p)
        elif p.is_dir():
            it = rglob(p, "*") if recursive else p.glob("*")
            for f in it:
                if f.is_file() and f.suffix.lower() in extensions and f not in seen:
                    seen.add(f)
                    out.append(f)
    return sorted(out)


def _pick_backend(pref: str) -> str:
    if pref == "auto":
        if HAS_CV2:
            return "cv"
        if HAS_SKIMAGE:
            return "skimage"
        if HAS_PIL:
            return "pillow"
        raise AppError("no image backend available (need OpenCV, scikit-image or Pillow)")
    if pref == "cv" and not HAS_CV2:
        raise AppError("OpenCV is not installed")
    if pref == "skimage" and not HAS_SKIMAGE:
        raise AppError("scikit-image is not installed")
    if pref == "pillow" and not HAS_PIL:
        raise AppError("Pillow is not installed")
    return pref


def _require_tesseract() -> None:
    if not HAS_TESS:
        raise AppError("pytesseract is required for this command")


def _write_csv(rows: list[dict[str, Any]], path: Path) -> None:
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def _enhance_cv(path: Path, suffix: str) -> bool:
    img = cv2.imread(str(path))
    if img is None:
        logger.error(f"could not read image: {path}")
        return False
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    g = cv2.GaussianBlur(gray, (5, 5), 0)
    h = cv2.GaussianBlur(g, (0, 0), 3)
    i = cv2.addWeighted(g, 1.5, h, -0.5, 0)
    j = cv2.adaptiveThreshold(i, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2)
    out = path.with_stem(path.stem + suffix)
    cv2.imwrite(str(out), j)
    return True


def _enhance_skimage(path: Path, suffix: str) -> bool:
    try:
        arr = skiio.imread(str(path))
    except Exception as e:
        logger.error(f"could not read image {path}: {e}")
        return False
    f = skcolor.rgb2gray(arr) if arr.ndim == 3 else arr
    g = skfilters.gaussian(f, sigma=5 / 3)
    h = skfilters.gaussian(g, sigma=1.0)
    i = np.clip(1.5 * g - 0.5 * h, 0, 1)
    j = i > threshold_local(i, 11, "gaussian")
    n = img_as_ubyte(j)
    out = path.with_stem(path.stem + suffix)
    skiio.imsave(str(out), n)
    return True


def _enhance_one(path: Path, backend: str, suffix: str) -> bool:
    if backend == "cv":
        return _enhance_cv(path, suffix)
    if backend == "skimage":
        return _enhance_skimage(path, suffix)
    raise AppError(f"unsupported backend for enhance: {backend}")


def cmd_enhance(args: argparse.Namespace) -> int:
    backend = _pick_backend(args.backend)
    inputs = args.paths if args.paths else [Path.cwd()]
    files = find_images(inputs, recursive=False)
    if not files:
        print("no image files found to process")
        return 0

    variants = args.variants
    if variants == "auto":
        variants = "pil" if len(files) == 1 else "both"

    before = _dir_size(Path.cwd())

    def work(f: Path) -> bool:
        ok = True
        if variants in ("pil", "both"):
            ok &= _enhance_one(f, backend, "_enhanced_pil")
        if variants in ("cv", "both"):
            ok &= _enhance_one(f, backend, "_enhanced_cv")
        return ok

    _pmap(work, files, args.workers)
    after = _dir_size(Path.cwd())
    print(f"space saved: {_fmt_size(before - after)}")
    return 0


def _prepare_cv(path: Path) -> bool:
    try:
        img = cv2.imread(str(path))
        if img is None:
            logger.error(f"failed to read image: {path}")
            return False
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        g = cv2.GaussianBlur(gray, (5, 5), 0)
        y = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2)
        z = cv2.fastNlMeansDenoising(y, None, 10, 7, 21)
        cv2.imwrite(str(path), z)
        return True
    except Exception as e:
        logger.error(f"error processing {path}: {e}")
        return False


def _prepare_pillow(path: Path) -> bool:
    try:
        with Image.open(path) as img:
            if img.mode != "L":
                img = img.convert("L")
            img = ImageEnhance.Contrast(img).enhance(2.0)
            img = ImageEnhance.Sharpness(img).enhance(2.0)
            img = img.filter(ImageFilter.GaussianBlur(radius=0.5))
            img = img.point(lambda p: 255 if p > 128 else 0)
            img.save(str(path))
        return True
    except Exception as e:
        logger.error(f"error processing {path}: {e}")
        return False


def cmd_prepare(args: argparse.Namespace) -> int:
    if args.verbose and HAS_LOGURU:
        logger.remove()
        logger.add(sys.stderr, level="DEBUG")

    backend = _pick_backend(args.backend)
    inputs = args.paths if args.paths else [Path.cwd()]
    if not args.paths:
        print(f"no input specified, processing current directory: {Path.cwd()}")

    files = find_images(inputs, recursive=args.recursive)
    if not files:
        logger.error("no supported image files found")
        print(f"supported extensions: {', '.join(sorted(IMAGE_EXTENSIONS))}")
        return 1

    print(f"found {len(files)} image(s) to process")
    worker = _prepare_cv if backend == "cv" else _prepare_pillow
    results = _pmap(worker, files, args.workers)
    ok = sum(1 for r in results if r)
    fail = len(results) - ok
    print("=" * 40)
    print("processing complete:")
    print(f"  ✓ success: {ok}")
    print(f"  ✗ failed:  {fail}")
    print(f"  total:     {len(results)}")
    return 0 if fail == 0 else 1


def _resize_scale(bgr: "np.ndarray", scale: float) -> "np.ndarray":
    h, w = bgr.shape[:2]
    return cv2.resize(bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC)


def _rotate_center(bgr: "np.ndarray", angle: float) -> "np.ndarray":
    h, w = bgr.shape[:2]
    m = cv2.getRotationMatrix2D((w // 2, h // 2), angle, 1.0)
    return cv2.warpAffine(bgr, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def _deskew_min_area_rect(bgr: "np.ndarray") -> "np.ndarray":
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    coords = np.column_stack(np.where(gray > 0))
    if coords.size == 0:
        return bgr
    angle = cv2.minAreaRect(coords.astype(np.float32))[-1]
    angle = -(90 + angle) if angle < -45 else -angle
    return _rotate_center(bgr, angle)


def cmd_grid_variants(args: argparse.Namespace) -> int:
    if not (HAS_CV2 and HAS_NUMPY):
        raise AppError("grid-variants requires OpenCV + numpy")
    _require_tesseract()

    fname: Path = args.image
    if not fname.is_file():
        raise AppError(f"not a file: {fname}")

    out_root: Path = args.out
    out_root.mkdir(parents=True, exist_ok=True)

    pil_img = Image.open(fname).convert("RGB")
    bgr = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

    variants: dict[str, "Image.Image"] = {
        "original": pil_img,
        "grayscale": Image.fromarray(gray),
        "rescaled": Image.fromarray(cv2.cvtColor(_resize_scale(bgr, 2.0), cv2.COLOR_BGR2RGB)),
        "deskewed": Image.fromarray(cv2.cvtColor(_deskew_min_area_rect(bgr), cv2.COLOR_BGR2RGB)),
        "rotated_90": Image.fromarray(cv2.cvtColor(_rotate_center(bgr, 90), cv2.COLOR_BGR2RGB)),
    }

    index: list[dict[str, Any]] = []
    for name, img in variants.items():
        d = out_root / name
        d.mkdir(exist_ok=True)
        for psm, oem, dpi in product(args.psm, args.oem, args.dpi):
            config = f"--psm {psm} --oem {oem} -c user_defined_dpi={dpi}"
            text = pytesseract.image_to_string(img, config=config)
            tag = f"psm{psm}_oem{oem}_dpi{dpi}"
            (d / f"{tag}.txt").write_text(text, encoding="utf-8")
            (d / f"{tag}.json").write_text(
                json.dumps(
                    {
                        "image_variant": name,
                        "source_file": str(fname),
                        "tesseract": {"psm": psm, "oem": oem, "dpi": dpi, "config": config, "text": text},
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            index.append({"variant": name, "psm": psm, "oem": oem, "dpi": dpi, "text_file": str(d / f"{tag}.txt")})

    (out_root / "index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
    print(f"done: {len(index)} runs -> {out_root}")
    return 0


def _grid_search_preprocess(path: Path) -> "np.ndarray":
    img = cv2.imread(str(path))
    if img is None:
        raise AppError(f"could not read image: {path}")
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    denoised = cv2.fastNlMeansDenoising(gray, h=15)
    bw = cv2.adaptiveThreshold(denoised, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 2)

    coords = cv2.findNonZero(bw)
    if coords is not None:
        rect = cv2.minAreaRect(coords)
        angle = rect[-1]
        if angle < -45:
            angle += 90
        h, w = bw.shape
        m = cv2.getRotationMatrix2D((w // 2, h // 2), angle, 1.0)
        bw = cv2.warpAffine(bw, m, (w, h), flags=cv2.INTER_CUBIC)
    return bw


def cmd_grid_search(args: argparse.Namespace) -> int:
    if not HAS_CV2:
        raise AppError("grid-search requires OpenCV")
    _require_tesseract()

    out_dir: Path = args.out
    out_dir.mkdir(parents=True, exist_ok=True)

    inputs = [Path(p) for p in args.paths] if args.paths else [Path.cwd()]
    files = find_images(inputs, recursive=False)
    if not files:
        print("no images found")
        return 0

    rows: list[dict[str, Any]] = []
    for w2 in files:
        print(f"processing: {w2}")
        try:
            processed = _grid_search_preprocess(w2)
        except AppError as e:
            print(f"  ✗ {e}")
            continue
        for oem, psm in product(args.oem, args.psm):
            config = f"--oem {oem} --psm {psm} -l {args.lang}"
            t0 = time.time()
            err = ""
            try:
                text = pytesseract.image_to_string(processed, config=config)
            except Exception as e:
                text = ""
                err = str(e)
            elapsed = time.time() - t0
            (out_dir / f"{w2.stem}__oem{oem}_psm{psm}.txt").write_text(text, encoding="utf-8")
            rows.append({
                "image": w2.name,
                "config": config,
                "oem": oem,
                "psm": psm,
                "duration_sec": elapsed,
                "error": err,
                "text": text,
            })

    _write_csv(rows, out_dir / "ocr_summary.csv")
    print(f"\ndone. all results saved in: {out_dir}")
    return 0


def _ocr_single(path: Path, lang: str | None) -> bool:
    if not path.is_file() or path.suffix.lower() not in IMAGE_EXTENSIONS:
        print(f"error: '{path.name}' is not a supported image file")
        return False
    try:
        if HAS_CV2:
            img = cv2.imread(str(path))
            if img is None:
                print(f"error: could not read {path.name}")
                return False
            img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        else:
            img = Image.open(path).convert("L")
        print(f"processing '{path.name}'...")
        cfg = f"-l {lang}" if lang else ""
        text = pytesseract.image_to_string(img, config=cfg)
        if not text.strip():
            print(f"warning: no text detected in '{path.name}'")
        out = path.with_suffix(".txt")
        out.write_text(text, encoding="utf-8")
        print(f"success! text saved to '{out.name}'")
        return True
    except Exception as e:
        print(f"error: {e}")
        return False


def _ocr_file(path: Path, lang: str | None) -> dict[str, Any]:
    try:
        with Image.open(path) as im:
            cfg = f"-l {lang}" if lang else ""
            text = pytesseract.image_to_string(im, config=cfg)
        out = path.with_suffix(".txt")
        out.write_text(text, encoding="utf-8")
        chars = len(text)
        lines = len(text.strip().split("\n")) if text.strip() else 0
        return {
            "file": str(path),
            "success": True,
            "char_count": chars,
            "line_count": lines,
            "error": None,
            "preview": text[:200],
        }
    except Exception as e:
        return {"file": str(path), "success": False, "char_count": 0, "line_count": 0, "error": str(e), "preview": ""}


def cmd_ocr(args: argparse.Namespace) -> int:
    from multiprocessing import cpu_count

    _require_tesseract()
    if args.verbose if hasattr(args, "verbose") else False:
        pass

    inputs = [Path(p) for p in args.paths] if args.paths else [Path.cwd()]
    files = find_images(inputs, recursive=args.recursive)
    if not files:
        print("no images found")
        return 1

    if len(files) == 1:
        return 0 if _ocr_single(files[0], args.lang) else 1

    workers = args.workers or cpu_count()
    print(f"processing {len(files)} image(s) with {workers} worker(s)")
    results = _pmap(lambda f: _ocr_file(f, args.lang), files, workers)

    ok = sum(1 for r in results if r["success"])
    fail = len(results) - ok

    if not args.silent:
        for r in results:
            if r["success"]:
                print(f"✓ {r['file']}  chars={r['char_count']} lines={r['line_count']}")
            else:
                print(f"✗ {r['file']}  error={r['error']}")

    print("=" * 40)
    print("summary:")
    print(f"  ✓ successful: {ok}/{len(results)}")
    print(f"  ✗ failed:     {fail}/{len(results)}")
    print(f"  chars total:  {sum(r['char_count'] for r in results):,}")
    print(f"  lines total:  {sum(r['line_count'] for r in results):,}")

    if args.json:
        args.json.write_text(
            json.dumps(
                {
                    "timestamp": datetime.now().isoformat(),
                    "total_files": len(results),
                    "successful": ok,
                    "failed": fail,
                    "results": results,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        print(f"detailed report saved to: {args.json}")

    return 0 if fail == 0 else 1


def _translate_preprocess_pil(img: "Image.Image") -> "Image.Image":
    img = img.convert("L")
    img = ImageEnhance.Contrast(img).enhance(2.0)
    img = img.point(lambda x: 0 if x < 160 else 255)
    return img.filter(ImageFilter.MedianFilter(size=3))


def _detect_lang(text: str) -> str:
    from langdetect import DetectorFactory, detect

    if not (stripped := text.strip()):
        return "unknown"
    try:
        DetectorFactory.seed = 0
        return detect(stripped[:500])
    except Exception:
        return "unknown"


def _chunks(text: str, size: int) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)]


def cmd_translate(args: argparse.Namespace) -> int:

    from deep_translator import GoogleTranslator

    p: Path = args.input_path
    if not p.exists():
        raise AppError(f"file not found: {p}")

    suffix = p.suffix.lower()
    ocr_written: Path | None = None

    if suffix in TEXT_EXTENSIONS:
        text = p.read_text(encoding="utf-8")
    elif suffix in PHOTO_EXTENSIONS:
        if not (HAS_PIL and HAS_TESS):
            raise AppError("translate on images requires Pillow and pytesseract")
        with Image.open(p) as im:
            prepped = _translate_preprocess_pil(im)
            text = pytesseract.image_to_string(prepped)
        ocr_written = p.with_name(f"{p.stem}_ocr.txt")
        ocr_written.write_text(text, encoding="utf-8")
    else:
        raise AppError(f"unsupported file type: {suffix}")

    lang = args.lang if args.lang != "auto" else _detect_lang(text)
    translator = GoogleTranslator(source=lang, target="en")
    translated = "".join(translator.translate(c) for c in _chunks(text, args.chunk_size))

    if suffix in PHOTO_EXTENSIONS:
        out = p.with_name(f"{p.stem}_eng.txt")
    else:
        out = p.with_name(f"{p.stem}_eng{suffix}")
    out.write_text(translated, encoding="utf-8")
    if ocr_written is not None:
        print(f"OCR text saved to: {ocr_written}")
    print(f"✓ translated output saved to {out}")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ocr_toolkit.py",
        description="Unified OCR / image pre-processing toolkit.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples\n"
            "--------\n"
            "  python ocr_toolkit.py enhance ./images --backend cv\n"
            "  python ocr_toolkit.py prepare -r ./scans\n"
            "  python ocr_toolkit.py grid-variants page.png -o out\n"
            "  python ocr_toolkit.py grid-search ./scans -o results\n"
            "  python ocr_toolkit.py ocr page.png\n"
            "  python ocr_toolkit.py ocr ./scans -l rus+eng -w 4 -j report.json\n"
            "  python ocr_toolkit.py translate scan.png --lang auto\n"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    pe = sub.add_parser("enhance", help="Binarise/enhance images, saving alongside originals (image2text.py).")
    pe.add_argument("paths", nargs="*", type=Path, help="Image files or directories (default: cwd).")
    pe.add_argument("--backend", choices=["auto", "cv", "skimage"], default="auto")
    pe.add_argument(
        "--variants",
        choices=["auto", "pil", "cv", "both"],
        default="auto",
        help="Output suffix set. 'auto' = pil for one file, both for many (matches image2text.py).",
    )
    pe.add_argument("--workers", type=int, default=None)
    pe.set_defaults(func=cmd_enhance)

    pp = sub.add_parser("prepare", help="Prepare images for Tesseract OCR, in-place (ocr_prepare.py).")
    pp.add_argument("paths", nargs="*", type=Path)
    pp.add_argument("-r", "--recursive", action="store_true", help="Process subdirectories recursively.")
    pp.add_argument("-v", "--verbose", action="store_true", help="Enable DEBUG logging (requires loguru).")
    pp.add_argument("--backend", choices=["auto", "cv", "pillow"], default="auto")
    pp.add_argument("--workers", type=int, default=DEFAULT_PREPARE_WORKERS)
    pp.set_defaults(func=cmd_prepare)

    pv = sub.add_parser("grid-variants", help="Tesseract grid over 5 image variants (ocrgrid.py).")
    pv.add_argument("image", type=Path)
    pv.add_argument("-o", "--out", type=Path, default=Path("ocr_output"))
    pv.add_argument("--psm", type=int, nargs="+", default=list(DEFAULT_GRID_VARIANTS_PSM))
    pv.add_argument("--oem", type=int, nargs="+", default=list(DEFAULT_GRID_VARIANTS_OEM))
    pv.add_argument("--dpi", type=int, nargs="+", default=list(DEFAULT_GRID_VARIANTS_DPI))
    pv.set_defaults(func=cmd_grid_variants)

    ps = sub.add_parser("grid-search", help="Tesseract grid over oem/psm on preprocessed images (ocrgrid2.py).")
    ps.add_argument("paths", nargs="*", type=Path)
    ps.add_argument("-o", "--out", type=Path, default=Path("ocr_results"))
    ps.add_argument("--oem", type=int, nargs="+", default=list(DEFAULT_GRID_SEARCH_OEM))
    ps.add_argument("--psm", type=int, nargs="+", default=list(DEFAULT_GRID_SEARCH_PSM))
    ps.add_argument("--lang", default="eng", help="Tesseract language(s) (default: eng).")
    ps.set_defaults(func=cmd_grid_search)

    po = sub.add_parser("ocr", help="Extract text from image(s) (pyocr.py / ruimg.py).")
    po.add_argument("paths", nargs="*", type=Path)
    po.add_argument(
        "-l",
        "--lang",
        default=None,
        help="Tesseract language(s), e.g. 'eng' or 'rus+eng'. Default: tesseract default (pyocr.py behaviour).",
    )
    po.add_argument("-w", "--workers", type=int, default=None)
    po.add_argument("-j", "--json", type=Path, default=None, help="Save detailed JSON report (ruimg.py behaviour).")
    po.add_argument("-s", "--silent", action="store_true", help="Suppress per-file output (summary only).")
    po.add_argument("-r", "--recursive", action="store_true", help="Walk directories recursively.")
    po.set_defaults(func=cmd_ocr)

    pt = sub.add_parser("translate", help="OCR a text/image file and translate it to English (transocr.py).")
    pt.add_argument("input_path", type=Path)
    pt.add_argument("--lang", default="auto", help="Source language code or 'auto' (default).")
    pt.add_argument("--chunk-size", type=int, default=DEFAULT_TRANSLATE_CHUNK, help="Characters per translation chunk.")
    pt.set_defaults(func=cmd_translate)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except AppError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
