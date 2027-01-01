#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI batch image optimizer that losslessly shrinks JPEG, PNG and SVG files in place using jpegoptim, pngquant and svgo, running files in parallel and never leaving partial or corrupted replacements.

## Goal

Walk a directory tree on Android/Termux, collect image files (.jpg, .jpeg, .png, .svg), run each through its native optimizer with all output written to sibling temp files, validate the result, and atomically replace the original only when the new file is strictly smaller. Prints a per-file progress line and a final summary of bytes freed.

## Interface

Constants: `ALL_EXTS = [".jpg", ".jpeg", ".png", ".svg"]`; `KIND_BY_EXT` mapping each extension (lowercased) to kind jpg/png/svg; JPEG signature bytes `0xFF 0xD8 0xFF`; PNG signature bytes `0x89 "PNG" 0x0D 0x0A 0x1A 0x0A`; `DEFAULT_TIMEOUT = 300.0` seconds; `PNGQUANT_NOOP = {98, 99}` (pngquant exit codes meaning "could not improve quality, input kept"); `MAX_WORKERS = os.cpu_count() or 1`; ANSI escape constants GREEN (green), DIM (dim), RESET (reset).

Dataclass `Result` (slots): `path: Path`, `before: int`, `after: int`, `status: str` ("optimized" | "unchanged" | "error"), `kind: str`, `detail: str = ""`, `stdout: str = ""`, `stderr: str = ""`; property `saved -> int` = max(before - after, 0).

Functions:
- `kind_of(p: Path) -> str`: kind from lowercased suffix, empty string if unknown.
- `walk_files(root: Path, exts: Iterable[str], recursive: bool = True) -> Iterator[Path]`: scandir-based generator matching lowercased suffix against exts; non-recursive scans only root's direct files; recursive uses an explicit stack, recursing into real directories only (follow_symlinks=False), yields matching files; OSError anywhere is swallowed.
- `get_files(root, exts, recursive=True) -> list[Path]`: materializes walk_files.
- `optimize_jpg(path: Path, before: int, opts: dict, dry_run: bool) -> Result`, `optimize_png(...) -> Result`, `optimize_svg(...) -> Result`, `optimize_one(args: tuple[Path, dict, bool]) -> Result` (top-level and picklable; dispatches on kind, stats the file first, returns an error Result on any exception with detail `TypeName: message`).
- `main() -> int`.

## Behavior and Invariants

CLI flags: `-n/--dry-run`, `-v/--verbose` (forward tool output; suppresses the tools' quiet flag), `-r/--root` default ".", `-N/--no-recursive`, `-o/--only` one or more of jpg/png/svg, `-t/--timeout` float default 300, `-j/--jpg-quality` int default 70, `-p/--progressive`, `-O/--normal`, `-J/--jpegoptim` path default "jpegoptim", `-P/--jpegoptim-arg` append, `-g/--png-quality` default "65-80", `-s/--speed` int 1-11 default None, `-S/--posterize` int 0-4 default None, `-G/--pngquant` default "pngquant", `-q/--pngquant-arg` append, `-V/--svg-precision` int default None, `-c/--svg-config` default None, `-m/--no-svg-multipass`, `-R/--pretty`, `--svgo` default "svgo", `-a/--svgo-arg` append.

Exit codes: 0 success or when no images found ("no image."); 2 when --progressive and --normal are both given (mutually exclusive error to stderr) or when any file ended with status error; 1 when files were found but every required tool is absent ("No processable files").

Tool invocation: JPEG runs `jpegoptim -m<quality> --strip-all [--all-progressive | --all-normal] <extra> -d <tmpdir> <file>` inside a temp dir created in the file's parent; if no output file appears, status is unchanged. PNG runs `pngquant --force --strip --quality=<range> [--speed N] [--posterize N] <extra> --output <tmp> -- <file>`; exit codes 98/99 mean unchanged, other nonzero mean error. SVG runs `svgo [-q] [--multipass] [--pretty] [--precision N] [--config F] <extra> -i <in> -o <tmp>`. All subprocess runs have a timeout and captured output; TimeoutExpired, missing executable and other OSError become error Results with messages like "<label> timed out after Xs" / "<label> not found: '<cmd>'". Validation before commit: JPEG/PNG outputs must start with their magic bytes, SVG must parse as XML (ElementTree); failures yield status error with a descriptive detail.

Commit rule: after-size greater-or-equal to before means unchanged (original untouched); otherwise, unless dry-run, read the optimized bytes, preserve the original file's permission bits, and `dh.atomic_write(path, data, mode)` (atomic temp-then-replace, data as bytes, third positional argument is the permission mode). Status "optimized" is reported even in dry-run when the output is smaller. All temp artifacts (mkdtemp dir, NamedTemporaryFile outputs) are removed in finally blocks.

Concurrency: multiprocessing.Pool with MAX_WORKERS processes over `(path, opts, dry_run)` tuples via imap_unordered; results are printed as they arrive (name + saved bytes in green, unchanged in dim, errors to stderr in dim), with verbose forwarding raw tool stdout/stderr first. Final summary: counts line, "Would free"/"Space freed: N bytes (X.XX MiB)" and per-kind byte totals, plus a dry-run note. Startup prints root, file count, job count, dry-run flag and the three quality settings.

## Constraints

Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`. Stdlib only (argparse, contextlib, dataclasses, os, pathlib, shutil, stat, subprocess, sys, tempfile, xml.etree.ElementTree, multiprocessing) plus `dh.atomic_write` as specified above. External binaries jpegoptim, pngquant, svgo are invoked via subprocess; their availability is probed with shutil.which per kind present, warning and skipping that kind entirely when missing. Keep the scandir walker, the sibling-temp-file + validate + atomic-replace pipeline, and picklable module-level worker functions for the pool.
"""

from __future__ import annotations
import argparse
import contextlib
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
from typing import Final, Iterable, Iterator

from dh import atomic_write


GREEN: str = "\033[32m"
DIM: str = "\033[2m"
RESET: str = "\033[0m"
ALL_EXTS: list[str] = [".jpg", ".jpeg", ".png", ".svg"]
KIND_BY_EXT: dict[str, str] = {".jpg": "jpg", ".jpeg": "jpg", ".png": "png", ".svg": "svg"}
JPEG_MAGIC: Final[bytes] = b"\xff\xd8\xff"
PNG_MAGIC: Final[bytes] = b"\x89PNG\r\n\x1a\n"
DEFAULT_TIMEOUT: Final[float] = 300.0
PNGQUANT_NOOP: set[int] = {98, 99}
MAX_WORKERS: int = os.cpu_count() or 1


@dataclass(slots=True)
class Result:
    path: Path
    before: int
    after: int
    status: str
    kind: str
    detail: str = ""
    stdout: str = ""
    stderr: str = ""

    @property
    def saved(self) -> int:
        return max(self.before - self.after, 0)


def kind_of(p: Path) -> str:
    return KIND_BY_EXT.get(p.suffix.lower(), "")


def walk_files(root: Path, exts: Iterable[str], recursive: bool = True) -> Iterator[Path]:
    """Generator-style filesystem walker built on os.scandir."""
    exts_lower = {e.lower() for e in exts}
    if not recursive:
        try:
            with os.scandir(root) as it:
                for entry in it:
                    try:
                        if entry.is_file():
                            p = Path(entry.path)
                            if p.suffix.lower() in exts_lower:
                                yield p
                    except OSError:
                        continue
        except OSError:
            return
        return

    stack: list[Path] = [root]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file():
                            p = Path(entry.path)
                            if p.suffix.lower() in exts_lower:
                                yield p
                    except OSError:
                        continue
        except OSError:
            continue


def get_files(root: Path, exts: list[str], recursive: bool = True) -> list[Path]:
    return list(walk_files(root, exts, recursive))


def _run(cmd: list[str], timeout: float, label: str):
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return None, "", "", f"{label} timed out after {timeout:g}s"
    except FileNotFoundError:
        return None, "", "", f"{label} not found: {cmd[0]!r}"
    except OSError as e:
        return None, "", "", f"{label} failed: {e}"
    return proc, proc.stdout or "", proc.stderr or "", None


def _validate_jpeg(p: Path) -> str | None:
    try:
        with p.open("rb") as f:
            if f.read(len(JPEG_MAGIC)) != JPEG_MAGIC:
                return "output is not a JPEG"
    except OSError as e:
        return f"cannot read output: {e}"
    return None


def _validate_png(p: Path) -> str | None:
    try:
        with p.open("rb") as f:
            if f.read(len(PNG_MAGIC)) != PNG_MAGIC:
                return "output is not a PNG"
    except OSError as e:
        return f"cannot read output: {e}"
    return None


def _validate_svg(p: Path) -> str | None:
    import xml.etree.ElementTree as ET

    try:
        ET.parse(p)
    except ET.ParseError as e:
        return f"output is not well-formed XML: {e}"
    except OSError as e:
        return f"cannot read output: {e}"
    return None


def _commit(path: Path, out_path: Path, before: int, kind: str, out: str, err: str, dry_run: bool) -> Result:
    """Validate size, then atomically replace original with optimized bytes (if not dry-run)."""
    after = out_path.stat().st_size
    if after >= before:
        return Result(path, before, after, "unchanged", kind, "", out, err)
    if not dry_run:
        try:
            data = out_path.read_bytes()
            mode = stat.S_IMODE(path.stat().st_mode)
            atomic_write(path, data, mode)
        except OSError as e:
            return Result(path, before, after, "error", kind, f"failed to replace: {e}", out, err)
    return Result(path, before, after, "optimized", kind, "", out, err)


def optimize_jpg(path: Path, before: int, opts: dict, dry_run: bool) -> Result:
    q = opts["jpg_quality"]
    flags: list[str] = []
    if not opts["verbose"]:
        flags.append("-q")
    if opts["jpg_progressive"] and not opts["jpg_normal"]:
        flags.append("--all-progressive")
    elif opts["jpg_normal"] and not opts["jpg_progressive"]:
        flags.append("--all-normal")
    flags.extend(opts["jpegoptim_extra"])

    tmpdir = tempfile.mkdtemp(dir=path.parent)
    try:
        cmd = [opts["jpegoptim"], f"-m{q}", "--strip-all", *flags, "-d", tmpdir, str(path)]
        proc, out, err, e = _run(cmd, opts["timeout"], "jpegoptim")
        if e is not None:
            return Result(path, before, before, "error", "jpg", e, out, err)
        if proc.returncode != 0:
            return Result(path, before, before, "error", "jpg", (err or out).strip()[:200], out, err)
        out_path = Path(tmpdir) / path.name
        if not out_path.exists():
            return Result(path, before, before, "unchanged", "jpg", "", out, err)
        verr = _validate_jpeg(out_path)
        if verr is not None:
            return Result(path, before, before, "error", "jpg", verr, out, err)
        return _commit(path, out_path, before, "jpg", out, err, dry_run)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def optimize_png(path: Path, before: int, opts: dict, dry_run: bool) -> Result:
    tmp_out: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=path.suffix, dir=path.parent, delete=False) as tmp:
            tmp_out = Path(tmp.name)
        cmd = [opts["pngquant"], "--force", "--strip", f"--quality={opts['png_quality']}"]
        if opts["png_speed"] is not None:
            cmd.extend(["--speed", str(opts["png_speed"])])
        if opts["png_posterize"] is not None:
            cmd.extend(["--posterize", str(opts["png_posterize"])])
        cmd.extend(opts["pngquant_extra"])
        cmd.extend(["--output", str(tmp_out), "--", str(path)])
        proc, out, err, e = _run(cmd, opts["timeout"], "pngquant")
        if e is not None:
            return Result(path, before, before, "error", "png", e, out, err)
        if proc.returncode in PNGQUANT_NOOP:
            return Result(path, before, before, "unchanged", "png", "", out, err)
        if proc.returncode != 0:
            return Result(path, before, before, "error", "png", f"exit {proc.returncode}", out, err)
        verr = _validate_png(tmp_out)
        if verr is not None:
            return Result(path, before, before, "error", "png", verr, out, err)
        return _commit(path, tmp_out, before, "png", out, err, dry_run)
    finally:
        if tmp_out is not None:
            with contextlib.suppress(OSError):
                tmp_out.unlink(missing_ok=True)


def optimize_svg(path: Path, before: int, opts: dict, dry_run: bool) -> Result:
    tmp_out: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=path.suffix, dir=path.parent, delete=False) as tmp:
            tmp_out = Path(tmp.name)
        cmd = [opts["svgo"]]
        if not opts["verbose"]:
            cmd.append("-q")
        if opts["svg_multipass"]:
            cmd.append("--multipass")
        if opts["svg_pretty"]:
            cmd.append("--pretty")
        if opts["svg_precision"] is not None:
            cmd.extend(["--precision", str(opts["svg_precision"])])
        if opts["svg_config"]:
            cmd.extend(["--config", opts["svg_config"]])
        cmd.extend(opts["svgo_extra"])
        cmd.extend(["-i", str(path), "-o", str(tmp_out)])
        proc, out, err, e = _run(cmd, opts["timeout"], "svgo")
        if e is not None:
            return Result(path, before, before, "error", "svg", e, out, err)
        if proc.returncode != 0:
            return Result(path, before, before, "error", "svg", (err or out).strip()[:200], out, err)
        verr = _validate_svg(tmp_out)
        if verr is not None:
            return Result(path, before, before, "error", "svg", verr, out, err)
        return _commit(path, tmp_out, before, "svg", out, err, dry_run)
    finally:
        if tmp_out is not None:
            with contextlib.suppress(OSError):
                tmp_out.unlink(missing_ok=True)


def optimize_one(args: tuple[Path, dict, bool]) -> Result:
    path, opts, dry_run = args
    kind = kind_of(path)
    try:
        before = path.stat().st_size
    except OSError as e:
        return Result(path, 0, 0, "error", kind, str(e))
    try:
        if kind == "jpg":
            return optimize_jpg(path, before, opts, dry_run)
        if kind == "png":
            return optimize_png(path, before, opts, dry_run)
        if kind == "svg":
            return optimize_svg(path, before, opts, dry_run)
        return Result(path, before, before, "unchanged", kind, "unknown extension")
    except Exception as e:
        return Result(path, 0, 0, "error", kind, f"{type(e).__name__}: {e}")


def main() -> int:
    import multiprocessing as mp

    ap = argparse.ArgumentParser()
    ap.add_argument("-n", "--dry-run", action="store_true")
    ap.add_argument(
        "-v", "--verbose", action="store_true", help="Forward tool stdout/stderr (drops the tools' -q flag)."
    )
    ap.add_argument("-r", "--root", default=".")
    ap.add_argument("-N", "--no-recursive", action="store_true")
    ap.add_argument("-o", "--only", nargs="+", choices=["jpg", "png", "svg"], default=None)
    ap.add_argument("-t", "--timeout", type=float, default=DEFAULT_TIMEOUT, metavar="SECONDS")
    ap.add_argument("-j", "--jpg-quality", type=int, default=70)
    ap.add_argument("-p", "--progressive", action="store_true")
    ap.add_argument("-O", "--normal", action="store_true")
    ap.add_argument("-J", "--jpegoptim", default="jpegoptim", metavar="PATH")
    ap.add_argument("-P", "--jpegoptim-arg", action="append", default=[], metavar="ARG")
    ap.add_argument("-g", "--png-quality", default="65-80")
    ap.add_argument("-s", "--speed", type=int, choices=range(1, 12), default=None, metavar="1-11")
    ap.add_argument("-S", "--posterize", type=int, choices=range(5), default=None, metavar="0-4")
    ap.add_argument("-G", "--pngquant", default="pngquant", metavar="PATH")
    ap.add_argument("-q", "--pngquant-arg", action="append", default=[], metavar="ARG")
    ap.add_argument("-V", "--svg-precision", type=int, default=None)
    ap.add_argument("-c", "--svg-config", default=None)
    ap.add_argument("-m", "--no-svg-multipass", action="store_true")
    ap.add_argument("-R", "--pretty", action="store_true")
    ap.add_argument("--svgo", default="svgo", metavar="PATH")
    ap.add_argument("-a", "--svgo-arg", action="append", default=[], metavar="ARG")
    args = ap.parse_args()
    if args.progressive and args.normal:
        print("error: --progressive and --normal are mutually exclusive", file=sys.stderr)
        return 2
    root = Path(args.root).resolve()
    files = get_files(root, exts=ALL_EXTS, recursive=not args.no_recursive)
    if args.only:
        only_set = set(args.only)
        files = [p for p in files if kind_of(p) in only_set]
    if not files:
        print("  no image.")
        return 0
    tool_by_kind = {"jpg": args.jpegoptim, "png": args.pngquant, "svg": args.svgo}
    kinds_present = {kind_of(p) for p in files}
    missing: set[str] = set()
    for k in kinds_present:
        if shutil.which(tool_by_kind[k]) is None:
            missing.add(k)
            print(f"Warning: {tool_by_kind[k]!r} not found — skipping all {k} files", file=sys.stderr)
    files = [p for p in files if kind_of(p) not in missing]
    if not files:
        print("No processable files (all required tools missing).")
        return 1
    print(f"Root: {root}")
    print(f"Files: {len(files)} | jobs: {MAX_WORKERS} | dry-run: {args.dry_run}")
    print(
        f"jpg-quality: {args.jpg_quality} | png-quality: {args.png_quality} | "
        f"svg-multipass: {not args.no_svg_multipass}"
    )
    print("-" * 60)
    opts = {
        "jpg_quality": args.jpg_quality,
        "jpg_progressive": args.progressive,
        "jpg_normal": args.normal,
        "jpegoptim": args.jpegoptim,
        "jpegoptim_extra": tuple(args.jpegoptim_arg),
        "png_quality": args.png_quality,
        "png_speed": args.speed,
        "png_posterize": args.posterize,
        "pngquant": args.pngquant,
        "pngquant_extra": tuple(args.pngquant_arg),
        "svg_precision": args.svg_precision,
        "svg_config": args.svg_config,
        "svg_multipass": not args.no_svg_multipass,
        "svg_pretty": args.pretty,
        "svgo": args.svgo,
        "svgo_extra": tuple(args.svgo_arg),
        "timeout": args.timeout,
        "verbose": args.verbose,
    }
    tasks = [(p, opts, args.dry_run) for p in files]
    total_saved = 0
    counts = {"optimized": 0, "unchanged": 0, "error": 0}
    by_kind: dict[str, int] = {}
    with mp.Pool(processes=MAX_WORKERS) as pool:
        for r in pool.imap_unordered(optimize_one, tasks):
            if args.verbose and (r.stdout or r.stderr):
                if r.stdout:
                    sys.stdout.write(r.stdout)
                    if not r.stdout.endswith("\n"):
                        sys.stdout.write("\n")
                if r.stderr:
                    sys.stderr.write(r.stderr)
                    if not r.stderr.endswith("\n"):
                        sys.stderr.write("\n")
            counts[r.status] = counts.get(r.status, 0) + 1
            if r.status == "optimized":
                total_saved += r.saved
                by_kind[r.kind] = by_kind.get(r.kind, 0) + r.saved
                print(f"{r.path.name} {GREEN}{r.saved}{RESET}")
            elif r.status == "unchanged":
                print(f"{r.path.name} {DIM}unchanged{RESET}")
            else:
                print(f"{r.path.name} {DIM}error: {r.detail}{RESET}", file=sys.stderr)
    print("-" * 60)
    label = "Would free" if args.dry_run else "Space freed"
    print(f"Optimized: {counts['optimized']} | Unchanged: {counts['unchanged']} | Errors: {counts['error']}")
    print(f"{label}: {GREEN}{total_saved:,} bytes{RESET} ({total_saved / 1024 / 1024:.2f} MiB)")
    for k in ("jpg", "png", "svg"):
        if k in by_kind:
            print(f"  {k}: {GREEN}{by_kind[k]:,} bytes{RESET}")
    if args.dry_run:
        print("(dry run — no files were modified)")
    return 0 if counts["error"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
