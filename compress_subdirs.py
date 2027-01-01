#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI tool named tardirs that compresses the top-level directories of a root folder into per-directory tar archives (xz, gz, bz2, zstd, lz4, or chunked snappy) in parallel, or decompresses those archives back into directories, with size filters, glob selection, dry-run, and atomic no-clobber semantics.

## Goal

Given a target root directory (default: current directory), pack each selected top-level subdirectory into a single tar archive named <dirname><suffix> (suffixes .tar.xz, .tar.gz, .tar.bz2, .tar.zst, .tar.lz4, .tar.snappy), or unpack each selected archive back into <dirname>. Work is distributed across a bounded worker pool chosen by four execution methods. Sources are removed only after a fully successful operation unless the user opts to keep them. Exit 0 when nothing failed, 1 otherwise (including "no targets" after scan errors).

## Interface

CLI (prog "tardirs"; description "Compress or decompress top-level directories in parallel."; ArgumentDefaultsHelpFormatter; an epilog noting: requires Python 3.12+, sizes use decimal KB/MB or binary KiB/MiB, size limits are inclusive and compression-only, snappy uses a custom chunked container needing temp disk space for the uncompressed tar, extraction rejects links and special files, do not modify source directories during compression):
- -C / --directory, type=Path, default Path.cwd() — target root directory.
- -c / --compressor, choices ("xz", "gz", "bz2", "zstd", "lz4", "snappy"), default "lz4".
- -d / --decompress, store_true.
- -f / --force, store_true — replace existing archives when compressing; never overwrite extracted directories.
- -k / --keep and -r / --remove-source: mutually exclusive pair sharing dest "keep" (store_true / store_false), default True — keep sources, or remove them after success.
- -m / --min, dest min_size, type=parse_size; --max (alias "-max"), dest max_size, type=parse_size — recursive regular-file size bounds for compression.
- -i / --include, action append, default [], metavar GLOB; -e / --exclude, same — repeatable fnmatch case-sensitive globs on top-level names.
- -n / --dry-run, store_true — show selected targets without changing files.
- -l / --level, type=int — compression level; valid ranges xz 0-9, gz 0-9, bz2 1-9, zstd -5 to 22, lz4 0-16; invalid for snappy.
- -E / --extreme, store_true — xz PRESET_EXTREME only.
- -M / --mp-method, choices ("mp-map", "mp-imap", "process-pool", "thread-pool"), default "process-pool".
Exit status: 0 on success or clean no-op; 1 on validation errors, scan errors, per-target errors, or no matching targets after scan errors.

Module-level API and types:
- Type aliases: Compressor = Literal of the six names; Method = Literal of the four pool names; Status = Literal["ok", "skipped", "error"]; Result = tuple[Path, Status, str]; CompressTask = tuple[Path, Compressor, bool, bool, int or None, bool] (directory, compressor, force, keep, level, extreme); DecompressTask = tuple[Path, bool].
- COMPRESSORS: tuple of the six compressor names in that order.
- EXTENSIONS: dict compressor to archive suffix as listed in the Goal.
- LEVEL_RANGES: {"xz": (0, 9), "gz": (0, 9), "bz2": (1, 9), "zstd": (-5, 22), "lz4": (0, 16)}.
- DEFAULT_LEVELS: {"xz": 9, "gz": 9, "bz2": 9, "zstd": 20, "lz4": 16}.
- SNAPPY_MAGIC = the 15-byte prefix b"TARDIRS-SNAPPY" plus byte value 1; SNAPPY_CHUNK_SIZE = 1 MiB; SNAPPY_MAX_BLOCK_SIZE = 2 MiB.
- parse_size(value: str) -> int — argparse type converter.
- archive_format(archive: Path) -> tuple[Compressor, str] — (compressor, inner directory name).
- check_dependencies(compressor: Compressor) -> None — raises ImportError when the third-party library for the compressor is missing.
- _open_writer(path, compressor, level, extreme) -> BinaryIO; _open_reader(archive, compressor) -> BinaryIO.
- _read_exact(stream, size) -> bytes; _write_snappy(source, destination) -> None; _read_snappy(source, destination) -> None.
- _compress_one(task: CompressTask) -> Result; _extract_tar(reader, staging, expected_name) -> None; _decompress_one(task: DecompressTask) -> Result.
- parallel_map(method: Method, func: Callable[[T], R], items: list[T], max_workers: int) -> list[R].
- main() -> None.

## Behavior and Invariants

parse_size accepts an optional decimal number plus optional unit (B, KB, MB, GB, TB, KiB, MiB, GiB, TiB, case-insensitive, whitespace tolerated). Decimal units multiply by powers of 1000, binary units by powers of 1024, default B; compute with Decimal for exactness and return an int. Anything else raises argparse.ArgumentTypeError with the message "Expected a size such as 1024, 500KB, 1.5MB, or 2GiB".

archive_format matches the archive name against the six suffixes (longest-first effectively via dict order), strips the suffix to get the inner name, and raises ValueError "Invalid archive name: <name>" when the stripped name is empty, ".", or ".."; unknown suffixes raise ValueError "Unsupported archive format: <path>".

Archive writing: tar is created in PAX format with the directory added under arcname equal to the directory name. For xz/gz/bz2/zstd/lz4, the tar streams (mode "w|") through a compressor file handle: lzma.open with preset = level (or default 9) ORed with lzma.PRESET_EXTREME when extreme; gzip/bz2.open with compresslevel; zstd opened with the selected level (default 20); lz4.frame.open with compression_level (default 16), BLOCKSIZE_MAX4MB, block_linked True, content_checksum True. Snappy has no streaming compressor: write the tar to a temp file, then wrap it in the custom container — magic, then repeated blocks of at most 1 MiB of original data, each stored as big-endian uint32 pair (compressed length, original length) followed by the snapy-compressed bytes (a compressed block must be nonempty and at most 2 MiB), terminated by a zero pair; trailing data after the terminator is invalid. Reading reverses this: verify the magic ("Not a tardirs chunked Snappy archive" otherwise), validate block sizes (compressed 1 to 2 MiB, original 1 to 1 MiB, "Invalid ... block size" otherwise), decompress with snapy, require exact length match ("Snappy block length mismatch"), require nothing after the terminator ("Unexpected trailing Snappy data"), and fail on premature EOF ("Truncated Snappy archive").

Compression task (_compress_one), all failures return a Result with status "error" and the exception text rather than raising: archive = sibling <dirname><suffix>. Skip with "Archive already exists" when a file already exists at the archive path, or when the path is a dangling symlink and force is off. Otherwise build the archive inside a TemporaryDirectory (prefix ".tardirs-", located in the directory's parent), then publish atomically: with force, os.replace over the destination; without force, os.link (hard link) so concurrent tasks cannot clobber — a FileExistsError becomes "Archive created by another task" skipped. When keep is false, remove the source directory tree after success. Messages: "Kept source" or "Removed source".

Extraction (_extract_tar) streams the tar (mode "r|") through a safety filter: apply tarfile.data_filter first, then require every member's first path component to equal the expected inner directory name and contain no ".." parts ("Archive member is outside '<name>': <member>"), reject symlinks and hard links ("Archive links are not allowed: <member>"), and reject anything that is not a regular file or directory ("Unsupported archive member: <member>").

Decompression task (_decompress_one): derive compressor and inner name via archive_format; destination = archive.parent / name; skip with "Destination already exists: <path>" when the destination exists or is a symlink. Extract into a staging TemporaryDirectory in the archive's parent; require staging/name to be a real directory ("Archive must contain a directory named '<name>'"); then mkdir the destination and os.replace the extracted directory into it, removing the empty destination on any failure. When keep is false, unlink the archive after success. Messages "Kept archive" / "Removed archive".

parallel_map dispatches: thread-pool uses ThreadPoolExecutor.map; process-pool uses ProcessPoolExecutor.map; mp-map uses multiprocessing.Pool.map; mp-imap uses Pool.imap_unordered (completion order is not guaranteed); an unknown method raises ValueError.

main validation order (all failures via parser.error, exit 2): Python older than 3.12; dh.MAX_WORKERS negative ("--jobs must be nonnegative"); --min greater than --max; --decompress combined with --min, --max, --level, --extreme, or --force ("... are compression-only"); --level with snappy ("Snappy does not support --level") or outside the compressor's LEVEL_RANGES; --extreme with a compressor other than xz; resolved root not a directory.

Target selection: iterate sorted(root.iterdir()), skipping symlinks; in decompress mode take only regular files whose name ends with one of the six archive suffixes, in compress mode only directories. Apply include globs (fnmatch.fnmatchcase on the name; at least one must match when any are given) then exclude globs (any match excludes). In decompress mode, if two selected archives would extract to the same inner name, parser.error "Multiple selected archives target '<name>'". In compress mode with size bounds, compute the recursive size via dh.gsz: an OSError prints "error: <path>: <reason>" to stderr and counts as a scan error; sizes below --min or above --max print "skipped: <path>: <dh.fsz(size)> below/above maximum" to stdout and are excluded. With no targets print "No matching targets." and exit 1 only if scan errors occurred. Dry run prints "<path> -> <destination>" per target (destination derived from mode) and exits with the same scan-error rule.

Before running, check_dependencies for every required compressor (the selected one, or those implied by the selected archives) — an ImportError becomes parser.error "Missing dependency for <algorithm>: <reason>". Worker count = min(MAX_WORKERS or (os.cpu_count() or 1), number of targets). Print "Compressing"/"Decompressing N target(s), W worker(s), <method>", run parallel_map, then print each Result as "<status>: <path>: <message>" (errors to stderr, others to stdout; error count starts at the scan-error count) and finish with "Completed: X succeeded, Y skipped, Z failed", exiting 1 only when failures exist.

## Constraints

- First line exactly: #!/data/data/com.termux/files/usr/bin/env python
- Begin with from __future__ import annotations.
- Stdlib: argparse, bz2, decimal, fnmatch, gzip, lzma, multiprocessing, os, pathlib, re, shutil, struct, sys, tempfile, typing, tarfile, concurrent.futures.
- Third parties: dh (MAX_WORKERS int worker cap, 0 meaning auto; fsz(size: int) -> str human-readable size; gsz(path: Path) -> int recursive regular-file size); zstandard (or the compression package) for zstd streaming open with level; lz4.frame; snapy (compress/decompress of whole byte buffers). xz/gz/bz2 use the stdlib.
- Keep these design decisions: sibling archive naming; temp-directory staging with os.replace/os.link publication (never write archives in place); streaming tar through compressor handles instead of tarfile's own compression modes; the custom snappy container with magic and length-prefixed 1 MiB blocks; data_filter-based extraction whitelist; tasks returning Result tuples so one bad target never aborts the batch; local imports of tarfile/lz4/zstandard/snapy inside the functions that need them (keeps pool workers light). Entry point: mp.freeze_support() then raise SystemExit(main()).

## Known Issues

- In the original, check_dependencies is a stub (its zstd branch is a bare try/pass and lz4/snappy branches do nothing), so missing libraries surface as runtime errors inside tasks instead of the intended early parser.error; specify the real behavior: raise ImportError naming the missing package for zstd (zstandard/compression), lz4 (lz4.frame), and snappy (snapy), and do nothing for xz/gz/bz2.
- The module imports from compression import zstd and then immediately rebinds the name zstd to the zstandard module, so the compression package's zstd is effectively unused; the zstd writer/reader must simply be a streaming zstd file handle honoring the selected numeric level.

## Spec Gaps

- The exact zstd file-open call is ambiguous because of the import shadowing above; any streaming zstd open accepting mode and level satisfies the contract.
"""

from __future__ import annotations
import argparse
import bz2
from decimal import Decimal
import fnmatch
import gzip
import lzma
import multiprocessing as mp
import os
from pathlib import Path
import re
import shutil
import struct
import sys
import tempfile
from typing import TYPE_CHECKING, BinaryIO, Callable, Final, Literal, TypeVar, cast

from compression import zstd
from dh import MAX_WORKERS, fsz, gsz
import zstandard as zstd


Compressor = Literal["xz", "gz", "bz2", "zstd", "lz4", "snappy"]
Method = Literal["mp-map", "mp-imap", "process-pool", "thread-pool"]
Status = Literal["ok", "skipped", "error"]
Result = tuple[Path, Status, str]
CompressTask = tuple[Path, Compressor, bool, bool, int | None, bool]
DecompressTask = tuple[Path, bool]

T = TypeVar("T")
R = TypeVar("R")

COMPRESSORS: Final[tuple[Compressor, ...]] = ("xz", "gz", "bz2", "zstd", "lz4", "snappy")
EXTENSIONS: Final[dict[Compressor, str]] = {
    "xz": ".tar.xz",
    "gz": ".tar.gz",
    "bz2": ".tar.bz2",
    "zstd": ".tar.zst",
    "lz4": ".tar.lz4",
    "snappy": ".tar.snappy",
}
LEVEL_RANGES: Final[dict[Compressor, tuple[int, int]]] = {
    "xz": (0, 9),
    "gz": (0, 9),
    "bz2": (1, 9),
    "zstd": (-5, 22),
    "lz4": (0, 16),
}
DEFAULT_LEVELS: Final[dict[Compressor, int]] = {"xz": 9, "gz": 9, "bz2": 9, "zstd": 20, "lz4": 16}
SNAPPY_MAGIC: Final[bytes] = b"TARDIRS-SNAPPY\x01"
SNAPPY_CHUNK_SIZE: Final[int] = 1024 * 1024
SNAPPY_MAX_BLOCK_SIZE: Final[int] = 2 * SNAPPY_CHUNK_SIZE


def parse_size(value: str) -> int:

    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(B|KB|MB|GB|TB|KIB|MIB|GIB|TIB)?\s*", value, flags=re.IGNORECASE)
    if match is None:
        msg = "Expected a size such as 1024, 500KB, 1.5MB, or 2GiB"
        raise argparse.ArgumentTypeError(msg)

    units: dict[str, int] = {
        "B": 1,
        "KB": 1000,
        "MB": 1000**2,
        "GB": 1000**3,
        "TB": 1000**4,
        "KIB": 1024,
        "MIB": 1024**2,
        "GIB": 1024**3,
        "TIB": 1024**4,
    }
    return int(Decimal(match.group(1)) * units[(match.group(2) or "B").upper()])


def archive_format(archive: Path) -> tuple[Compressor, str]:
    for compressor, extension in EXTENSIONS.items():
        if archive.name.endswith(extension):
            name = archive.name[: -len(extension)]
            if name in ("", ".", ".."):
                msg = f"Invalid archive name: {archive.name}"
                raise ValueError(msg)
            return compressor, name
    msg = f"Unsupported archive format: {archive}"
    raise ValueError(msg)


def check_dependencies(compressor: Compressor) -> None:
    if compressor == "zstd":
        try:
            pass
        except ImportError:
            pass
    elif compressor == "lz4":
        pass
    elif compressor == "snappy":
        pass


def _open_writer(path: Path, compressor: Compressor, level: int | None, extreme: bool) -> BinaryIO:

    import lz4.frame
    import zstandard

    selected_level = DEFAULT_LEVELS.get(compressor, 0) if level is None else level

    if compressor == "xz":
        preset = selected_level | (lzma.PRESET_EXTREME if extreme else 0)
        return cast("BinaryIO", lzma.open(path, "wb", preset=preset))
    if compressor == "gz":
        return cast("BinaryIO", gzip.open(path, "wb", compresslevel=selected_level))
    if compressor == "bz2":
        return cast("BinaryIO", bz2.open(path, "wb", compresslevel=selected_level))
    if compressor == "zstd":
        try:
            pass
        except ImportError:
            return cast(
                "BinaryIO", zstandard.open(str(path), "wb", cctx=zstandard.ZstdCompressor(level=selected_level))
            )
        return cast("BinaryIO", zstd.open(path, "wb", level=selected_level))
    if compressor == "lz4":
        return cast(
            "BinaryIO",
            lz4.frame.open(
                path,
                "wb",
                compression_level=selected_level,
                block_size=lz4.frame.BLOCKSIZE_MAX4MB,
                block_linked=True,
                content_checksum=True,
            ),
        )
    msg = f"Unsupported streaming compressor: {compressor}"
    raise ValueError(msg)


def _open_reader(archive: Path, compressor: Compressor) -> BinaryIO:

    import lz4.frame
    import zstandard

    if compressor == "xz":
        return cast("BinaryIO", lzma.open(archive, "rb"))
    if compressor == "gz":
        return cast("BinaryIO", gzip.open(archive, "rb"))
    if compressor == "bz2":
        return cast("BinaryIO", bz2.open(archive, "rb"))
    if compressor == "zstd":
        try:
            pass
        except ImportError:
            return cast("BinaryIO", zstandard.open(str(archive), "rb"))
        return cast("BinaryIO", zstd.open(archive, "rb"))
    if compressor == "lz4":
        return cast("BinaryIO", lz4.frame.open(archive, "rb"))
    msg = f"Unsupported streaming compressor: {compressor}"
    raise ValueError(msg)


def _read_exact(stream: BinaryIO, size: int) -> bytes:
    output = bytearray()
    while len(output) < size:
        chunk = stream.read(size - len(output))
        if not chunk:
            msg = "Truncated Snappy archive"
            raise ValueError(msg)
        output.extend(chunk)
    return bytes(output)


def _write_snappy(source: BinaryIO, destination: BinaryIO) -> None:

    from snapy import compress

    destination.write(SNAPPY_MAGIC)
    while block := source.read(SNAPPY_CHUNK_SIZE):
        encoded = bytes(compress(block))
        if not encoded or len(encoded) > SNAPPY_MAX_BLOCK_SIZE:
            msg = "Invalid compressed Snappy block size"
            raise ValueError(msg)
        destination.write(struct.pack(">II", len(encoded), len(block)))
        destination.write(encoded)
    destination.write(struct.pack(">II", 0, 0))


def _read_snappy(source: BinaryIO, destination: BinaryIO) -> None:

    from snapy import decompress

    if _read_exact(source, len(SNAPPY_MAGIC)) != SNAPPY_MAGIC:
        msg = "Not a tardirs chunked Snappy archive"
        raise ValueError(msg)

    while True:
        compressed_size, original_size = struct.unpack(">II", _read_exact(source, 8))
        if compressed_size == 0 and original_size == 0:
            if source.read(1):
                msg = "Unexpected trailing Snappy data"
                raise ValueError(msg)
            return
        if not 0 < compressed_size <= SNAPPY_MAX_BLOCK_SIZE:
            msg = "Invalid compressed Snappy block size"
            raise ValueError(msg)
        if not 0 < original_size <= SNAPPY_CHUNK_SIZE:
            msg = "Invalid uncompressed Snappy block size"
            raise ValueError(msg)

        block = bytes(decompress(_read_exact(source, compressed_size)))
        if len(block) != original_size:
            msg = "Snappy block length mismatch"
            raise ValueError(msg)
        destination.write(block)


def _compress_one(task: CompressTask) -> Result:

    import tarfile

    directory, compressor, force, keep, level, extreme = task
    archive = directory.with_name(directory.name + EXTENSIONS[compressor])

    try:
        if Path(archive).exists() or (Path(archive).is_symlink() and not force):
            return archive, "skipped", "Archive already exists"

        with tempfile.TemporaryDirectory(prefix=".tardirs-", dir=directory.parent) as temporary:
            temporary_root = Path(temporary)
            output = temporary_root / archive.name

            if compressor == "snappy":
                with tempfile.TemporaryFile(mode="w+b", dir=temporary_root) as raw:
                    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as tar:
                        tar.add(directory, arcname=directory.name)
                    raw.seek(0)
                    with output.open("wb") as destination:
                        _write_snappy(raw, destination)
            else:
                with (
                    _open_writer(output, compressor, level, extreme) as writer,
                    tarfile.open(fileobj=writer, mode="w|", format=tarfile.PAX_FORMAT) as tar,
                ):
                    tar.add(directory, arcname=directory.name)

            if force:
                os.replace(output, archive)
            else:
                try:
                    os.link(output, archive)
                except FileExistsError:
                    return archive, "skipped", "Archive created by another task"

        if not keep:
            shutil.rmtree(directory)
        return archive, "ok", "Kept source" if keep else "Removed source"
    except Exception as exc:
        return archive, "error", str(exc)


def _extract_tar(reader: BinaryIO, staging: Path, expected_name: str) -> None:

    import tarfile

    def safe_filter(member: tarfile.TarInfo, destination: str) -> tarfile.TarInfo | None:

        filtered = tarfile.data_filter(member, destination)
        if filtered is None:
            return None

        parts = Path(filtered.name).parts
        if not parts or parts[0] != expected_name or ".." in parts:
            msg = f"Archive member is outside {expected_name!r}: {filtered.name}"
            raise ValueError(msg)
        if filtered.issym() or filtered.islnk():
            msg = f"Archive links are not allowed: {filtered.name}"
            raise ValueError(msg)
        if not (filtered.isfile() or filtered.isdir()):
            msg = f"Unsupported archive member: {filtered.name}"
            raise ValueError(msg)
        return filtered

    with tarfile.open(fileobj=reader, mode="r|") as tar:
        tar.extractall(path=staging, filter=safe_filter)


def _decompress_one(task: DecompressTask) -> Result:

    archive, keep = task
    try:
        compressor, name = archive_format(archive)
        destination = archive.parent / name
        if Path(destination).exists() or Path(destination).is_symlink():
            return archive, "skipped", f"Destination already exists: {destination}"

        with tempfile.TemporaryDirectory(prefix=".tardirs-", dir=archive.parent) as temporary:
            staging = Path(temporary)
            if compressor == "snappy":
                with tempfile.TemporaryFile(mode="w+b", dir=staging) as raw:
                    with archive.open("rb") as source:
                        _read_snappy(source, raw)
                    raw.seek(0)
                    _extract_tar(raw, staging, name)
            else:
                with _open_reader(archive, compressor) as reader:
                    _extract_tar(reader, staging, name)

            extracted = staging / name
            if not extracted.is_dir() or extracted.is_symlink():
                msg = f"Archive must contain a directory named {name!r}"
                raise ValueError(msg)

            destination.mkdir()
            try:
                os.replace(extracted, destination)
            except BaseException:
                destination.rmdir()
                raise

        if not keep:
            archive.unlink()
        return destination, "ok", "Kept archive" if keep else "Removed archive"
    except Exception as exc:
        return archive, "error", str(exc)


def parallel_map(method: Method, func: Callable[[T], R], items: list[T], max_workers: int) -> list[R]:

    from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

    if method == "thread-pool":
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            return list(executor.map(func, items))
    if method == "process-pool":
        with ProcessPoolExecutor(max_workers=max_workers) as executor:
            return list(executor.map(func, items))
    if method == "mp-map":
        with mp.Pool(processes=max_workers) as pool:
            return pool.map(func, items)
    if method == "mp-imap":
        with mp.Pool(processes=max_workers) as pool:
            return list(pool.imap_unordered(func, items))
    msg = f"Unknown execution method: {method}"
    raise ValueError(msg)


def main() -> None:

    parser = argparse.ArgumentParser(
        prog="tardirs",
        description="Compress or decompress top-level directories in parallel.",
        epilog=(
            "Requires Python 3.12+. Sizes use decimal KB/MB or binary KiB/MiB. "
            "Size limits are inclusive and apply only when compressing. "
            "Snappy uses a custom chunked container, not standard Snappy framing; "
            "it uses temporary disk space for the uncompressed tar. "
            "Extraction rejects links and special files. "
            "Do not modify source directories during compression."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("-C", "--directory", type=Path, default=Path.cwd(), help="Target root directory")
    parser.add_argument("-c", "--compressor", choices=COMPRESSORS, default="lz4", help="Compression algorithm")
    parser.add_argument("-d", "--decompress", action="store_true", help="Decompress recognized archives")
    parser.add_argument(
        "-f",
        "--force",
        action="store_true",
        help="Replace existing archives when compressing; never overwrite extracted directories",
    )
    retention = parser.add_mutually_exclusive_group()
    retention.add_argument("-k", "--keep", dest="keep", action="store_true", help="Keep source directories or archives")
    retention.add_argument(
        "-r", "--remove-source", dest="keep", action="store_false", help="Remove sources after successful completion"
    )
    parser.set_defaults(keep=True)
    parser.add_argument(
        "-m",
        "--min",
        dest="min_size",
        type=parse_size,
        help="Skip directories smaller than this recursive regular-file size",
    )
    parser.add_argument(
        "--max",
        "-max",
        dest="max_size",
        type=parse_size,
        help="Skip directories larger than this recursive regular-file size",
    )
    parser.add_argument(
        "-i",
        "--include",
        action="append",
        default=[],
        metavar="GLOB",
        help="Include matching top-level names; repeatable",
    )
    parser.add_argument(
        "-e",
        "--exclude",
        action="append",
        default=[],
        metavar="GLOB",
        help="Exclude matching top-level names; repeatable",
    )
    parser.add_argument("-n", "--dry-run", action="store_true", help="Show selected targets without changing files")
    parser.add_argument(
        "-l", "--level", type=int, help="Compression level: xz 0–9, gz 0–9, bz2 1–9, zstd -5–22, lz4 0–16"
    )
    parser.add_argument("-E", "--extreme", action="store_true", help="Enable the slower xz extreme preset")
    parser.add_argument(
        "-M",
        "--mp-method",
        choices=("mp-map", "mp-imap", "process-pool", "thread-pool"),
        default="process-pool",
        help="Parallel execution backend",
    )
    ns = parser.parse_args()

    if sys.version_info < (3, 12):
        parser.error("Python 3.12 or later is required")
    if MAX_WORKERS < 0:
        parser.error("--jobs must be nonnegative")
    if ns.min_size is not None and ns.max_size is not None and ns.min_size > ns.max_size:
        parser.error("--min cannot exceed --max")
    if ns.decompress and (
        ns.min_size is not None or ns.max_size is not None or ns.level is not None or ns.extreme or ns.force
    ):
        parser.error("--min, --max, --level, --extreme, and --force are compression-only")

    compressor = cast("Compressor", ns.compressor)
    if ns.level is not None:
        if compressor not in LEVEL_RANGES:
            parser.error("Snappy does not support --level")
        low, high = LEVEL_RANGES[compressor]
        if not low <= ns.level <= high:
            parser.error(f"--level for {compressor} must be between {low} and {high}")
    if ns.extreme and compressor != "xz":
        parser.error("--extreme requires --compressor xz")

    root = cast("Path", ns.directory).resolve()
    if not root.is_dir():
        parser.error(f"Not a directory: {root}")

    targets: list[Path] = []
    scan_errors = 0
    destinations: set[str] = set()

    try:
        entries = sorted(root.iterdir())
        for path in entries:
            if path.is_symlink():
                continue
            if ns.decompress:
                if not path.is_file() or not path.name.endswith(tuple(EXTENSIONS.values())):
                    continue
            elif not path.is_dir():
                continue

            if ns.include and not any(fnmatch.fnmatchcase(path.name, pattern) for pattern in ns.include):
                continue
            if any(fnmatch.fnmatchcase(path.name, pattern) for pattern in ns.exclude):
                continue

            if ns.decompress:
                _, name = archive_format(path)
                if name in destinations:
                    parser.error(f"Multiple selected archives target {name!r}")
                destinations.add(name)
            elif ns.min_size is not None or ns.max_size is not None:
                try:
                    size = gsz(path)
                except OSError as exc:
                    print(f"error: {path}: {exc}", file=sys.stderr)
                    scan_errors += 1
                    continue
                if ns.min_size is not None and size < ns.min_size:
                    print(f"skipped: {path}: {fsz(size)} below minimum")
                    continue
                if ns.max_size is not None and size > ns.max_size:
                    print(f"skipped: {path}: {fsz(size)} above maximum")
                    continue

            targets.append(path)
    except OSError as exc:
        parser.error(str(exc))

    if not targets:
        print("No matching targets.")
        raise SystemExit(1 if scan_errors else 0)

    if ns.dry_run:
        for path in targets:
            if ns.decompress:
                _, name = archive_format(path)
                destination = path.parent / name
            else:
                destination = path.with_name(path.name + EXTENSIONS[compressor])
            print(f"{path} -> {destination}")
        raise SystemExit(1 if scan_errors else 0)

    required: set[Compressor] = {archive_format(path)[0] for path in targets} if ns.decompress else {compressor}
    for algorithm in sorted(required):
        try:
            check_dependencies(algorithm)
        except ImportError as exc:
            parser.error(f"Missing dependency for {algorithm}: {exc}")

    workers = min(MAX_WORKERS or (os.cpu_count() or 1), len(targets))
    method = cast("Method", ns.mp_method)
    action = "Decompressing" if ns.decompress else "Compressing"
    print(f"{action} {len(targets)} target(s), {workers} worker(s), {method}")

    results: list[Result]
    if ns.decompress:
        decompress_tasks: list[DecompressTask] = [(path, bool(ns.keep)) for path in targets]
        results = parallel_map(method, _decompress_one, decompress_tasks, workers)
    else:
        compress_tasks: list[CompressTask] = [
            (path, compressor, bool(ns.force), bool(ns.keep), ns.level, bool(ns.extreme)) for path in targets
        ]
        results = parallel_map(method, _compress_one, compress_tasks, workers)

    counts: dict[Status, int] = {"ok": 0, "skipped": 0, "error": scan_errors}
    for path, status, message in results:
        counts[status] += 1
        stream = sys.stderr if status == "error" else sys.stdout
        print(f"{status}: {path}: {message}", file=stream)

    print(f"Completed: {counts['ok']} succeeded, {counts['skipped']} skipped, {counts['error']} failed")
    raise SystemExit(1 if counts["error"] else 0)


if __name__ == "__main__":
    mp.freeze_support()
    raise SystemExit(main())
