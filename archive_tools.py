#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a unified Termux archive extractor / fixer / checker CLI (prog archive_tool.py) with four subcommands (extract, fix, whl, check) that handles tar-family, zip/whl, 7z, and single-stream compressed files via a pure-Python engine with an external-CLI fallback.

## Goal

Merge eleven one-off extraction scripts into one tool. Input: files or directory trees containing archives; output: extracted directories, per-archive result lines (success / failed / skipped icons), and a summary block. Runs on Android/Termux where CLI tools (tar, unzip, 7z) may or may not exist, so both a python backend and an external backend are provided.

## Interface

CLI: prog `archive_tool.py`, RawDescriptionHelpFormatter, examples epilog; subparsers dest `cmd` required. Entry: `if __name__ == "__main__": mp.freeze_support()` then `raise SystemExit(main())`.

- extract [paths nargs="*" default ["."]] -r/--recursive; -e/--engine choices auto|python|external default auto; -k/--keep; -n/--dry-run; -j/--jobs int default 8 (1 = no pooling); --organize choices flat|stem|versioned default flat; --single-file-subdir store_true; --subdir-truncate int default 0 (metavar N); --formats comma-separated extensions; --integrity-check store_true; -o/--output-dir default None; -q/--quiet. Exit 0 unless any archive failed, then 1.
- fix [root nargs="?" default "."] --fix store_true (default dry-run) -v/--verbose. Exit 1 only when the root does not exist.
- whl [paths default ["."]] -k/--keep -q/--quiet. Exit 1 if any wheel failed.
- check [paths default ["."]] -r --formats -q. Exit 0 when all archives valid, else 1.

Module API (contract): ExtractResult dataclass (archive_path, status in success|failed|skipped default failed, output_dir, extracted_files, extracted_size, extraction_time, original_size, error_message) whose __str__ renders an icon line (check, cross, circle) with size in MB, and for success the file count, seconds, and output dir name, for failure the first error line; count_files / dir_size (rglob sums, 0 on error); unique_dir(p) appends _1, _2... until unused; strip_version(stem) drops .whl then cuts at the first dash-separated component starting with a digit (falling back to the first component); detect_extension(path) longest-suffix match, with special cases .whl then .br then .tar.lz4 before the CLI table; find_archives(roots, recursive, formats=None) returns sorted deduped matches (a root that is a file is always included, directories are walked with the shared scandir walker or iterdir); extract_one(archive, *, engine="auto", keep=False, dry_run=False, organize="flat", out_dir=None, single_file_subdir=False, subdir_truncate=0, quiet=False) -> ExtractResult; check_integrity(archive) -> (bool, message); should_use_subdir(archive) -> bool.

## Behavior and Invariants

- Shared rglob walker on os.scandir: skips symlinked entries and this directory-name set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); unreadable dirs silently skipped; patterns containing a slash delegate to Path.rglob.
- Recognized archive suffixes (constant ALL_EXTENSIONS, longest first): .tar.gz .tar.bz2 .tar.xz .tar.zst .tar.br .tar.lz4 .tgz .tbz2 .txz .whl .7z .zip .rar .tar .cab .arj .ace .gz .bz2 .xz .lz4 .lzma .zst .br. --formats values are lowercased and a leading dot is added when missing.
- Python engine: tar suffixes via tarfile (r:gz, r:bz2, r:xz, r:); .tar.zst / .tar.br / .tar.lz4 stream-decompress to a temp tar that is always deleted, then extract; zip and whl via zipfile.extractall; 7z requires py7zr (RuntimeError naming the missing package when absent); bare .gz .bz2 .xz .lzma .zst .br .lz4 decompress to dest / name-without-suffix using gzip/bz2/lzma, zstandard stream_reader, brotli.decompress of the whole file, or lz4.frame.open; .lzma uses the xz decompressor; anything else raises ValueError. Extraction failures of unsupported suffixes surface as errors, never silent skips.
- External engine maps suffixes to CLI commands (7z x -y with -oDEST, unzip -o with -d DEST, tar -x*f with -C DEST, unrar x -y, gunzip/bunzip2/unxz/unlzma/unzstd -f run inside dest on a copy of the archive that is removed afterwards, lz4 -d -f, cabextract, arj x -y, unace x) with shutil.which verification, capture_output text, check=True, timeout 300 seconds.
- auto engine tries python first, then external, and raises one RuntimeError joining both error strings (`python: ... | external: ...`).
- Destination selection in extract_one: flat extracts into out_dir or the archive's parent, but --single-file-subdir creates parent/stem when the archive's members all share exactly one top-level directory (zip and tar inspected; bare single-stream suffixes like .gz always qualify unless the name contains .tar.); stem always uses parent/stem (optionally truncated to --subdir-truncate chars); versioned uses unique_dir on parent / strip_version(stem). On success, count and size are measured over the subdir when one was used, otherwise over the parent; unless --keep the archive is unlinked, recording `extracted, but couldn't remove original: ...` on OSError. dry_run prints `[DRY RUN] would extract: name` and reports success without touching anything. Failure messages are truncated to the first line, 200 chars.
- extract parallelism: jobs == 1 or a single archive runs inline; otherwise a multiprocessing Pool with jobs (negative jobs means min(count, cpu_count)) maps _worker over (archive, opts) pairs. Failed lines go to stderr, others to stdout, followed by a 40-equals-framed SUMMARY (total, success, failed, skipped, elapsed seconds) unless quiet. --integrity-check first validates each archive and extracts only the valid ones, exiting 0 with `No valid archives to extract.` when none survive.
- check_integrity: zip/whl via is_zipfile plus testzip; tar-family via is_tarfile plus getmembers in r:* mode; .tar.zst / .tar.br / bare compressed streams by decompressing the whole stream in 1 MiB chunks; 7z via py7zr getnames (missing py7zr is an invalid result naming the package); unknown suffixes report `Skipped check:` and are treated as valid; any exception yields `Corrupted: name (exc)`.
- fix: scan rglob dirs sorted deepest-first; a mis-extracted directory holds exactly one entry, a file with the same name as the directory. Dry-run prints `[DRY] dir/ -> file name`; --fix prints `[FIX]` and moves the dir to a NAME.fixtmp sibling, moves the inner file into the parent, removes the temp dir, reporting failures to stderr; returns the count of issues found.
- whl: explicit .whl files or direct-child *.whl globs of given dirs (non-recursive); each wheel extracts into a sibling dir named by strip_version; original unlinked unless --keep; per-wheel errors to stderr; `Done: ok extracted, N failed, Ts` unless quiet.

## Constraints

- Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`.
- Stdlib: argparse, bz2, contextlib, dataclasses, fnmatch, gzip, io, lzma, multiprocessing, os, pathlib, shutil, subprocess, sys, tarfile, tempfile, time, typing; zipfile imported lazily inside the functions using it.
- Third-party, all optional with try/except ImportError and None fallback: py7zr (SevenZipFile extractall / getnames), zstandard (ZstdDecompressor().stream_reader), brotli (decompress of full bytes), lz4.frame (open). Missing packages raise RuntimeErrors at use time with install hints in the message.
- Keep the scandir walker, the longest-suffix extension detection, the data-filter tar extraction with a TypeError fallback for older Pythons, and the timeout-guarded external commands.
"""

from __future__ import annotations
import argparse
import bz2
import contextlib
from dataclasses import dataclass
from fnmatch import fnmatchcase
import gzip
import io
import lzma
import multiprocessing as mp
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from typing import Iterable, Iterator, Optional, Sequence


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
    import py7zr  # type: ignore
except ImportError:
    py7zr = None  # type: ignore

try:
    import zstandard as zstd  # type: ignore
except ImportError:
    zstd = None  # type: ignore

try:
    import brotli  # type: ignore
except ImportError:
    brotli = None  # type: ignore

try:
    import lz4.frame as lz4frame  # type: ignore
except ImportError:
    lz4frame = None  # type: ignore

DEFAULT_JOBS: int = 8
DEFAULT_TIMEOUT: int = 300
CHUNK: int = 1024 * 1024

CLI_COMMANDS: dict[str, list[str]] = {
    ".7z": ["7z", "x", "-y"],
    ".zip": ["unzip", "-o"],
    ".rar": ["unrar", "x", "-y"],
    ".tar": ["tar", "-xf"],
    ".tar.gz": ["tar", "-xzf"],
    ".tgz": ["tar", "-xzf"],
    ".tar.bz2": ["tar", "-xjf"],
    ".tbz2": ["tar", "-xjf"],
    ".tar.xz": ["tar", "-xJf"],
    ".txz": ["tar", "-xJf"],
    ".gz": ["gunzip", "-f"],
    ".bz2": ["bunzip2", "-f"],
    ".xz": ["unxz", "-f"],
    ".lz4": ["lz4", "-d", "-f"],
    ".lzma": ["unlzma", "-f"],
    ".zst": ["unzstd", "-f"],
    ".cab": ["cabextract"],
    ".arj": ["arj", "x", "-y"],
    ".ace": ["unace", "x"],
}

ALL_EXTENSIONS: tuple[str, ...] = tuple(
    sorted(
        {
            ".tar.gz",
            ".tar.bz2",
            ".tar.xz",
            ".tar.zst",
            ".tar.br",
            ".tar.lz4",
            ".tgz",
            ".tbz2",
            ".txz",
            ".whl",
            ".7z",
            ".zip",
            ".rar",
            ".tar",
            ".cab",
            ".arj",
            ".ace",
            ".gz",
            ".bz2",
            ".xz",
            ".lz4",
            ".lzma",
            ".zst",
            ".br",
        },
        key=len,
        reverse=True,
    )
)


@dataclass
class ExtractResult:
    archive_path: Path
    status: str = "failed"  # 'success' | 'failed' | 'skipped'
    output_dir: Optional[Path] = None
    extracted_files: int = 0
    extracted_size: int = 0
    extraction_time: float = 0.0
    original_size: int = 0
    error_message: str = ""

    def __str__(self) -> str:
        mb = self.original_size / (1024 * 1024)
        icon = {"success": "✓", "failed": "✗", "skipped": "○"}.get(self.status, "?")
        out = f"{icon} {self.archive_path.name} [{mb:.1f}MB] - {self.status}"
        if self.status == "success":
            out += f" ({self.extracted_files} files, {self.extraction_time:.1f}s)"
            if self.output_dir:
                out += f" → {self.output_dir.name}"
        elif self.status == "failed" and self.error_message:
            out += f" - {self.error_message}"
        return out


def count_files(p: Path) -> int:
    try:
        return sum(1 for f in rglob(p, "*") if f.is_file())
    except Exception:
        return 0


def dir_size(p: Path) -> int:
    try:
        return sum(f.stat().st_size for f in rglob(p, "*") if f.is_file())
    except Exception:
        return 0


def unique_dir(p: Path) -> Path:
    if not p.exists():
        return p
    i = 1
    while True:
        q = p.with_name(f"{p.name}_{i}")
        if not q.exists():
            return q
        i += 1


def strip_version(stem: str) -> str:
    parts = stem.replace(".whl", "").split("-")
    for i, part in enumerate(parts):
        if part and part[0].isdigit():
            return "-".join(parts[:i])
    return parts[0]


def detect_extension(path: Path) -> Optional[str]:
    name = path.name.lower()
    if name.endswith(".whl"):
        return ".whl"
    if name.endswith(".br"):
        return ".br"
    if name.endswith(".tar.lz4"):
        return ".tar.lz4"
    for ext in sorted(CLI_COMMANDS.keys(), key=len, reverse=True):
        if name.endswith(ext):
            return ext
    return None


@contextlib.contextmanager
def _open_decompressor(path: Path, kind: str) -> Iterator:
    if kind == "gz":
        with gzip.open(path, "rb") as f:
            yield f
    elif kind == "bz2":
        with bz2.open(path, "rb") as f:
            yield f
    elif kind == "xz":
        with lzma.open(path, "rb") as f:
            yield f
    elif kind == "zst":
        if zstd is None:
            raise RuntimeError("zstandard is not installed")
        with open(path, "rb") as raw, zstd.ZstdDecompressor().stream_reader(raw) as f:
            yield f
    elif kind == "br":
        if brotli is None:
            raise RuntimeError("brotli is not installed")

        yield io.BytesIO(brotli.decompress(path.read_bytes()))
    elif kind == "lz4":
        if lz4frame is None:
            raise RuntimeError("lz4 is not installed")
        with lz4frame.open(path, "rb") as f:
            yield f
    else:
        raise ValueError(f"unknown compression kind: {kind}")


def _decompress_stream(src: Path, dst: Path, kind: str) -> None:
    with _open_decompressor(src, kind) as f, open(dst, "wb") as o:
        shutil.copyfileobj(f, o, CHUNK)


def _safe_extract_tar(tar: tarfile.TarFile, dest: Path) -> None:
    try:
        tar.extractall(path=dest, filter="data")
    except TypeError:
        tar.extractall(path=dest)


def _extract_tar_python(archive: Path, dest: Path) -> None:
    name = archive.name.lower()
    dest.mkdir(parents=True, exist_ok=True)

    for sfx, kind in ((".tar.zst", "zst"), (".tar.br", "br"), (".tar.lz4", "lz4")):
        if name.endswith(sfx):
            with tempfile.NamedTemporaryFile(suffix=".tar", delete=False) as tf:
                tmp = Path(tf.name)
            try:
                _decompress_stream(archive, tmp, kind)
                with tarfile.open(tmp, "r:") as tar:
                    _safe_extract_tar(tar, dest)
            finally:
                tmp.unlink(missing_ok=True)
            return

    if name.endswith((".tar.gz", ".tgz")):
        mode = "r:gz"
    elif name.endswith((".tar.bz2", ".tbz2")):
        mode = "r:bz2"
    elif name.endswith((".tar.xz", ".txz")):
        mode = "r:xz"
    elif name.endswith(".tar"):
        mode = "r:"
    else:
        raise ValueError(f"not a tar: {archive.name}")

    with tarfile.open(archive, mode) as tar:
        _safe_extract_tar(tar, dest)


def extract_with_python(archive: Path, dest: Path) -> None:
    import zipfile

    name = archive.name.lower()
    dest.mkdir(parents=True, exist_ok=True)

    tar_suffixes = (
        ".tar",
        ".tar.gz",
        ".tgz",
        ".tar.bz2",
        ".tbz2",
        ".tar.xz",
        ".txz",
        ".tar.zst",
        ".tar.br",
        ".tar.lz4",
    )
    if name.endswith(tar_suffixes):
        _extract_tar_python(archive, dest)
        return

    if name.endswith((".zip", ".whl")):
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(path=dest)
        return

    if name.endswith(".7z"):
        if py7zr is None:
            raise RuntimeError("py7zr is not installed")
        with py7zr.SevenZipFile(archive, mode="r") as sz:
            sz.extractall(path=dest)
        return

    for ext, kind in (
        (".gz", "gz"),
        (".bz2", "bz2"),
        (".xz", "xz"),
        (".lzma", "xz"),
        (".zst", "zst"),
        (".br", "br"),
        (".lz4", "lz4"),
    ):
        if name.endswith(ext):
            out_name = archive.name[: -len(ext)]
            _decompress_stream(archive, dest / out_name, kind)
            return

    raise ValueError(f"python engine does not support: {archive.name}")


def extract_with_external(archive: Path, dest: Path, cwd: Path) -> None:
    ext = detect_extension(archive)
    if not ext or ext not in CLI_COMMANDS:
        raise ValueError(f"no external tool for: {archive.name}")

    cmd = list(CLI_COMMANDS[ext])
    tool = cmd[0]
    if shutil.which(tool) is None:
        raise RuntimeError(f"tool '{tool}' not found in PATH")

    dest.mkdir(parents=True, exist_ok=True)

    if ext == ".7z":
        cmd += [f"-o{dest}", str(archive)]
        subprocess.run(cmd, capture_output=True, text=True, check=True, cwd=cwd, timeout=DEFAULT_TIMEOUT)
        return

    if ext == ".zip":
        cmd += [str(archive), "-d", str(dest)]
        subprocess.run(cmd, capture_output=True, text=True, check=True, cwd=cwd, timeout=DEFAULT_TIMEOUT)
        return

    if ext in (".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz"):
        cmd += ["-C", str(dest), str(archive)]
        subprocess.run(cmd, capture_output=True, text=True, check=True, cwd=cwd, timeout=DEFAULT_TIMEOUT)
        return

    if ext == ".rar":
        cmd += [str(archive), str(dest)]
        subprocess.run(cmd, capture_output=True, text=True, check=True, cwd=cwd, timeout=DEFAULT_TIMEOUT)
        return

    if ext in (".gz", ".bz2", ".xz", ".lzma", ".zst", ".lz4"):
        local = dest / archive.name
        shutil.copy2(archive, local)
        cmd.append(local.name)
        try:
            subprocess.run(cmd, cwd=dest, capture_output=True, text=True, check=True, timeout=DEFAULT_TIMEOUT)
        finally:
            local.unlink(missing_ok=True)
        return

    cmd.append(str(archive))
    if dest != cwd:
        cmd.append(str(dest))
    subprocess.run(cmd, capture_output=True, text=True, check=True, cwd=cwd, timeout=DEFAULT_TIMEOUT)


def _try_extract(archive: Path, dest: Path, engine: str) -> None:
    if engine == "python":
        extract_with_python(archive, dest)
    elif engine == "external":
        extract_with_external(archive, dest, archive.parent)
    elif engine == "auto":
        errs: list[str] = []
        try:
            extract_with_python(archive, dest)
            return
        except Exception as e:
            errs.append(f"python: {e}")
        try:
            extract_with_external(archive, dest, archive.parent)
            return
        except Exception as e:
            errs.append(f"external: {e}")
        raise RuntimeError(" | ".join(errs))
    else:
        raise ValueError(f"unknown engine: {engine}")


def should_use_subdir(archive: Path) -> bool:
    import zipfile

    name = archive.name.lower()

    for ext in (".gz", ".bz2", ".xz", ".lz4", ".lzma", ".zst", ".br"):
        if name.endswith(ext) and ".tar." not in name:
            return True

    try:
        if name.endswith(".zip"):
            with zipfile.ZipFile(archive) as zf:
                names = zf.namelist()
        elif name.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz")):
            with tarfile.open(archive, "r:*") as tar:
                names = tar.getnames()
        else:
            return False
        parts = [Path(n).parts for n in names if n]
        if not parts:
            return False
        roots = {p[0] for p in parts}
        return len(roots) == 1 and any(len(p) > 1 for p in parts)
    except Exception:
        return False


def check_integrity(archive: Path) -> tuple[bool, str]:
    import zipfile

    name = archive.name.lower()
    try:
        if name.endswith((".zip", ".whl")):
            if not zipfile.is_zipfile(archive):
                return False, f"Invalid zip: {archive.name}"
            with zipfile.ZipFile(archive) as zf:
                bad = zf.testzip()
                if bad is not None:
                    return False, f"Corrupted: {archive.name} (bad member {bad})"
            return True, f"Valid: {archive.name}"

        if name.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz")):
            if not tarfile.is_tarfile(archive):
                return False, f"Invalid tar: {archive.name}"
            with tarfile.open(archive, "r:*") as tar:
                tar.getmembers()
            return True, f"Valid: {archive.name}"

        if name.endswith(".tar.zst"):
            with _open_decompressor(archive, "zst") as f:
                while f.read(CHUNK):
                    pass
            return True, f"Valid: {archive.name}"

        if name.endswith(".tar.br"):
            with _open_decompressor(archive, "br") as f:
                while f.read(CHUNK):
                    pass
            return True, f"Valid: {archive.name}"

        if name.endswith(".7z"):
            if py7zr is None:
                return False, f"py7zr not installed: {archive.name}"
            with py7zr.SevenZipFile(archive) as sz:
                sz.getnames()
            return True, f"Valid: {archive.name}"

        for ext, kind in (
            (".gz", "gz"),
            (".bz2", "bz2"),
            (".xz", "xz"),
            (".zst", "zst"),
            (".br", "br"),
            (".lz4", "lz4"),
        ):
            if name.endswith(ext):
                with _open_decompressor(archive, kind) as f:
                    while f.read(CHUNK):
                        pass
                return True, f"Valid: {archive.name}"
    except Exception as e:
        return False, f"Corrupted: {archive.name} ({e})"

    return True, f"Skipped check: {archive.name}"


def find_archives(roots: Iterable[Path], recursive: bool, formats: Optional[set[str]] = None) -> list[Path]:
    exts = formats if formats else set(ALL_EXTENSIONS)

    ordered = sorted(exts, key=len, reverse=True)

    found: list[Path] = []
    seen: set[Path] = set()
    for root in roots:
        root = Path(root)
        if root.is_file():
            found.append(root)
            continue
        if not root.is_dir():
            continue
        it = rglob(root, "*") if recursive else root.iterdir()
        for p in it:
            if not p.is_file():
                continue
            low = p.name.lower()
            if any(low.endswith(e) for e in ordered):
                if p not in seen:
                    found.append(p)
                    seen.add(p)
    return sorted(found)


# 'flat' | 'stem' | 'versioned'
def extract_one(
    archive: Path,
    *,
    engine: str = "auto",
    keep: bool = False,
    dry_run: bool = False,
    organize: str = "flat",
    out_dir: Optional[Path] = None,
    single_file_subdir: bool = False,
    subdir_truncate: int = 0,
    quiet: bool = False,
) -> ExtractResult:
    start = time.time()
    size = archive.stat().st_size if archive.exists() else 0
    res = ExtractResult(archive_path=archive, original_size=size)

    if not archive.exists():
        res.error_message = "file not found"
        res.extraction_time = time.time() - start
        return res

    if dry_run:
        res.status = "success"
        res.extraction_time = time.time() - start
        if not quiet:
            print(f"[DRY RUN] would extract: {archive.name}")
        return res

    parent = archive.parent
    stem = archive.stem
    if subdir_truncate > 0:
        stem = stem[:subdir_truncate]

    use_subdir = False
    if organize == "flat":
        if single_file_subdir and should_use_subdir(archive):
            dest = parent / stem
            use_subdir = True
        else:
            dest = out_dir or parent
    elif organize == "stem":
        dest = parent / stem
        use_subdir = True
    elif organize == "versioned":
        dest = unique_dir(parent / strip_version(archive.stem))
        use_subdir = True
    else:
        dest = out_dir or parent

    try:
        _try_extract(archive, dest, engine)
    except Exception as e:
        res.status = "failed"
        msg = str(e)
        res.error_message = msg.splitlines()[0][:200] if msg else type(e).__name__
        res.extraction_time = time.time() - start
        return res

    res.status = "success"
    res.output_dir = dest if use_subdir else None
    res.extracted_files = count_files(dest if use_subdir else parent)
    res.extracted_size = dir_size(dest if use_subdir else parent)

    if not keep:
        try:
            archive.unlink()
        except OSError as e:
            res.error_message = f"extracted, but couldn't remove original: {e}"

    res.extraction_time = time.time() - start
    return res


def _worker(payload: tuple[Path, dict]) -> ExtractResult:
    archive, opts = payload
    return extract_one(archive, **opts)


def _parse_formats(s: Optional[str]) -> Optional[set[str]]:
    if not s:
        return None
    out: set[str] = set()
    for tok in s.split(","):
        tok = tok.strip().lower()
        if not tok:
            continue
        if not tok.startswith("."):
            tok = "." + tok
        out.add(tok)
    return out


def _summary(results: Sequence[ExtractResult], elapsed: float, *, quiet: bool) -> None:
    ok = sum(1 for r in results if r.status == "success")
    fail = sum(1 for r in results if r.status == "failed")
    skip = sum(1 for r in results if r.status == "skipped")
    if quiet:
        return
    print("\n" + "=" * 40)
    print("SUMMARY")
    print("=" * 40)
    print(f"Total: {len(results)}")
    print(f"✓ Success: {ok}")
    print(f"✗ Failed : {fail}")
    print(f"○ Skipped: {skip}")
    print(f"Time    : {elapsed:.1f}s")


def cmd_extract(args: argparse.Namespace) -> int:
    roots = [Path(p) for p in (args.paths or ["."])]
    formats = _parse_formats(args.formats)

    archives = find_archives(roots, args.recursive, formats)
    if not archives:
        print("No archives found.")
        return 0

    if args.integrity_check:
        valid: list[Path] = []
        for a in archives:
            ok, msg = check_integrity(a)
            if not args.quiet:
                print(("✓ " if ok else "✗ ") + msg)
            if ok:
                valid.append(a)
        archives = valid
        if not archives:
            print("No valid archives to extract.")
            return 0

    if not args.quiet:
        print(
            f"Processing {len(archives)} archive(s)  engine={args.engine}  jobs={args.jobs}  organize={args.organize}"
        )

    opts = dict(
        engine=args.engine,
        keep=args.keep,
        dry_run=args.dry_run,
        organize=args.organize,
        out_dir=Path(args.output_dir) if args.output_dir else None,
        single_file_subdir=args.single_file_subdir,
        subdir_truncate=args.subdir_truncate,
        quiet=args.quiet,
    )

    start = time.time()
    results: list[ExtractResult]
    if args.jobs == 1 or len(archives) == 1:
        results = [extract_one(a, **opts) for a in archives]
    else:
        jobs = args.jobs if args.jobs > 0 else min(len(archives), mp.cpu_count())
        with mp.Pool(processes=jobs) as pool:
            results = pool.map(_worker, [(a, opts) for a in archives])
    elapsed = time.time() - start

    for r in results:
        line = str(r)
        if r.status == "failed":
            print(line, file=sys.stderr)
        else:
            print(line)
    _summary(results, elapsed, quiet=args.quiet)
    return 0 if all(r.status != "failed" for r in results) else 1


def fix_misextracted(root: Path, do_fix: bool, verbose: bool) -> int:
    count = 0
    dirs = sorted((p for p in rglob(root, "*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True)
    for d in dirs:
        try:
            entries = list(d.iterdir())
        except OSError:
            continue
        if len(entries) != 1:
            continue
        f = entries[0]
        if not f.is_file() or f.name != d.name:
            continue
        count += 1
        tag = "[FIX]" if do_fix else "[DRY]"
        if verbose or not do_fix:
            print(f"{tag} {d}/  →  file {f.name}")
        if not do_fix:
            continue
        try:
            tmp = d.parent / (d.name + ".fixtmp")
            if tmp.exists():
                shutil.rmtree(tmp, ignore_errors=True)
            shutil.move(str(d), str(tmp))
            shutil.move(str(tmp / d.name), str(d.parent / d.name))
            tmp.rmdir()
        except Exception as e:
            print(f"Failed to fix {d}: {e}", file=sys.stderr)
    return count


def cmd_fix(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    if not root.exists():
        print(f"Error: {root} does not exist", file=sys.stderr)
        return 1
    print(f"Scanning {root}")
    if not args.fix:
        print("DRY RUN — pass --fix to apply changes\n")
    n = fix_misextracted(root, do_fix=args.fix, verbose=args.verbose)
    print(f"\nSummary: {n} issue(s) {'fixed' if args.fix else 'found'}.")
    return 0


def cmd_whl(args: argparse.Namespace) -> int:
    import zipfile

    roots = [Path(p) for p in (args.paths or ["."])]
    wheels: list[Path] = []
    for r in roots:
        if r.is_file() and r.suffix == ".whl":
            wheels.append(r)
        elif r.is_dir():
            wheels.extend(r.glob("*.whl"))
    if not wheels:
        print("No .whl files found.")
        return 0

    start = time.time()
    ok = 0
    fail = 0
    for w in wheels:
        try:
            dest = w.parent / strip_version(w.name)
            dest.mkdir(exist_ok=True)
            with zipfile.ZipFile(w) as zf:
                zf.extractall(dest)
            if not args.keep:
                w.unlink()
            ok += 1
            print(f"✓ {w.name} → {dest.name}/")
        except Exception as e:
            fail += 1
            print(f"✗ {w.name}: {e}", file=sys.stderr)

    if not args.quiet:
        print(f"\nDone: {ok} extracted, {fail} failed, {time.time() - start:.1f}s")
    return 0 if fail == 0 else 1


def cmd_check(args: argparse.Namespace) -> int:
    roots = [Path(p) for p in (args.paths or ["."])]
    archives = find_archives(roots, args.recursive, _parse_formats(args.formats))
    if not archives:
        print("No archives found.")
        return 0

    start = time.time()
    fail = 0
    for a in archives:
        ok, msg = check_integrity(a)
        stream = sys.stdout if ok else sys.stderr
        print(("✓ " if ok else "✗ ") + msg, file=stream)
        if not ok:
            fail += 1

    if not args.quiet:
        print(
            f"\nChecked {len(archives)} archive(s) in {time.time() - start:.1f}s "
            f"— {len(archives) - fail} valid, {fail} invalid."
        )
    return 0 if fail == 0 else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="archive_tool.py",
        description="Unified archive extractor / fixer / checker.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  archive_tool.py extract .\n"
            "  archive_tool.py extract -r --engine python .\n"
            "  archive_tool.py extract -k -n file.zip\n"
            "  archive_tool.py extract --organize stem .\n"
            "  archive_tool.py extract --integrity-check -r .\n"
            "  archive_tool.py fix --fix .\n"
            "  archive_tool.py whl .\n"
            "  archive_tool.py check -r .\n"
        ),
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    pe = sub.add_parser("extract", help="Extract archives.")
    pe.add_argument("paths", nargs="*", default=["."], help="Files or directories to process (default: cwd).")
    pe.add_argument("-r", "--recursive", action="store_true", help="Recurse into directories.")
    pe.add_argument(
        "-e",
        "--engine",
        choices=("auto", "python", "external"),
        default="auto",
        help="Extraction backend (default: auto = try python, fall back to CLI tools).",
    )
    pe.add_argument("-k", "--keep", action="store_true", help="Keep the original archive after extraction.")
    pe.add_argument("-n", "--dry-run", action="store_true", help="Only print what would be done.")
    pe.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=DEFAULT_JOBS,
        help=f"Parallel workers (default: {DEFAULT_JOBS}; 1 = no pooling).",
    )
    pe.add_argument(
        "--organize",
        choices=("flat", "stem", "versioned"),
        default="flat",
        help="flat = extract next to the archive; "
        "stem = subdir named after archive stem; "
        "versioned = stem with version stripped (whl-style).",
    )
    pe.add_argument(
        "--single-file-subdir",
        action="store_true",
        help="ar_extract.py behaviour: only create a subdir when the "
        "archive's contents share a single top-level directory.",
    )
    pe.add_argument(
        "--subdir-truncate",
        type=int,
        default=0,
        metavar="N",
        help="Truncate subdir names to first N characters (subdir.py uses 8).",
    )
    pe.add_argument(
        "--formats", type=str, default=None, help="Comma-separated extensions to process (e.g. .tar.gz,.zip)."
    )
    pe.add_argument("--integrity-check", action="store_true", help="Validate each archive before extracting.")
    pe.add_argument("-o", "--output-dir", default=None, help="Force a single output directory (overrides --organize).")
    pe.add_argument("-q", "--quiet", action="store_true", help="Suppress progress and summary output.")
    pe.set_defaults(func=cmd_extract)

    pf = sub.add_parser("fix", help="Fix mis-extracted dir/file name collisions.")
    pf.add_argument("root", nargs="?", default=".", help="Root directory to scan (default: cwd).")
    pf.add_argument("--fix", action="store_true", help="Actually apply fixes (default is a dry-run).")
    pf.add_argument("-v", "--verbose", action="store_true", help="Print every candidate.")
    pf.set_defaults(func=cmd_fix)

    pw = sub.add_parser("whl", help="Extract .whl wheels into version-stripped dirs.")
    pw.add_argument("paths", nargs="*", default=["."], help="Directories or .whl files (default: cwd).")
    pw.add_argument("-k", "--keep", action="store_true", help="Keep the .whl files after extraction.")
    pw.add_argument("-q", "--quiet", action="store_true", help="Suppress summary output.")
    pw.set_defaults(func=cmd_whl)

    pc = sub.add_parser("check", help="Integrity-check archives without extracting.")
    pc.add_argument("paths", nargs="*", default=["."], help="Files or directories to scan (default: cwd).")
    pc.add_argument("-r", "--recursive", action="store_true", help="Recurse into directories.")
    pc.add_argument("--formats", type=str, default=None, help="Comma-separated extensions to check.")
    pc.add_argument("-q", "--quiet", action="store_true", help="Suppress summary output.")
    pc.set_defaults(func=cmd_check)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    mp.freeze_support()
    raise SystemExit(main())
