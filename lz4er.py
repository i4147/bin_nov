#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a subcommand-driven LZ4 compression tool for Termux that compresses files to .lz4 (single-shot, or chunked parallel for large files) and folders to .tar.lz4, decompresses both, honors skip/size/keep rules, and prints per-item plus summary statistics.

## Goal
Reduce disk usage in place: `lz4er compress [paths...]` converts files to <name>.lz4 and directories to <name>.tar.lz4 (deleting originals unless --keep); `lz4er decompress [paths...]` reverses both forms (deleting the archive on success). Default path is the current directory. `main(argv) -> int` returns 0 when no errors occurred, 1 when any item errored, 130 on KeyboardInterrupt (which prints "Interrupted by user." to stderr); entry `raise SystemExit(main())`.

## Interface
Constants: DEFAULT_SKIP_EXT = {".gz", ".br", ".xz", ".zst", ".bz2", ".zip", ".whl", ".lz4", ".7z", ".rar"}; DEFAULT_MIN_SIZE = 1024; DEFAULT_CHUNK_SIZE = 32768; DEFAULT_CHUNK_THRESHOLD = 524288; DEFAULT_LEVEL = 3; BLOCK_SIZE_MAX = lz4.frame.BLOCKSIZE_MAX4MB. `_RGLIB_SKIP_DIRS` is the standard heavy-dir skip set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

Functions:
- `rglob(root, pattern="*", skip_dirs=None)` — os.scandir-based recursive fnmatch walker; skips symlinks (never followed) and skip_dirs (default the constant); unscannable dirs silently ignored; slashed patterns delegate to pathlib rglob.
- `_compress_bytes(data: bytes, level: int, block_size: int, checksum: bool) -> bytes` — lz4.frame.compress with compression_level=level, block_size=block_size, block_linked=True, content_checksum=checksum.
- `_chunk_worker(args)` — unpacks (data, level, block_size, checksum) and returns compressed bytes (top-level function so it is picklable for a process pool).
- `compress_file(src: Path, dst: Path, *, level, workers, chunk_size, chunk_threshold, checksum=True, block_size=BLOCK_SIZE_MAX) -> bool` — stat the source (OSError -> False); empty file -> False. If size is below chunk_threshold or workers <= 1, compress whole bytes and write dst via atomic_write. Otherwise split into ceil(size/chunk_size) chunks read from the file, compress them in a ProcessPoolExecutor with max_workers=workers via ex.map, and write the concatenated compressed chunks to dst in order. Any failure prints "  ! Failed to compress src: reason" to stderr, removes a partial dst, and returns False.
- `tar_compress_folder(folder: Path, *, level, checksum, block_size, keep) -> tuple[bool, str]` — destination is sibling <folder.name>.tar.lz4; existing destination returns (False, skip message). Tars the folder into an in-memory buffer with arcname=folder.name, LZ4-compresses the tar bytes, atomic_writes the destination, rmtree's the folder unless keep, and returns (True, "name: before -> after" sizes). Failures remove a partial destination and return (False, error message).
- `tar_decompress(archive: Path) -> tuple[bool, str]` — requires the .tar.lz4 suffix (else skip message); refuses if the extraction directory already exists; decompresses with lz4.frame.decompress and extracts into the archive's parent using tarfile extractall with filter="data", falling back to plain extractall on TypeError (older interpreters); unlinks the archive on success and returns (True, "archive -> dir/"); failures return (False, message).
- `plain_decompress(archive: Path) -> tuple[bool, str]` — target is archive.with_suffix(""); empty archive is skipped; decompressed bytes are atomic-written to the target and the archive unlinked; message reports compressed -> decompressed sizes; failures return (False, message).
- `_should_skip_file(p: Path, skip_ext: set, min_size: int) -> bool` — skip symlinks/non-files, lowercase suffix in skip_ext, any name containing ".tar.", stat failure, or size below min_size.
- `cmd_compress(args) -> int` and `cmd_decompress(args) -> int` — see Behavior.
- `build_parser() -> argparse.ArgumentParser` — prog "merged.py", description "Unified LZ4 compression tool (consolidates lz5.py, lzer.py, lzr.py).", RawDescriptionHelpFormatter, required subparsers with dest "command" and set_defaults(func=...):
  - compress: positional `paths` nargs="*" default ["."]; `-m/--mode` choices auto|files|folders default auto; `-l/--level` int default DEFAULT_LEVEL; `-M/--min-size` int default DEFAULT_MIN_SIZE; `-c/--chunk-size` int default DEFAULT_CHUNK_SIZE; `-C/--chunk-threshold` int default DEFAULT_CHUNK_THRESHOLD; `-r/--recursive` store_true; `-k/--keep` store_true; `-s/--skip-ext` nargs="*" default None; `-n/--no-checksum` store_true.
  - decompress: positional `paths` nargs="*" default ["."]; `-R/--recursive` store_true.
- `main(argv: list[str] | None = None) -> int` — parse, dispatch to args.func, translate KeyboardInterrupt to 130.

## Behavior and Invariants
- compress, per root path: nonexistent -> stderr note and continue. A file root is processed as a file unless mode is folders. A directory root in mode folders compresses each immediate non-symlink subdirectory (sorted) as .tar.lz4; in mode files compresses files via rglob when --recursive else iterdir (sorted, non-symlinks); in auto mode iterates the top level (sorted, non-symlinks), sending dirs to the folder path and files to the file path.
- Per-file compression rules in order: skip-file checks; destination <name>.lz4 already exists -> skip message; compression failure -> error count; if the compressed file is not smaller than the original it is deleted and counted as "no space saved"; otherwise the original is unlinked unless --keep, a "+" line reports sizes and percent saved, and before/after totals accumulate.
- Per-folder compression prints "+" or "-" lines from tar_compress_folder and counts ok/skip.
- Summary: a 40-character separator line, "Compressed: ok  skipped: skip  errors: err"; when any bytes were saved, a total line with overall percent saved and bytes freed. Exit 0 only when errors is zero.
- decompress: file root -> that one file; directory root -> rglob "*.lz4" when --recursive else top-level glob, sorted, non-symlinks. Names ending .tar.lz4 use tar_decompress, other .lz4 names use plain_decompress; ok lines count as success, others as errors (skips counted as errors here). Summary separator plus "Decompressed: ok  errors: err"; exit 0 only when no errors.
- Never follows symlinks; never overwrites an existing destination or extraction directory; all completed outputs are written atomically (dh.atomic_write) so a crash leaves no partial file.

## Constraints
- Stdlib: argparse, contextlib, fnmatch (fnmatchcase), io, os, pathlib, shutil, sys, typing (TYPE_CHECKING, Any), tarfile and concurrent.futures imported inside functions (ProcessPoolExecutor in compress_file; tarfile in the tar helpers).
- External `dh` (device-side helper lib): `MAX_WORKERS` (int worker count used as the compress_file parallelism), `atomic_write(path, bytes)` (temp file plus rename), `fsz(n)` (format a byte count as a compact human-readable string for all size reports). Third-party `lz4.frame` — compress(data, compression_level, block_size, block_linked, content_checksum) and decompress(bytes) as used above; note chunked files are stored as concatenated independent LZ4 frames written in input order.
- Style: shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`; module docstring describing modes, options and examples.

## Known Issues
- User-supplied --skip-ext values were compared verbatim against Path.suffix, so extensions passed without a leading dot (e.g. "zip") never matched anything. The fixed behavior normalizes every skip token to lowercase with a leading dot before comparison.
"""

from __future__ import annotations
import argparse
import contextlib
from fnmatch import fnmatchcase
import io
import os
from pathlib import Path
import shutil
import sys
from typing import TYPE_CHECKING, Any

from dh import MAX_WORKERS, atomic_write, fsz
import lz4.frame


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


DEFAULT_SKIP_EXT: set[str] = {".gz", ".br", ".xz", ".zst", ".bz2", ".zip", ".whl", ".lz4", ".7z", ".rar"}
DEFAULT_MIN_SIZE: int = 1024
DEFAULT_CHUNK_SIZE: int = 32768
DEFAULT_CHUNK_THRESHOLD: int = 524288
DEFAULT_LEVEL: int = 3
# lz4 removed the old `BLOCKSIZE_MAX` alias; the 4 MB variant is the maximum.
BLOCK_SIZE_MAX: int = lz4.frame.BLOCKSIZE_MAX4MB


def _compress_bytes(data: bytes, level: int, block_size: int, checksum: bool) -> bytes:
    return lz4.frame.compress(
        data, compression_level=level, block_size=block_size, block_linked=True, content_checksum=checksum
    )


def _chunk_worker(args: tuple[Any, int, int, bool]):
    data, level, block_size, checksum = args
    return _compress_bytes(data, level, block_size, checksum)


def compress_file(
    src: Path,
    dst: Path,
    *,
    level: int,
    workers: int,
    chunk_size: int,
    chunk_threshold: int,
    checksum: bool = True,
    block_size: int = BLOCK_SIZE_MAX,
) -> bool:

    from concurrent.futures import ProcessPoolExecutor

    try:
        size = src.stat().st_size
    except OSError:
        return False
    if size == 0:
        return False
    try:
        if size < chunk_threshold or workers <= 1:
            atomic_write(dst, _compress_bytes(src.read_bytes(), level, block_size, checksum))
            return True
        n = (size + chunk_size - 1) // chunk_size
        with src.open("rb") as f:
            chunks = [f.read(chunk_size) for _ in range(n)]
        with ProcessPoolExecutor(max_workers=workers) as ex:
            results = list(ex.map(_chunk_worker, [(c, level, block_size, checksum) for c in chunks]))
        with dst.open("wb") as o:
            for r in results:
                o.write(r)
        return True
    except Exception as e:
        print(f"  ! Failed to compress {src}: {e}", file=sys.stderr)
        if dst.exists():
            with contextlib.suppress(OSError):
                dst.unlink()
        return False


def tar_compress_folder(folder: Path, *, level: int, checksum: bool, block_size: int, keep: bool) -> tuple[bool, str]:

    import tarfile

    dst = folder.parent / (folder.name + ".tar.lz4")
    if dst.exists():
        return False, f"Skipped {folder.name}: {dst.name} already exists"
    try:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tf:
            tf.add(str(folder), arcname=folder.name)
        raw = buf.getvalue()
        comp = _compress_bytes(raw, level, block_size, checksum)
        atomic_write(dst, comp)
        if not keep:
            shutil.rmtree(folder)
        return True, f"{folder.name}: {fsz(len(raw))} -> {fsz(len(comp))}"
    except Exception as e:
        if dst.exists():
            with contextlib.suppress(OSError):
                dst.unlink()
        return False, f"Error compressing {folder.name}: {e}"


def tar_decompress(archive: Path) -> tuple[bool, str]:

    import tarfile

    name = archive.name
    if not name.endswith(".tar.lz4"):
        return False, f"Skipped {name}: not a .tar.lz4 file"
    stem = name[: -len(".tar.lz4")]
    target = archive.parent / stem
    if target.exists():
        return False, f"Skipped {name}: {target.name}/ already exists"
    try:
        data = lz4.frame.decompress(archive.read_bytes())
        with tarfile.open(fileobj=io.BytesIO(data), mode="r") as tf:
            try:
                tf.extractall(path=str(archive.parent), filter="data")
            except TypeError:
                tf.extractall(path=str(archive.parent))
        archive.unlink()
        return True, f"{name} -> {target.name}/"
    except Exception as e:
        return False, f"Failed to extract {name}: {e}"


def plain_decompress(archive: Path) -> tuple[bool, str]:

    target = archive.with_suffix("")
    try:
        data = archive.read_bytes()
        if not data:
            return False, f"Skipped {archive.name}: empty file"
        out = lz4.frame.decompress(data)
        atomic_write(target, out)
        archive.unlink()
        return True, f"{archive.name}: {fsz(len(data))} -> {fsz(len(out))}"
    except Exception as e:
        return False, f"Failed to decompress {archive.name}: {e}"


def _should_skip_file(p: Path, skip_ext: set, min_size: int) -> bool:
    if p.is_symlink() or not p.is_file():
        return True
    if p.suffix.lower() in skip_ext:
        return True
    if ".tar." in p.name:
        return True
    try:
        return p.stat().st_size < min_size
    except OSError:
        return True


def cmd_compress(args: argparse.Namespace) -> int:

    skip_ext = {"." + e.lower().lstrip(".") for e in (args.skip_ext or DEFAULT_SKIP_EXT)}
    checksum = not args.no_checksum
    block_size = BLOCK_SIZE_MAX
    stats = {"ok": 0, "skip": 0, "err": 0, "before": 0, "after": 0}

    def _do_file(f: Path) -> None:

        if _should_skip_file(f, skip_ext, args.min_size):
            return
        dst = f.parent / (f.name + ".lz4")
        if dst.exists():
            print(f"  - Skipped {f.name}: {dst.name} already exists")
            stats["skip"] += 1
            return
        try:
            orig = f.stat().st_size
        except OSError:
            return
        if not compress_file(
            f,
            dst,
            level=args.level,
            workers=MAX_WORKERS,
            chunk_size=args.chunk_size,
            chunk_threshold=args.chunk_threshold,
            checksum=checksum,
            block_size=block_size,
        ):
            stats["err"] += 1
            return
        new = dst.stat().st_size
        if new >= orig:
            dst.unlink()
            print(f"  - Skipped {f.name}: no space saved")
            stats["skip"] += 1
            return
        if not args.keep:
            f.unlink()
        pct = (orig - new) / orig * 100
        print(f"  + {f.name}: {fsz(orig)} -> {fsz(new)} ({pct:.1f}% saved)")
        stats["ok"] += 1
        stats["before"] += orig
        stats["after"] += new

    def _do_folder(d: Path) -> None:
        ok, msg = tar_compress_folder(d, level=args.level, checksum=checksum, block_size=block_size, keep=args.keep)
        if ok:
            print(f"  + {msg}")
            stats["ok"] += 1
        else:
            print(f"  - {msg}")
            stats["skip"] += 1

    for root_str in args.paths:
        root = Path(root_str).resolve()
        if not root.exists():
            print(f"Skipped {root}: not found", file=sys.stderr)
            continue
        if root.is_file():
            if args.mode != "folders":
                _do_file(root)
            continue
        if not root.is_dir():
            continue
        if args.mode == "folders":
            for d in sorted(root.iterdir()):
                if d.is_dir() and not d.is_symlink():
                    _do_folder(d)
        elif args.mode == "files":
            it = rglob(root, "*") if args.recursive else root.iterdir()
            for f in sorted(p for p in it if p.is_file() and not p.is_symlink()):
                _do_file(f)
        else:
            for p in sorted(root.iterdir()):
                if p.is_symlink():
                    continue
                if p.is_dir():
                    _do_folder(p)
                elif p.is_file():
                    _do_file(p)
    print(f"\n{'=' * 40}")
    print(f"Compressed: {stats['ok']}  skipped: {stats['skip']}  errors: {stats['err']}")
    if stats["before"]:
        saved = stats["before"] - stats["after"]
        print(
            f"Total: {fsz(stats['before'])} -> {fsz(stats['after'])} "
            f"({saved / stats['before'] * 100:.1f}% saved, {fsz(saved)} freed)"
        )
    return 0 if stats["err"] == 0 else 1


def cmd_decompress(args: argparse.Namespace) -> int:

    stats = {"ok": 0, "skip": 0, "err": 0}
    for root_str in args.paths:
        root = Path(root_str).resolve()
        if not root.exists():
            print(f"Skipped {root}: not found", file=sys.stderr)
            continue
        if root.is_file():
            candidates = [root]
        else:
            it = rglob(root, "*.lz4") if args.recursive else root.glob("*.lz4")
            candidates = sorted(p for p in it if p.is_file() and not p.is_symlink())
        for a in candidates:
            if not a.name.endswith(".lz4"):
                continue
            if a.name.endswith(".tar.lz4"):
                ok, msg = tar_decompress(a)
            else:
                ok, msg = plain_decompress(a)
            if ok:
                print(f"  + {msg}")
                stats["ok"] += 1
            else:
                print(f"  - {msg}")
                stats["err"] += 1
    print(f"\n{'=' * 40}")
    print(f"Decompressed: {stats['ok']}  errors: {stats['err']}")
    return 0 if stats["err"] == 0 else 1


def build_parser() -> argparse.ArgumentParser:

    p = argparse.ArgumentParser(
        prog="merged.py",
        description="Unified LZ4 compression tool (consolidates lz5.py, lzer.py, lzr.py).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("compress", help="Compress files and/or folders")
    c.add_argument("paths", nargs="*", default=["."], help="Paths to process (default: current directory)")
    c.add_argument(
        "-m",
        "--mode",
        choices=["auto", "files", "folders"],
        default="auto",
        help="auto (lzr): files -> .lz4, folders -> .tar.lz4. "
        "files (lzer): compress files only. "
        "folders (lz5): compress each subfolder as .tar.lz4. "
        "Default: auto",
    )
    c.add_argument(
        "-l", "--level", type=int, default=DEFAULT_LEVEL, help=f"LZ4 compression level (default: {DEFAULT_LEVEL})"
    )
    c.add_argument(
        "-M",
        "--min-size",
        type=int,
        default=DEFAULT_MIN_SIZE,
        help=f"Minimum file size in bytes to compress (default: {DEFAULT_MIN_SIZE})",
    )
    c.add_argument(
        "-c",
        "--chunk-size",
        type=int,
        default=DEFAULT_CHUNK_SIZE,
        help=f"Chunk size in bytes for parallel compression (default: {DEFAULT_CHUNK_SIZE})",
    )
    c.add_argument(
        "-C",
        "--chunk-threshold",
        type=int,
        default=DEFAULT_CHUNK_THRESHOLD,
        help=f"File size above which chunked parallel compression is used (default: {DEFAULT_CHUNK_THRESHOLD})",
    )
    c.add_argument("-r", "--recursive", action="store_true", help="Walk directories recursively (mode=files)")
    c.add_argument("-k", "--keep", action="store_true", help="Keep original files/folders after successful compression")
    c.add_argument(
        "-s", "--skip-ext", nargs="*", default=None, help="File extensions to skip (default: archive formats)"
    )
    c.add_argument("-n", "--no-checksum", action="store_true", help="Disable LZ4 content checksum")
    c.set_defaults(func=cmd_compress)
    d = sub.add_parser("decompress", help="Decompress .lz4 and .tar.lz4 files")
    d.add_argument("paths", nargs="*", default=["."], help="Paths to process (default: current directory)")
    d.add_argument("-R", "--recursive", action="store_true", help="Walk directories recursively")
    d.set_defaults(func=cmd_decompress)
    return p


def main(argv: list[str] | None = None) -> int:

    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\nInterrupted by user.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
