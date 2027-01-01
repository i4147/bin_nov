#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI ("cramer") that compresses or decompresses a file or whole directory tree using cramjam codecs (snappy, lz4, gzip, deflate, bzip2, xz, zstd, brotli), verifying every conversion by a full round-trip before writing and never overwriting existing outputs.

## Goal

Given a path, compress every candidate file to `<name><ext>` (deleting the original unless told to keep it) or decompress every file whose name carries a known codec suffix back to `<name>` (again deleting the compressed original unless kept). All writes are atomic; corrupted or unverifiable output is never written.

## Interface

Import-time contract: `import cramjam`; when unavailable print "cramjam is required: pip install cramjam" to stderr and exit 1. `CODECS: dict[str, tuple]` maps algorithm name to a 4-tuple (extension, compress callable, decompress callable, default level or None) with entries: snappy (.sz, no level), lz4 (.lz4, no level), gzip (.gz, level 9), deflate (.deflate, level 9), bzip2 (.bz2, level 9), xz (.xz, level 9), zstd (.zst, level 22), brotli (.br, level 11). Compress callables take (data, level) and wrap cramjam.<codec>.compress; decompress callables take data; all return bytes. `DEFAULT_ALGO = "snappy"`; `EXT_TO_ALGO` maps each extension to its algorithm. `_RGLIB_SKIP_DIRS` heavy-directory skip set and `rglob(root, pattern="*", skip_dirs=None)` scandir-based recursive walker (no symlink following, prune skip dirs, swallow OSErrors, slashed patterns delegate to Path.rglob).

Functions:
- `compress_file(path: Path, algo: str, level: int, keep: bool, dry_run: bool) -> dict`: returns a result dict with keys input, output, algo, level, ok, removed, in_bytes, out_bytes, ratio, error.
- `decompress_file(path: Path, algo: str, keep: bool, dry_run: bool) -> dict`: same shape.
- `collect_files_for_compress(root: Path, skip_suffixes) -> list[Path]`: a file root is included unless its lowercased suffix is skipped; a directory root yields sorted rglob files filtered the same way; other roots yield [].
- `collect_files_for_decompress(root: Path, algo_filter) -> list[Path]`: name must end with the forced algorithm's extension, or with any known codec extension when no algorithm is forced.
- `detect_algo(path: Path, forced: str) -> str | None`: forced algorithm, else the algorithm whose extension (longest first) the filename ends with, else None.
- `main() -> None`.

## Behavior and Invariants

CLI: prog with the module docstring as description (RawDescriptionHelpFormatter); required positional `path` (Path); mutually exclusive `-c/--compress` (mode const "compress") and `-d/--decompress` (const "decompress") with default mode "compress"; `-a/--algo` choices sorted(CODECS) default None; `-k/--keep`; `-D/--dry-run`; `-s/--skip-existing`. A nonexistent path prints "Path not found: <p>" to stderr and exits 1.

compress_file pipeline, in order: stat the input (failure sets error "stat failed: ..."); if the output exists and not dry-run, error "output already exists: <out>"; dry-run marks ok without touching disk; read bytes; compress with the codec's level when it has one (else no level argument effect); immediately decompress the compressed bytes and compare to the original — any mismatch sets error "round-trip mismatch (refusing to write)" and writes nothing; write via `dh.atomic_write(out_path, compressed)` (atomic temp-then-replace, accepts bytes); fill out_bytes and ratio (in/out, None when compressed is empty); with keep unset, unlink the original and set removed (unlink failure records "compressed OK but unlink failed: ..." while ok stays True).

decompress_file pipeline: the filename must end with the algorithm's extension (error "file does not end with <ext>" otherwise); output name strips that suffix; stat, output-exists and dry-run rules as above; decompress; then re-compress with the codec default level and decompress again to verify; write the restored bytes atomically; ratio is out/in; original removal identical.

Main loop output: four banner lines "Mode", "Algorithm" (with "(level N, max)" or "(no level)" when compressing), "Target", and "Files" annotated with "[dry-run]" and "[keep originals]" or "[originals will be deleted]". Per file: "SKIP <path> (output exists)" when --skip-existing and the output is present; "FAIL <path> -> <error>" on errors; "PLAN <path> -> <output>" in dry-run (decompress PLAN adds "[algo]"); otherwise "OK <path> -> <output> [in -> out B, R.RRx]" with "(kept original)" appended when the original survived. Footer: dry-run prints "Dry run complete. N file(s) would be compressed/decompressed."; otherwise "Done. ok=N failed=N originals_removed=N" (decompress adds skipped=N) and, when any input bytes were seen, a "Total:" line with the aggregate ratio (in/out when compressing, out/in when decompressing).

Exit codes: 1 only for a missing path or missing cramjam; 0 in every other case, including runs where some files failed. Compress mode skips files whose lowercased suffix is in {".gz", ".bz2", ".xz", ".zst", ".br", ".lz4", ".sz", ".deflate", ".tmp"} and reports "No input files to compress." (exit 0) when nothing qualifies; decompress reports "No files found for decompression (<algo or 'any known codec'>)." similarly.

## Constraints

Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`. Stdlib: argparse, fnmatch, os, pathlib, sys, typing. Third-party: cramjam exactly as called above (bytes in, bytes out via bytes(...)). Device helper: `dh.atomic_write(path, payload)` — atomic write accepting bytes or str. Keep the sorted-rglob collection, longest-extension detection, mandatory round-trip verification, and no-overwrite policy.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Any

from dh import atomic_write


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
    import cramjam as cj
except ImportError:
    print("cramjam is required: pip install cramjam", file=sys.stderr)
    sys.exit(1)
CODECS: dict[str, tuple[Any, ...]] = {
    "snappy": (".sz", lambda d, l: bytes(cj.snappy.compress(d)), lambda d: bytes(cj.snappy.decompress(d)), None),
    "lz4": (".lz4", lambda d, l: bytes(cj.lz4.compress(d)), lambda d: bytes(cj.lz4.decompress(d)), None),
    "gzip": (".gz", lambda d, l: bytes(cj.gzip.compress(d, level=l)), lambda d: bytes(cj.gzip.decompress(d)), 9),
    "deflate": (
        ".deflate",
        lambda d, l: bytes(cj.deflate.compress(d, level=l)),
        lambda d: bytes(cj.deflate.decompress(d)),
        9,
    ),
    "bzip2": (".bz2", lambda d, l: bytes(cj.bzip2.compress(d, level=l)), lambda d: bytes(cj.bzip2.decompress(d)), 9),
    "xz": (".xz", lambda d, l: bytes(cj.xz.compress(d, level=l)), lambda d: bytes(cj.xz.decompress(d)), 9),
    "zstd": (".zst", lambda d, l: bytes(cj.zstd.compress(d, level=l)), lambda d: bytes(cj.zstd.decompress(d)), 22),
    "brotli": (".br", lambda d, l: bytes(cj.brotli.compress(d, level=l)), lambda d: bytes(cj.brotli.decompress(d)), 11),
}
DEFAULT_ALGO: str = "snappy"
EXT_TO_ALGO: dict[Any, Any] = {ext: name for name, (ext, _, _, _) in CODECS.items()}


def compress_file(path: Path, algo: str, level: int, keep: bool, dry_run: bool) -> dict:

    ext, comp_fn, decomp_fn, _ = CODECS[algo]
    out_path = path.with_name(path.name + ext)
    result = {
        "input": str(path),
        "output": str(out_path),
        "algo": algo,
        "level": level,
        "ok": False,
        "removed": False,
        "in_bytes": None,
        "out_bytes": None,
        "ratio": None,
        "error": None,
    }
    try:
        result["in_bytes"] = path.stat().st_size
    except OSError as e:
        result["error"] = f"stat failed: {e}"
        return result
    if out_path.exists() and not dry_run:
        result["error"] = f"output already exists: {out_path}"
        return result
    if dry_run:
        result["ok"] = True
        return result
    try:
        data = path.read_bytes()
    except OSError as e:
        result["error"] = f"read failed: {e}"
        return result
    try:
        compressed = comp_fn(data, level) if level is not None else comp_fn(data, None)
    except Exception as e:
        result["error"] = f"compress failed: {type(e).__name__}: {e}"
        return result
    try:
        restored = decomp_fn(compressed)
        if restored != data:
            result["error"] = "round-trip mismatch (refusing to write)"
            return result
    except Exception as e:
        result["error"] = f"decompress failed: {type(e).__name__}: {e}"
        return result
    try:
        atomic_write(out_path, compressed)
    except OSError as e:
        result["error"] = f"write failed: {e}"
        return result
    result["out_bytes"] = len(compressed)
    result["ratio"] = result["in_bytes"] / len(compressed) if compressed else None
    result["ok"] = True
    if not keep:
        try:
            path.unlink()
            result["removed"] = True
        except OSError as e:
            result["error"] = f"compressed OK but unlink failed: {e}"
    return result


def decompress_file(path: Path, algo: str, keep: bool, dry_run: bool) -> dict:

    ext, comp_fn, decomp_fn, level = CODECS[algo]
    result = {
        "input": str(path),
        "output": None,
        "algo": algo,
        "level": None,
        "ok": False,
        "removed": False,
        "in_bytes": None,
        "out_bytes": None,
        "ratio": None,
        "error": None,
    }
    if not path.name.endswith(ext):
        result["error"] = f"file does not end with {ext}"
        return result
    out_path = path.with_name(path.name[: -len(ext)])
    result["output"] = str(out_path)
    try:
        result["in_bytes"] = path.stat().st_size
    except OSError as e:
        result["error"] = f"stat failed: {e}"
        return result
    if out_path.exists() and not dry_run:
        result["error"] = f"output already exists: {out_path}"
        return result
    if dry_run:
        result["ok"] = True
        return result
    try:
        data = path.read_bytes()
    except OSError as e:
        result["error"] = f"read failed: {e}"
        return result
    try:
        restored = decomp_fn(data)
    except Exception as e:
        result["error"] = f"decompress failed: {type(e).__name__}: {e}"
        return result
    try:
        recompressed = comp_fn(restored, level) if level is not None else comp_fn(restored, None)
        rechecked = decomp_fn(recompressed)
        if rechecked != restored:
            result["error"] = "round-trip mismatch (refusing to write)"
            return result
    except Exception as e:
        result["error"] = f"re-compress failed: {type(e).__name__}: {e}"
        return result
    try:
        atomic_write(out_path, restored)
    except OSError as e:
        result["error"] = f"write failed: {e}"
        return result
    result["out_bytes"] = len(restored)
    result["ratio"] = len(restored) / result["in_bytes"] if result["in_bytes"] else None
    result["ok"] = True
    if not keep:
        try:
            path.unlink()
            result["removed"] = True
        except OSError as e:
            result["error"] = f"decompressed OK but unlink failed: {e}"
    return result


def collect_files_for_compress(root: Path, skip_suffixes: Any) -> list[Path]:
    if root.is_file():
        return [] if root.suffix.lower() in skip_suffixes else [root]
    if root.is_dir():
        return [p for p in sorted(rglob(root, "*")) if p.is_file() and p.suffix.lower() not in skip_suffixes]
    return []


def collect_files_for_decompress(root: Path, algo_filter: Any) -> list[Path]:

    def matches(p: Path) -> bool:
        if algo_filter is not None:
            return p.name.endswith(CODECS[algo_filter][0])
        return any(p.name.endswith(ext) for ext in EXT_TO_ALGO)

    if root.is_file():
        return [root] if matches(root) else []
    if root.is_dir():
        return [p for p in sorted(rglob(root, "*")) if p.is_file() and matches(p)]
    return []


def detect_algo(path: Path, forced: str) -> str | None:
    if forced is not None:
        return forced
    for ext in sorted(EXT_TO_ALGO, key=len, reverse=True):
        if path.name.endswith(ext):
            return EXT_TO_ALGO[ext]
    return None


def main() -> None:

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", type=Path, help="File or folder to process")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "-c", "--compress", dest="mode", action="store_const", const="compress", help="Compress files (default)"
    )
    mode.add_argument(
        "-d", "--decompress", dest="mode", action="store_const", const="decompress", help="Decompress files"
    )
    parser.set_defaults(mode="compress")
    parser.add_argument(
        "-a",
        "--algo",
        default=None,
        choices=sorted(CODECS.keys()),
        help=f"cramjam algorithm (compress default: {DEFAULT_ALGO}; decompress default: auto by extension)",
    )
    parser.add_argument("-k", "--keep", action="store_true", help="Keep the original files")
    parser.add_argument("-D", "--dry-run", action="store_true", help="Show what would happen, don't write or delete")
    parser.add_argument("-s", "--skip-existing", action="store_true", help="Skip files whose output already exists")
    args = parser.parse_args()
    if not args.path.exists():
        print(f"Path not found: {args.path}", file=sys.stderr)
        sys.exit(1)
    if args.mode == "compress":
        algo = args.algo or DEFAULT_ALGO
        ext, _, _, level = CODECS[algo]
        skip_suffixes = {".gz", ".bz2", ".xz", ".zst", ".br", ".lz4", ".sz", ".deflate", ".tmp"}
        files = collect_files_for_compress(args.path, skip_suffixes)
        if not files:
            print("No input files to compress.", file=sys.stderr)
            sys.exit(0)
        level_str = f" (level {level}, max)" if level is not None else " (no level)"
        print(f"Mode     : compress")
        print(f"Algorithm: {algo}{level_str}")
        print(f"Target   : {args.path}")
        print(
            f"Files    : {len(files)}"
            + ("  [dry-run]" if args.dry_run else "")
            + ("  [keep originals]" if args.keep else "  [originals will be deleted]")
        )
        print()
        total_in = total_out = 0
        n_ok = n_fail = n_removed = 0
        for path in files:
            if args.skip_existing and path.with_name(path.name + ext).exists():
                print(f"  SKIP  {path}  (output exists)")
                continue
            r = compress_file(path, algo, level, args.keep, args.dry_run)
            if r["error"]:
                n_fail += 1
                print(f"  FAIL  {path}  -> {r['error']}")
                continue
            if args.dry_run:
                print(f"  PLAN  {path}  ->  {r['output']}")
                continue
            n_ok += 1
            total_in += r["in_bytes"]
            total_out += r["out_bytes"]
            if r["removed"]:
                n_removed += 1
            ratio = f"{r['ratio']:.2f}x" if r["ratio"] else "?"
            flag = "  (kept original)" if not r["removed"] else ""
            print(f"  OK    {path}  ->  {r['output']}  [{r['in_bytes']:,} -> {r['out_bytes']:,} B, {ratio}]{flag}")
        print()
        if args.dry_run:
            print(f"Dry run complete. {len(files)} file(s) would be compressed.")
            return
        print(f"Done. ok={n_ok}  failed={n_fail}  originals_removed={n_removed}")
        if total_in:
            print(f"Total: {total_in:,} B -> {total_out:,} B ({total_in / total_out:.2f}x)")
    else:
        algo_filter = args.algo
        files = collect_files_for_decompress(args.path, algo_filter)
        if not files:
            target = algo_filter or "any known codec"
            print(f"No files found for decompression ({target}).", file=sys.stderr)
            sys.exit(0)
        print(f"Mode     : decompress")
        print(f"Algorithm: {algo_filter or 'auto by extension'}")
        print(f"Target   : {args.path}")
        print(
            f"Files    : {len(files)}"
            + ("  [dry-run]" if args.dry_run else "")
            + ("  [keep originals]" if args.keep else "  [compressed files will be deleted]")
        )
        print()
        total_in = total_out = 0
        n_ok = n_fail = n_removed = n_skipped = 0
        for path in files:
            algo = detect_algo(path, algo_filter)
            if algo is None:
                n_skipped += 1
                print(f"  SKIP  {path}  (unknown compression suffix)")
                continue
            ext = CODECS[algo][0]
            expected_out = path.with_name(path.name[: -len(ext)])
            if args.skip_existing and expected_out.exists():
                print(f"  SKIP  {path}  (output exists)")
                continue
            r = decompress_file(path, algo, args.keep, args.dry_run)
            if r["error"]:
                n_fail += 1
                print(f"  FAIL  {path}  -> {r['error']}")
                continue
            if args.dry_run:
                print(f"  PLAN  {path}  ->  {r['output']}  [{algo}]")
                continue
            n_ok += 1
            total_in += r["in_bytes"]
            total_out += r["out_bytes"]
            if r["removed"]:
                n_removed += 1
            ratio = f"{r['ratio']:.2f}x" if r["ratio"] else "?"
            flag = "  (kept original)" if not r["removed"] else ""
            print(
                f"  OK    {path}  ->  {r['output']}  [{algo}]  "
                f"[{r['in_bytes']:,} -> {r['out_bytes']:,} B, {ratio}]{flag}"
            )
        print()
        if args.dry_run:
            print(f"Dry run complete. {len(files)} file(s) would be decompressed.")
            return
        print(f"Done. ok={n_ok}  failed={n_fail}  skipped={n_skipped}  originals_removed={n_removed}")
        if total_in:
            print(f"Total: {total_in:,} B -> {total_out:,} B ({total_out / total_in:.2f}x)")


if __name__ == "__main__":
    raise SystemExit(main())
