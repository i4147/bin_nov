#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI that converts images of many formats to quality-95 JPG files in place (optionally post-optimized by jpegoptim), parallelized, FUSE/shared-storage-safe, with rich progress lines and loguru logging.

## Goal

Given files or directories (default: current directory), find every supported image (.jpg .jpeg .png .bmp .tif .tiff .webp .gif .ppm .pgm .pbm .pnm .ico .jp2 .j2k .avif .heic .heif), convert each to a sibling .jpg, delete the original on success, and report per-file and total byte deltas. Must be safe on Android /sdcard FUSE mounts where atomic rename can fail: fall back to direct writes there or when rename fails.

## Interface

Constants: `JPEG_QUALITY_WRITE = 95`; `JPEGOPTIM_QUALITY = 70`; `JPEGOPTIM_AVAILABLE` (boolean, probed once via shutil.which("jpegoptim")); `DEFAULT_JOBS = int(os.environ.get("CONV_JOBS", min(os.cpu_count() or 4, 8)))`; `SHARED_STORAGE_PREFIXES` = /sdcard/, /storage/emulated/, /mnt/sdcard/, /storage/sdcard, /storage/self/; `SUPPORTED_EXTS` (the 18-entry lowercase set above); a module-level rich `Console` named `console`. Logging: loguru logger with all default sinks removed and one stderr sink, INFO level, colored format of time (HH:MM:SS), seven-wide level and message.

Backend selection at import time, in priority order cv2, then scikit-image, then Pillow, recording the chosen backend; if none is importable, log an error ("install cv2, scikit-image, or Pillow") and exit with status 1.

Class `Skipped(Exception)` — target .jpg already exists and force not given. Functions (no `from __future__ import annotations` here; use plain runtime annotations):
- `rglob(root, pattern="*", skip_dirs=None)`: scandir-based recursive fnmatch walker, never follows symlinks, prunes `_RGLIB_SKIP_DIRS` (git/venv/cache/build dirs), swallows OSErrors; slashed patterns delegate to Path.rglob.
- `load_image(path)` and `save_jpg(img, path)`: backend-dispatched (see Behavior).
- `_is_shared_storage(path) -> bool`: True when the absolute path string starts with any shared-storage prefix (False on OSError).
- `_jpegoptim(path) -> None`: run `jpegoptim --strip-all -q -m 70` (check=True, stdout devnull, stderr pipe) when available; log a warning with decoded stderr on failure.
- `_write_atomic(img, final_path) -> bool`, `_write_direct(img, final_path) -> None`, `_write_image(img, final_path) -> None`, `_replace_and_cleanup(final_path, path) -> None`.
- `process_one(path: Path, force: bool) -> int`: returns bytes saved (positive) or added (negative).
- `human_bytes(n: int) -> str`: B/KB/MB/GB/TB with one decimal (integer for plain B), sign kept for negatives.
- `truncate_to_cell_width(s: str, max_width: int) -> str`: rich cell_len-aware truncation appending "..." when over budget (hard slice when max_width <= 3).
- `collect_files(roots) -> list[Path]`: dedupe by absolute path, warn on missing roots, filter by supported suffix, sort by string path.
- `main() -> int`.

## Behavior and Invariants

CLI: positionals `paths` nargs "*" (default current dir); `-f/--force` overwrites existing .jpg targets; `-j/--jobs` int default DEFAULT_JOBS (also from CONV_JOBS env). Exit codes: 0 normally (including "No images found." in yellow), 1 if any file failed; KeyboardInterrupt at top level prints "Interrupted." and exits 130.

Loading: cv2 reads unchanged, composites alpha over white, converts grayscale to BGR, errors on unreadable files; skimage composites via rgba2rgb/gray2rgb and normalizes float or non-uint8 data to uint8; Pillow composites RGBA/LA/palette-with-transparency onto a white RGB background, otherwise converts to RGB. Saving writes JPEG at quality 95 through the backend (cv2.imwrite with JPEG_QUALITY, skimage.imsave with quality, PIL save with quality); write failures raise.

Atomicity model: on shared storage go straight to a direct write; otherwise create a temp .jpg (mkstemp, hidden ".conv-" prefix) in the target's parent, save, run jpegoptim on the temp, then os.replace onto the target; any mkstemp or rename OSError logs (debug/info) and falls back to `_write_direct` on the final path. The temp file is always cleaned up. After a successful write, `_replace_and_cleanup` removes the original only when it is a different file (samefile check, OSError-tolerant), the target is not the source itself, and the source still exists; unlink failures are logged as errors.

Skip/overwrite: if a sibling .jpg already exists, is not the same file as the source, and --force is absent, raise Skipped (message "<name>.jpg already exists"). Note .jpg inputs are re-optimized in place when target equals source.

Concurrency: ThreadPoolExecutor (image codecs release the GIL) with max(1, jobs) workers; each task returns (index, name, delta, status, message); Skipped logs a warning and yields status skip; other exceptions log full tracebacks via logger.exception and yield status err with the first line of the message truncated to 120 characters. Results render on completion as `[i/total]    <truncated name>    <delta>` with rich styles: zero delta dim, growth green, shrink yellow, SKIP dim, ERR red plus "(message)". Final summary prints total freed (green), total grown (red), or "0 bytes", plus skip and fail counts. Startup warns in yellow when jpegoptim is missing.

## Constraints

Shebang `#!/data/data/com.termux/files/usr/bin/env python`; there is NO `from __future__ import annotations` in this module. Third-party: loguru (logger), rich (Console, cells.cell_len, text.Text), and exactly one image backend among cv2+numpy, scikit-image+numpy, Pillow, with skimage.color.gray2rgb/rgba2rgb used in the skimage path. Keep the backend-detection chain, the shared-storage prefix table, the temp+rename-then-fallback write strategy, and module-level worker functions.
"""

import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from loguru import logger
from rich.console import Console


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


console = Console()

JPEG_QUALITY_WRITE = 95
JPEGOPTIM_QUALITY = 70
JPEGOPTIM_AVAILABLE = shutil.which("jpegoptim") is not None
DEFAULT_JOBS = int(os.environ.get("CONV_JOBS", min(os.cpu_count() or 4, 8)))

# ---------------------------------------------------------------------------
# Logging (loguru -> stderr; rich progress -> stdout)
# ---------------------------------------------------------------------------
logger.remove()
logger.add(
    sys.stderr, format="<red>{time:HH:mm:ss}</red> <level>{level: <7}</level> <level>{message}</level>", level="INFO"
)

# Android shared-storage mounts (atomic rename is unreliable on FUSE)
SHARED_STORAGE_PREFIXES = ("/sdcard/", "/storage/emulated/", "/mnt/sdcard/", "/storage/sdcard", "/storage/self/")

SUPPORTED_EXTS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".bmp",
    ".tif",
    ".tiff",
    ".webp",
    ".gif",
    ".ppm",
    ".pgm",
    ".pbm",
    ".pnm",
    ".ico",
    ".jp2",
    ".j2k",
    ".avif",
    ".heic",
    ".heif",
}

# ---------------------------------------------------------------------------
# Backend detection
# ---------------------------------------------------------------------------
try:
    import cv2  # noqa: F401
    import numpy as _np

    BACKEND = "cv2"
except ImportError:
    try:
        import numpy as _np
        import skimage.io  # noqa: F401

        BACKEND = "skimage"
    except ImportError:
        try:
            from PIL import Image  # noqa: F401

            BACKEND = "pillow"
        except ImportError:
            logger.error("no image backend available (install cv2, scikit-image, or Pillow)")
            sys.exit(1)


class Skipped(Exception):
    """Raised when a target .jpg already exists and --force is not set."""


# ---------------------------------------------------------------------------
# Backend load / save
# ---------------------------------------------------------------------------
def load_image(path: Path):
    from skimage.color import gray2rgb, rgba2rgb
    import skimage.io as skio

    if BACKEND == "cv2":
        img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
        if img is None:
            raise RuntimeError(f"cv2 could not read {path.name}")
        if img.ndim == 3 and img.shape[2] == 4:  # BGRA -> BGR (flatten on white)
            alpha = img[:, :, 3:4].astype(_np.float32) / 255.0
            rgb = img[:, :, :3].astype(_np.float32)
            img = (rgb * alpha + 255.0 * (1.0 - alpha)).astype(_np.uint8)
        elif img.ndim == 2:
            img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
        return img

    if BACKEND == "skimage":
        img = skio.imread(str(path))
        if img.ndim == 3 and img.shape[2] == 4:
            img = rgba2rgb(img)
        elif img.ndim == 2:
            img = gray2rgb(img)
        if img.dtype != _np.uint8:
            if img.dtype.kind == "f":
                img = (img * 255.0).clip(0, 255).astype(_np.uint8)
            else:
                img = img.astype(_np.uint8)
        return img

    # Pillow
    img = Image.open(path)
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[-1])
        img = bg
    else:
        img = img.convert("RGB")
    return img


def save_jpg(img, path: Path):
    import skimage.io as skio

    if BACKEND == "cv2":
        ok = cv2.imwrite(str(path), img, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY_WRITE])
        if not ok:
            raise RuntimeError(f"cv2 could not write {path.name}")
    elif BACKEND == "skimage":
        skio.imsave(str(path), img, quality=JPEG_QUALITY_WRITE)
    else:
        img.save(str(path), "JPEG", quality=JPEG_QUALITY_WRITE)


# ---------------------------------------------------------------------------
# File writing (Termux / sdcard aware)
# ---------------------------------------------------------------------------
def _is_shared_storage(path: Path) -> bool:
    try:
        s = str(path.absolute())
    except OSError:
        return False
    return any(s.startswith(p) for p in SHARED_STORAGE_PREFIXES)


def _jpegoptim(path: Path) -> None:
    if not JPEGOPTIM_AVAILABLE:
        return
    try:
        subprocess.run(
            ["jpegoptim", "--strip-all", "-q", "-m", str(JPEGOPTIM_QUALITY), str(path)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    except (OSError, subprocess.CalledProcessError) as e:
        msg = e.stderr.decode(errors="replace").strip() if hasattr(e, "stderr") and e.stderr else str(e)
        logger.warning("jpegoptim failed for {}: {}", path.name, msg)


def _write_atomic(img, final_path: Path) -> bool:
    """Try atomic temp-file + rename. Returns True on success."""
    try:
        fd, tmp_str = tempfile.mkstemp(prefix=".conv-", suffix=".jpg", dir=str(final_path.parent))
        os.close(fd)
        tmp = Path(tmp_str)
    except OSError as e:
        logger.debug("mkstemp failed ({}), will use direct write: {}", e, final_path.name)
        return False

    try:
        save_jpg(img, tmp)
        _jpegoptim(tmp)
        try:
            os.replace(tmp, final_path)
            return True
        except OSError as e:
            logger.info("atomic rename failed ({}), falling back to direct write: {}", e, final_path.name)
            return False
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _write_direct(img, final_path: Path) -> None:
    save_jpg(img, final_path)
    _jpegoptim(final_path)


def _write_image(img, final_path: Path) -> None:
    if _is_shared_storage(final_path):
        logger.debug("shared storage detected, direct write: {}", final_path.name)
        _write_direct(img, final_path)
        return
    if _write_atomic(img, final_path):
        return
    _write_direct(img, final_path)


def _replace_and_cleanup(final_path: Path, path: Path) -> None:
    if final_path == path:
        return
    try:
        same = final_path.exists() and path.exists() and os.path.samefile(final_path, path)
    except OSError:
        same = False
    if same or not path.exists():
        return
    try:
        path.unlink()
    except OSError as e:
        logger.error("could not remove {}: {}", path, e)


# ---------------------------------------------------------------------------
# Per-file processing
# ---------------------------------------------------------------------------
def process_one(path: Path, force: bool) -> int:
    """Convert path -> .jpg, drop original on success. Returns bytes saved
    (positive) or bytes added (negative)."""
    orig_size = path.stat().st_size
    final_path = path.with_suffix(".jpg")

    if final_path != path:
        try:
            same = final_path.exists() and os.path.samefile(final_path, path)
        except OSError:
            same = False
        if final_path.exists() and not same and not force:
            raise Skipped(f"{final_path.name} already exists")

    img = load_image(path)
    _write_image(img, final_path)
    new_size = final_path.stat().st_size
    _replace_and_cleanup(final_path, path)
    return orig_size - new_size


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def human_bytes(n: int) -> str:
    sign = "-" if n < 0 else ""
    n = abs(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{sign}{int(n)}B" if unit == "B" else f"{sign}{n:.1f}{unit}"
        n /= 1024.0
    return f"{sign}{n:.1f}TB"


def truncate_to_cell_width(s: str, max_width: int) -> str:
    from rich.cells import cell_len

    if cell_len(s) <= max_width:
        return s
    if max_width <= 3:
        return s[:max_width]
    target = max_width - 3
    out = ""
    for ch in s:
        if cell_len(out + ch) > target:
            break
        out += ch
    return out + "..."


def collect_files(roots):
    seen = set()
    files = []
    for root in roots:
        if root.is_file():
            candidates = [root]
        elif root.is_dir():
            candidates = list(rglob(root, "*"))
        else:
            logger.warning("skipping non-existent path: {}", root)
            continue
        for p in candidates:
            if not p.is_file() or p.suffix.lower() not in SUPPORTED_EXTS:
                continue
            try:
                key = p.absolute()
            except OSError:
                key = p
            if key in seen:
                continue
            seen.add(key)
            files.append(p)
    files.sort(key=lambda p: str(p))
    return files


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> int:
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from rich.cells import cell_len
    from rich.text import Text

    parser = argparse.ArgumentParser(description="Convert images to optimized JPG in place.")
    parser.add_argument("paths", nargs="*", help="files or directories (default: current dir)")
    parser.add_argument("-f", "--force", action="store_true", help="overwrite existing .jpg targets")
    parser.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=DEFAULT_JOBS,
        help=f"parallel workers (default: {DEFAULT_JOBS}, also CONV_JOBS env var)",
    )
    args = parser.parse_args()

    roots = [Path(p) for p in args.paths] or [Path(".")]
    files = collect_files(roots)

    if not files:
        console.print("[yellow]No images found.[/]")
        return 0

    if not JPEGOPTIM_AVAILABLE:
        console.print(
            f"[yellow]Warning:[/] jpegoptim not found; JPGs will not be optimized to quality {JPEGOPTIM_QUALITY}."
        )
        console.print()

    total = len(files)
    idx_w = len(str(total))
    width = console.size.width
    total_delta = 0
    failed = 0
    skipped = 0

    def render(idx, fname, delta, status, msg):
        nonlocal total_delta, failed, skipped
        if status == "ok":
            total_delta += delta
            delta_str = str(delta)
            if delta == 0:
                dstyle = "dim"
            elif delta < 0:
                dstyle = "green"  # file grew
            else:
                dstyle = "yellow"  # file shrank
        elif status == "skip":
            skipped += 1
            delta_str = "SKIP"
            dstyle = "dim"
        else:
            failed += 1
            delta_str = "ERR"
            dstyle = "red"

        prefix = f"[{idx:>{idx_w}}/{total}]    "
        avail = width - cell_len(prefix) - 4 - cell_len(delta_str)
        if avail < 10:
            avail = 10

        shown = truncate_to_cell_width(fname, avail)
        pad = avail - cell_len(shown)

        line = Text()
        line.append(prefix)
        line.append(shown)
        line.append(" " * pad)
        line.append("    ")
        line.append(delta_str, style=dstyle)
        if msg and status != "ok":
            line.append(f"  ({msg})", style=dstyle)
        console.print(line, highlight=False)

    def worker(idx, path, force):
        try:
            delta = process_one(path, force)
            return (idx, path.name, delta, "ok", None)
        except Skipped as e:
            logger.warning("skipped {}: {}", path.name, e)
            return (idx, path.name, None, "skip", str(e))
        except Exception as e:
            logger.exception("failed: {}", path)
            first = (str(e).splitlines() or [""])[0][:120]
            return (idx, path.name, None, "err", first)

    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        futures = [pool.submit(worker, i, p, args.force) for i, p in enumerate(files, 1)]
        for fut in as_completed(futures):
            render(*fut.result())

    # Summary
    console.print()
    if total_delta > 0:
        console.print(f"[bold]Total space freed:[/] [green]{human_bytes(total_delta)}[/] [dim]({total_delta} bytes)[/]")
    elif total_delta < 0:
        console.print(
            f"[bold]Total space occupied more:[/] [red]{human_bytes(-total_delta)}[/] [dim]({-total_delta} bytes)[/]"
        )
    else:
        console.print("[bold]Total space change:[/] [dim]0 bytes[/]")

    if skipped:
        console.print(f"[dim]{skipped} file(s) skipped[/]")
    if failed:
        console.print(f"[red]{failed} file(s) failed[/]")

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted.[/]")
        sys.exit(130)
