#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement trydecomp.py, a universal archive and compression-format detector that sniffs magic bytes, identifies the format through layered probes, and extracts the payload into the current working directory with path-traversal protection.

## Goal

A Termux CLI that takes one file of unknown format and answers: what is this, and can it be unpacked? It prints a staged analysis (magic sniff, container probes, raw-stream decoder attempts) and, when at least one probe recognizes the input, extracts everything into the CWD. Input: a single filename passed as argv[1]. Output: human-readable progress and result lines on stdout plus extracted files/directories in the CWD. Exit code 0 when the format was recognized, 2 when nothing was recognized, 1 for usage errors.

## Interface

CLI contract: exactly one argument is accepted. With an argument count other than 2 (program name plus filename) print "Usage: <basename-of-script> <filename>" and return exit code 1. Otherwise run process() on the filename and return 0 if it recognized something, 2 otherwise. Entry point is sys.exit(main(sys.argv)). There is no argparse; parsing is manual.

Public API:

- Detection: frozen-shape dataclass with fields name (str), kind (str: "archive", "stream", "serialized", or "unknown"), mime (str, default "application/octet-stream"), confidence (str, default "medium"; expected values "high", "medium", "low").
- sniff_magic(data: bytes) -> Detection: matches data against a fixed magic table of (signature, offset, Detection) triples. A signature matches when data has at least offset + len(signature) bytes and the slice equals the signature. The first matching "high" confidence entry wins and stops the scan; otherwise a lower-confidence match is kept as a fallback candidate (a later high-confidence match replaces a stored low/medium one). The table must cover, at minimum: zip variants (PK 03 04 normal, PK 05 06 empty, PK 07 08 split; all "archive", mime application/zip), 7z (37 7A BC AF 27 1C), rar4 (Rar! 1A 07 00) and rar5 (Rar! 1A 07 01 00), cab (MSCF), ace (**ACE**), ar/deb (!<arch> followed by newline), rpm (ED AB EE DB), cpio in newc/crc/odc forms (070701, 070702, 070707), xar (xar!), tar (ustar at offset 257), iso9660 (CD001 at offset 0x8001), and the stream formats gzip (1F 8B), compress .Z (1F 9D), bzip2 (BZh), xz (FD 37 7A 58 5A 00), zstd (28 B5 2F FD), lz4 frame (04 22 4D 18) and lz4 legacy (02 21 4C 18, medium confidence), bzip3 (BZ3v1), framed snappy (FF 06 00 00 sNaPpY), plus pickle protocol 4 and 5 headers (80 04, 80 05) as low-confidence "serialized" entries. Each carries a sensible mime type. No match returns Detection("unknown", "unknown", "application/octet-stream", "low").
- _register(name: str, extractor: Callable[[Path], None]) -> None: appends (name, extractor) to a module-level recognition list that accumulates every successful probe of the current run.
- _safe_member_path(base: Path, member: str) -> Path | None: resolves base/member and requires the result to stay inside the resolved base; returns None on ValueError or OSError. This is the zip-slip/tar-slip guard used by every extractor.
- try_* probe functions, each taking a filename string and returning bool: try_libarchive, try_tarfile, try_zipfile, try_py7zr, try_rarfile, try_acefile, try_cabarchive, try_pycdlib, try_pickle(data: bytes). On success each registers its extractor and prints a success line with the entry/file count and first member name; on failure (including a missing optional dependency, an empty archive, or a raised exception) it prints a failure line and returns False. tarfile and zipfile are gated by their is_tarfile/is_zipfile predicates first; rarfile by is_rarfile; pycdlib counts root children via list_children(iso_path="/") skipping "." and ".." and always closes the PyCdlib handle in a finally block; pickle additionally prints an explicit unsafe-on-untrusted-input warning and only runs when the data starts with pickle protocol 4 or 5 bytes, the letter "c", or "(".
- Decompressor machinery: _build_decompressors() -> dict[str, Callable[[bytes], bytes]] returns an ordered mapping always containing the stdlib decoders zlib, raw-deflate (zlib with wbits -15), bz2, gzip, lzma, and, when the corresponding optional package is installed, brotli, zstandard (ZstdDecompressor().decompress), cramjam variants (framed and raw snappy, lz4 frame and block, cramjam zstd, brotli, bzip2), pylzma raw, ppmd7 raw (tries Ppmd7Decoder parameter pairs order 6 with 16 MiB memory, 8 with 32 MiB, 16 with 64 MiB against a 64 MiB output limit, raising ValueError when none match), bzip3, and lzo (decompress with a false flag and an output bound of twenty times the input length). _hint_boost_order(methods, hint) reorders the mapping so any decoder whose name contains the hint's alias substring (gzip, bz2, lzma, zstandard, lz4, snappy, bzip3) is tried first; unknown or non-boostable hints (compress .Z, pickles) leave the order untouched.
- try_stream_decompressors(data: bytes, hint: Detection) -> bool: walks every decoder in boosted order, printing "Trying <name>" then a success or failure line. A decode counts as successful only when output is non-empty and shorter than ten times the input length (suspicious-ratio guard against decoders "succeeding" on noise); every decoder is attempted regardless of earlier results, and each success registers a stream extractor carrying the decoded bytes.
- Extraction functions (each takes the source Path and writes into Path.cwd(), skipping members whose safe-path check fails with a "SKIP (unsafe path)" line): extract_tar and extract_zip extract member by member; extract_rar likewise via rarfile; extract_7z warns listing up to three unsafe names (with an ellipsis when more) but then extracts all members; extract_ace and extract_cab write each file after creating parent directories; extract_iso recursively walks the ISO tree, strips ISO version suffixes of the form ";N" from names, and streams file contents via the pycdlib file handle; extract_libarchive iterates entries, creating directories for isdir entries and copying blocks otherwise; extract_stream(name, blob, src_name) writes the decoded bytes to CWD/src_name with the format's canonical suffix removed when src_name ends with it (.gz, .bz2, .xz, .br, .zst, .sz for snappy, .lz4, .bz3, .lzo, .zz for zlib and raw-deflate), otherwise to src_name + ".out"; extract_pickle unpickles again and writes repr(obj) as UTF-8 text to src.name + ".repr.txt".
- process(filename: str) -> bool and run_extraction(src: Path) -> None as described under Behavior; main(argv: list[str]) -> int implements the CLI contract above.

## Behavior & Invariants

- Three-stage pipeline. Stage 1: read the whole file into bytes (missing file prints an error and returns False; any other read error likewise), print the byte size and the sniff result. Stage 2 (containers): when the hint kind is "archive" or "unknown", run libarchive first as the catch-all (about forty formats), then tarfile, zipfile, py7zr, rarfile, acefile, cabarchive, pycdlib; a "stream" hint skips Stage 2 with an explanatory line (a raw stream is not a container), and a "serialized" hint skips it too. Stage 3 (raw streams): always run try_stream_decompressors with the hint used only to reorder decoders; additionally run try_pickle only when the hint kind is "serialized".
- Recognition accumulates in the module-level list, cleared at the start of each process() call. If at least one probe succeeded, print a success banner and run extraction: each registered extractor runs in registration order inside its own try/except so one failing extractor prints an ERROR line but the rest still run; the list is cleared afterwards. If nothing was recognized, print a failure banner and skip extraction.
- Every probe prints its own progress ("Trying ...") and outcome ("SUCCESS"/"FAILED"/"SKIP" lines) with trailing blank lines, so the transcript is self-explanatory; no logging library is used, all output is print to stdout.
- Extraction target is always the current working directory; member paths that resolve outside it are skipped, never rewritten.
- Optional dependencies are all guarded with try/except ImportError at import time and must degrade gracefully: a missing package only disables its probes/decoders, never crashes the tool. Optional packages: brotli, zstandard, py7zr, cramjam, pylzma, rarfile, libarchive (the libarchive-c binding), pycdlib, cabarchive, acefile, pyppmd, bz3, lzo. libarchive's absence additionally prints a SKIP line from try_libarchive.

## Constraints

- ; module starts with from __future__ import annotations.
- Stdlib modules: bz2, dataclasses, gzip, lzma, pathlib, pickle, sys, typing (Callable), zlib; tarfile and zipfile imported locally inside the functions that use them.
- No argparse, no logging framework, no network. All third-party imports are optional and individually guarded; the tool must run correctly on a bare stdlib environment (losing coverage of non-stdlib formats but not crashing).
- Keep the probe-then-extract architecture: probes only detect and register, extraction happens once, after all probes, so recognition never writes to disk by itself.

## Spec Gaps

- cramjam, pylzma, pyppmd, bz3, and lzo API shapes are described from observed use; exact keyword behavior of those packages (for example lzo's bound semantics) is external.
- The archive_format attribute consulted on libarchive entries is accessed defensively via getattr and may be absent; the display then shows a placeholder.
"""

from __future__ import annotations
import bz2
from dataclasses import dataclass
import gzip
import lzma
from pathlib import Path
import pickle
import sys
from typing import Callable
import zlib


try:
    import brotli as _brotli_mod
except ImportError:
    _brotli_mod = None

try:
    import zstandard as _zstd_mod
except ImportError:
    _zstd_mod = None

try:
    import py7zr as _py7zr_mod
except ImportError:
    _py7zr_mod = None

try:
    import cramjam as _cramjam_mod
except ImportError:
    _cramjam_mod = None

try:
    import pylzma as _pylzma_mod
except ImportError:
    _pylzma_mod = None

try:
    import rarfile as _rarfile_mod
except ImportError:
    _rarfile_mod = None

try:
    import libarchive as _libarchive_mod
except ImportError:
    _libarchive_mod = None

try:
    import pycdlib as _pycdlib_mod
except ImportError:
    _pycdlib_mod = None

try:
    import cabarchive as _cabarchive_mod
except ImportError:
    _cabarchive_mod = None

try:
    import acefile as _acefile_mod
except ImportError:
    _acefile_mod = None

try:
    import pyppmd as _pyppmd_mod
except ImportError:
    _pyppmd_mod = None

try:
    import bz3 as _bz3_mod
except ImportError:
    _bz3_mod = None

try:
    import lzo as _lzo_mod
except ImportError:
    _lzo_mod = None


@dataclass
class Detection:
    name: str
    kind: str
    mime: str = "application/octet-stream"
    confidence: str = "medium"  # "high" | "medium" | "low"


_MAGIC_TABLE: list[tuple[bytes, int, Detection]] = [
    (b"PK\x03\x04", 0, Detection("zip", "archive", "application/zip", "high")),
    (b"PK\x05\x06", 0, Detection("zip (empty)", "archive", "application/zip", "high")),
    (b"PK\x07\x08", 0, Detection("zip (split)", "archive", "application/zip", "high")),
    (b"7z\xbc\xaf\x27\x1c", 0, Detection("7z", "archive", "application/x-7z-compressed", "high")),
    (b"Rar!\x1a\x07\x00", 0, Detection("rar4", "archive", "application/vnd.rar", "high")),
    (b"Rar!\x1a\x07\x01\x00", 0, Detection("rar5", "archive", "application/vnd.rar", "high")),
    (b"MSCF", 0, Detection("cab", "archive", "application/vnd.ms-cab-compressed", "high")),
    (b"**ACE**", 0, Detection("ace", "archive", "application/x-ace-compressed", "high")),
    (b"!<arch>\n", 0, Detection("ar/deb", "archive", "application/x-archive", "high")),
    (b"\xed\xab\xee\xdb", 0, Detection("rpm", "archive", "application/x-rpm", "high")),
    (b"070701", 0, Detection("cpio (newc)", "archive", "application/x-cpio", "high")),
    (b"070702", 0, Detection("cpio (crc)", "archive", "application/x-cpio", "high")),
    (b"070707", 0, Detection("cpio (odc)", "archive", "application/x-cpio", "high")),
    (b"xar!", 0, Detection("xar", "archive", "application/x-xar", "high")),
    (b"ustar", 257, Detection("tar", "archive", "application/x-tar", "high")),
    (b"CD001", 0x8001, Detection("iso9660", "archive", "application/x-iso9660-image", "high")),
    (b"\x1f\x8b", 0, Detection("gzip", "stream", "application/gzip", "high")),
    (b"\x1f\x9d", 0, Detection("compress (.Z)", "stream", "application/x-compress", "high")),
    (b"BZh", 0, Detection("bzip2", "stream", "application/x-bzip2", "high")),
    (b"\xfd7zXZ\x00", 0, Detection("xz", "stream", "application/x-xz", "high")),
    (b"\x28\xb5\x2f\xfd", 0, Detection("zstd", "stream", "application/zstd", "high")),
    (b"\x04\x22\x4d\x18", 0, Detection("lz4 frame", "stream", "application/x-lz4", "high")),
    (b"\x02\x21\x4c\x18", 0, Detection("lz4 legacy", "stream", "application/x-lz4", "medium")),
    (b"BZ3v1", 0, Detection("bzip3", "stream", "application/x-bzip3", "high")),
    (b"\xff\x06\x00\x00sNaPpY", 0, Detection("snappy (framed)", "stream", "application/x-snappy-framed", "high")),
    (b"\x80\x04", 0, Detection("pickle proto 4", "serialized", "application/x-python-pickle", "low")),
    (b"\x80\x05", 0, Detection("pickle proto 5", "serialized", "application/x-python-pickle", "low")),
]


def sniff_magic(data: bytes) -> Detection:
    best: Detection | None = None
    for sig, off, det in _MAGIC_TABLE:
        if len(data) < off + len(sig):
            continue
        if data[off : off + len(sig)] != sig:
            continue
        if best is None or (det.confidence == "high" and best.confidence != "high"):
            best = det
            if det.confidence == "high":
                break
    return best or Detection("unknown", "unknown", "application/octet-stream", "low")


_RECOGNIZED: list[tuple[str, Callable[[Path], None]]] = []


def _register(name: str, extractor: Callable[[Path], None]) -> None:
    _RECOGNIZED.append((name, extractor))


def _safe_member_path(base: Path, member: str) -> Path | None:
    try:
        p = (base / member).resolve()
        p.relative_to(base.resolve())
    except (ValueError, OSError):
        return None
    return p


def try_libarchive(filename: str) -> bool:
    libarchive = _libarchive_mod
    if libarchive is None:
        print("  SKIP: libarchive-c not installed.\n")
        return False

    print("Trying libarchive (catch-all)...")
    try:
        with libarchive.file_reader(filename) as arc:
            entries = list(arc)
        if not entries:
            print("  FAILED: libarchive yielded no entries.\n")
            return False
        first = entries[0].pathname
        fmt = getattr(entries[0], "archive_format", None) or "?"
        print(f"  SUCCESS: libarchive opened {len(entries)} entries [format={fmt}]. First: {first}\n")
        _register("libarchive", extract_libarchive)
        return True
    except Exception as exc:
        print(f"  FAILED: libarchive raised {type(exc).__name__}: {exc}\n")
        return False


def _build_decompressors() -> dict[str, Callable[[bytes], bytes]]:
    methods: dict[str, Callable[[bytes], bytes]] = {
        "zlib": zlib.decompress,
        "raw-deflate": lambda d: zlib.decompress(d, -15),
        "bz2": bz2.decompress,
        "gzip": gzip.decompress,
        "lzma": lzma.decompress,
    }

    brotli = _brotli_mod
    if brotli is not None:
        methods["brotli"] = lambda d: brotli.decompress(d)  # type: ignore[misc]

    zstd = _zstd_mod
    if zstd is not None:

        def _zstd_dec(data: bytes) -> bytes:
            return zstd.ZstdDecompressor().decompress(data)  # type: ignore[union-attr]

        methods["zstandard"] = _zstd_dec

    cramjam = _cramjam_mod
    if cramjam is not None:
        snappy = cramjam.snappy
        lz4 = cramjam.lz4
        cj_zstd = cramjam.zstd
        cj_brotli = cramjam.brotli
        cj_bzip2 = cramjam.bzip2

        methods["snappy (framed)"] = lambda d: bytes(snappy.decompress(d))
        methods["snappy (raw)"] = lambda d: bytes(snappy.decompress_raw(d))
        methods["lz4 (frame)"] = lambda d: bytes(lz4.decompress(d))
        methods["lz4 (block)"] = lambda d: bytes(lz4.decompress_block(d))
        methods["cramjam-zstd"] = lambda d: bytes(cj_zstd.decompress(d))
        methods["cramjam-brotli"] = lambda d: bytes(cj_brotli.decompress(d))
        methods["cramjam-bzip2"] = lambda d: bytes(cj_bzip2.decompress(d))

    pylzma = _pylzma_mod
    if pylzma is not None:

        def _pylzma_dec(data: bytes) -> bytes:
            out = pylzma.decompress(data)  # type: ignore[union-attr]
            return out if isinstance(out, (bytes, bytearray)) else bytes(out)

        methods["pylzma (raw lzma/lzma2)"] = _pylzma_dec

    pyppmd = _pyppmd_mod
    if pyppmd is not None:

        def _ppmd_dec(data: bytes) -> bytes:
            for order, mem in ((6, 16 << 20), (8, 32 << 20), (16, 64 << 20)):
                try:
                    return pyppmd.Ppmd7Decoder(order, mem).decode(data, 64 << 20)  # type: ignore[union-attr]
                except Exception:
                    continue
            raise ValueError("no PPMd7 variant matched")

        methods["ppmd7 (raw)"] = _ppmd_dec

    bz3 = _bz3_mod
    if bz3 is not None:
        methods["bzip3"] = lambda d: bz3.decompress(d)  # type: ignore[misc]

    lzo = _lzo_mod
    if lzo is not None:
        methods["lzo"] = lambda d: lzo.decompress(d, False, len(d) * 20)  # type: ignore[misc]

    return methods


def _hint_boost_order(
    methods: dict[str, Callable[[bytes], bytes]], hint: Detection
) -> dict[str, Callable[[bytes], bytes]]:
    if hint.kind == "unknown":
        return methods

    aliases = {
        "gzip": "gzip",
        "bzip2": "bz2",
        "xz": "lzma",
        "zstd": "zstandard",
        "lz4 frame": "lz4",
        "lz4 legacy": "lz4",
        "snappy (framed)": "snappy",
        "bzip3": "bzip3",
        "compress (.Z)": None,
        "pickle proto 4": None,
        "pickle proto 5": None,
    }
    key = aliases.get(hint.name)
    if not key:
        return methods

    preferred = {k: v for k, v in methods.items() if key in k.lower()}
    rest = {k: v for k, v in methods.items() if k not in preferred}
    return {**preferred, **rest}


def try_stream_decompressors(data: bytes, hint: Detection) -> bool:
    methods = _hint_boost_order(_build_decompressors(), hint)
    success = False
    for name, func in methods.items():
        try:
            print(f"Trying {name}...")
            out = func(data)
            if out and len(out) < len(data) * 10:
                print(f"  SUCCESS: {name} decoded {len(out)} bytes.\n")
                _register(name, (lambda p, blob=out, n=name: extract_stream(n, blob, p.name)))
                success = True
            else:
                print(f"  FAILED: {name} produced {len(out or b'')} bytes (suspicious ratio).\n")
        except Exception as exc:
            print(f"  FAILED: {name}: {type(exc).__name__}: {exc}\n")
    return success


def try_tarfile(filename: str) -> bool:
    import tarfile

    if not tarfile.is_tarfile(filename):
        return False
    try:
        print("Trying tarfile (stdlib)...")
        with tarfile.open(filename, "r") as tar:
            members = tar.getmembers()
        if not members:
            print("  FAILED: tar is empty.\n")
            return False
        print(f"  SUCCESS: tar with {len(members)} members. First: {members[0].name}\n")
        _register("tar", extract_tar)
        return True
    except Exception as exc:
        print(f"  FAILED: tarfile: {type(exc).__name__}: {exc}\n")
        return False


def try_zipfile(filename: str) -> bool:
    import zipfile

    if not zipfile.is_zipfile(filename):
        return False
    try:
        print("Trying zipfile (stdlib)...")
        with zipfile.ZipFile(filename, "r") as zf:
            names = zf.namelist()
        if not names:
            print("  FAILED: zip is empty.\n")
            return False
        print(f"  SUCCESS: zip with {len(names)} files. First: {names[0]}\n")
        _register("zip", extract_zip)
        return True
    except Exception as exc:
        print(f"  FAILED: zipfile: {type(exc).__name__}: {exc}\n")
        return False


def try_py7zr(filename: str) -> bool:
    py7zr = _py7zr_mod
    if py7zr is None:
        return False
    try:
        print("Trying py7zr (7z)...")
        with py7zr.SevenZipFile(filename, mode="r") as z:
            names = z.getnames()
        if not names:
            print("  FAILED: 7z archive is empty.\n")
            return False
        print(f"  SUCCESS: 7z with {len(names)} files. First: {names[0]}\n")
        _register("7z", extract_7z)
        return True
    except Exception as exc:
        print(f"  FAILED: py7zr: {type(exc).__name__}: {exc}\n")
        return False


def try_rarfile(filename: str) -> bool:
    rarfile = _rarfile_mod
    if rarfile is None:
        return False
    if not rarfile.is_rarfile(filename):
        return False
    try:
        print("Trying rarfile...")
        with rarfile.RarFile(filename) as rf:
            names = rf.namelist()
        if not names:
            print("  FAILED: rar is empty.\n")
            return False
        print(f"  SUCCESS: rar with {len(names)} files. First: {names[0]}\n")
        _register("rar", extract_rar)
        return True
    except Exception as exc:
        print(f"  FAILED: rarfile: {type(exc).__name__}: {exc}\n")
        return False


def try_acefile(filename: str) -> bool:
    acefile = _acefile_mod
    if acefile is None:
        return False
    try:
        print("Trying acefile...")
        with acefile.open(filename) as af:
            names = [m.filename for m in af.members()]
        if not names:
            print("  FAILED: ace is empty.\n")
            return False
        print(f"  SUCCESS: ace with {len(names)} files. First: {names[0]}\n")
        _register("ace", extract_ace)
        return True
    except Exception as exc:
        print(f"  FAILED: acefile: {type(exc).__name__}: {exc}\n")
        return False


def try_cabarchive(filename: str) -> bool:
    cabarchive = _cabarchive_mod
    if cabarchive is None:
        return False
    try:
        print("Trying cabarchive...")
        with open(filename, "rb") as fp:
            cf = cabarchive.CabArchive(fp)
            names = [f.filename for f in cf.files]
        if not names:
            print("  FAILED: cab is empty.\n")
            return False
        print(f"  SUCCESS: cab with {len(names)} files. First: {names[0]}\n")
        _register("cab", extract_cab)
        return True
    except Exception as exc:
        print(f"  FAILED: cabarchive: {type(exc).__name__}: {exc}\n")
        return False


def try_pycdlib(filename: str) -> bool:
    pycdlib = _pycdlib_mod
    if pycdlib is None:
        return False
    iso = pycdlib.PyCdlib()
    try:
        print("Trying pycdlib (ISO/UDF)...")
        iso.open(filename)
        count, first = 0, None
        for child in iso.list_children(iso_path="/"):
            if child is None:
                continue
            name = child.file_identifier().decode(errors="replace")
            if name in (".", ".."):
                continue
            if first is None:
                first = name
            count += 1
        if not count:
            print("  FAILED: ISO has no root entries.\n")
            return False
        print(f"  SUCCESS: ISO/UDF with {count} root entries. First: {first}\n")
        _register("iso", extract_iso)
        return True
    except Exception as exc:
        print(f"  FAILED: pycdlib: {type(exc).__name__}: {exc}\n")
        return False
    finally:
        try:
            iso.close()
        except Exception:
            pass


def try_pickle(data: bytes) -> bool:
    if not (
        data.startswith(b"\x80\x04") or data.startswith(b"\x80\x05") or data.startswith(b"c") or data.startswith(b"(")
    ):
        return False
    try:
        print("Trying pickle (WARNING: unsafe on untrusted input)...")
        obj = pickle.loads(data)
        print(f"  SUCCESS: pickle decoded → {type(obj).__name__}\n")
        _register("pickle", extract_pickle)
        return True
    except Exception as exc:
        print(f"  FAILED: pickle: {type(exc).__name__}: {exc}\n")
        return False


def extract_tar(src: Path) -> None:
    import tarfile

    with tarfile.open(src, "r") as tar:
        for m in tar.getmembers():
            if _safe_member_path(Path.cwd(), m.name) is None:
                print(f"    SKIP (unsafe path): {m.name}")
                continue
            tar.extract(m, path=Path.cwd())


def extract_zip(src: Path) -> None:
    import zipfile

    with zipfile.ZipFile(src, "r") as zf:
        for info in zf.infolist():
            if _safe_member_path(Path.cwd(), info.filename) is None:
                print(f"    SKIP (unsafe path): {info.filename}")
                continue
            zf.extract(info, path=Path.cwd())


def extract_7z(src: Path) -> None:
    py7zr = _py7zr_mod
    if py7zr is None:
        return
    with py7zr.SevenZipFile(src, mode="r") as z:
        unsafe = [n for n in z.getnames() if _safe_member_path(Path.cwd(), n) is None]
        if unsafe:
            print(f"    SKIP unsafe members: {unsafe[:3]}{' …' if len(unsafe) > 3 else ''}")
        z.extractall(path=Path.cwd())


def extract_rar(src: Path) -> None:
    rarfile = _rarfile_mod
    if rarfile is None:
        return
    with rarfile.RarFile(src) as rf:
        for info in rf.infolist():
            if _safe_member_path(Path.cwd(), info.filename) is None:
                print(f"    SKIP (unsafe path): {info.filename}")
                continue
            rf.extract(info, path=Path.cwd())


def extract_ace(src: Path) -> None:
    acefile = _acefile_mod
    if acefile is None:
        return
    with acefile.open(src) as af:
        for member in af.members():
            target = _safe_member_path(Path.cwd(), member.filename)
            if target is None:
                print(f"    SKIP (unsafe path): {member.filename}")
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "wb") as out:
                af.extract(member, out)


def extract_cab(src: Path) -> None:
    cabarchive = _cabarchive_mod
    if cabarchive is None:
        return
    with open(src, "rb") as fp:
        cf = cabarchive.CabArchive(fp)
        for f in cf.files:
            target = _safe_member_path(Path.cwd(), f.filename)
            if target is None:
                print(f"    SKIP (unsafe path): {f.filename}")
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(f.read())


def extract_iso(src: Path) -> None:
    pycdlib = _pycdlib_mod
    if pycdlib is None:
        return
    iso = pycdlib.PyCdlib()
    iso.open(str(src))
    try:

        def _walk(path: str) -> None:
            for child in iso.list_children(iso_path=path):
                if child is None:
                    continue
                name = child.file_identifier().decode(errors="replace")
                if name in (".", ".."):
                    continue
                clean = name.split(";", 1)[0]
                child_path = f"{path.rstrip('/')}/{name}"
                target = _safe_member_path(Path.cwd(), clean)
                if target is None:
                    print(f"    SKIP (unsafe path): {clean}")
                    continue
                if child.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    _walk(child_path + "/")
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with open(target, "wb") as out:
                        iso.get_file_from_iso_fp(out, iso_path=child_path)

        _walk("/")
    finally:
        iso.close()


def extract_libarchive(src: Path) -> None:
    libarchive = _libarchive_mod
    if libarchive is None:
        return
    with libarchive.file_reader(str(src)) as arc:
        for entry in arc:
            target = _safe_member_path(Path.cwd(), entry.pathname)
            if target is None:
                print(f"    SKIP (unsafe path): {entry.pathname}")
                continue
            if entry.isdir:
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "wb") as out:
                for block in entry.get_blocks():
                    out.write(block)


def extract_stream(name: str, blob: bytes, src_name: str) -> None:
    suffixes = {
        "gzip": ".gz",
        "bz2": ".bz2",
        "lzma": ".xz",
        "brotli": ".br",
        "zstandard": ".zst",
        "snappy (framed)": ".sz",
        "snappy (raw)": ".sz",
        "lz4 (frame)": ".lz4",
        "lz4 (block)": ".lz4",
        "bzip3": ".bz3",
        "lzo": ".lzo",
        "raw-deflate": ".zz",
        "zlib": ".zz",
    }
    ext = suffixes.get(name)
    if ext and src_name.endswith(ext):
        stem = src_name[: -len(ext)]
    else:
        stem = src_name + ".out"

    target = Path.cwd() / stem
    target.write_bytes(blob)
    print(f"    WROTE: {target.name} ({len(blob)} bytes)")


def extract_pickle(src: Path) -> None:
    obj = pickle.loads(src.read_bytes())
    out = Path.cwd() / (src.name + ".repr.txt")
    out.write_text(repr(obj), encoding="utf-8")
    print(f"    WROTE: {out.name} (repr of {type(obj).__name__})")


def run_extraction(src: Path) -> None:
    if not _RECOGNIZED:
        print("Nothing recognized — no extraction performed.\n")
        return
    print(f"═══ Extracting to: {Path.cwd()} ═══\n")
    for name, extractor in _RECOGNIZED:
        print(f"→ {name}")
        try:
            extractor(src)
            print(f"  DONE: {name}\n")
        except Exception as exc:
            print(f"  ERROR: {name}: {type(exc).__name__}: {exc}\n")
    _RECOGNIZED.clear()


def process(filename: str) -> bool:
    print(f"═══ Analyzing: {filename} ═══\n")
    _RECOGNIZED.clear()

    try:
        data = Path(filename).read_bytes()
    except FileNotFoundError:
        print(f"Error: file not found: {filename}\n")
        return False
    except Exception as exc:
        print(f"Error reading {filename}: {exc}\n")
        return False

    print(f"File size: {len(data)} bytes\n")

    hint = sniff_magic(data)
    print(f"[STAGE 1] Magic sniff → {hint.name} (kind={hint.kind}, mime={hint.mime}, confidence={hint.confidence})\n")

    success = False

    print("[STAGE 2] libarchive catch-all")
    if hint.kind == "stream":
        print(f"  SKIP: magic says {hint.name} is a raw stream, not a container.\n")
    elif hint.kind == "serialized":
        print("  SKIP: magic says this is a serialized object.\n")
    else:
        if try_libarchive(filename):
            success = True
        success |= try_tarfile(filename)
        success |= try_zipfile(filename)
        success |= try_py7zr(filename)
        success |= try_rarfile(filename)
        success |= try_acefile(filename)
        success |= try_cabarchive(filename)
        success |= try_pycdlib(filename)

    print("[STAGE 3] Byte-stream decompressors")
    if try_stream_decompressors(data, hint):
        success = True

    if hint.kind == "serialized":
        success |= try_pickle(data)

    if success:
        print("✔ At least one format was successfully recognized.\n")
        run_extraction(Path(filename))
    else:
        print("✘ No compression or archive format was recognized.\n")
    return success


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(f"Usage: {Path(argv[0]).name} <filename>\n")
        return 1
    return 0 if process(argv[1]) else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
