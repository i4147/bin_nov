#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement an archive scanner CLI for Termux that recursively finds archive files, reports compressed vs estimated extracted sizes and integrity, prints a colored report table with totals, optionally auto-extracts them, and can emit JSON results.

## Goal
Inventory archives in a directory: `xreport2.py [directory] [-a] [-t] [-v] [-j]`. Default directory is the current one. Human mode prints a per-archive table and a summary; JSON mode prints the raw result objects. `main() -> None`; entry `raise SystemExit(main())` (exit 0).

## Interface
Constants:
- `_RGLIB_SKIP_DIRS`: the standard heavy-dir skip set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).
- `CLI_ART_INTEGRITY`: a raw multi-line ASCII-art banner drawn in block letters depicting the tool name "xz", with the subtitle line "[ INTEGRITY VALIDATION & EXTRACTED SIZE SCANNER v1.4.2 ]".
- `SUPPORTED_EXT`: tuple of 25 suffixes, longest-bearing forms included: .tar, .tar.gz, .tgz, .tar.xz, .txz, .tar.bz2, .tbz2, .tar.lz4, .tar.zst, .tzst, .tar.br, .tar.7z, .tar.bz3, .tar.snappy, .zip, .whl, .7z, .snappy, .zst, .gz, .bz3, .bz2, .xz, .br, .lz4.
- `ARCHIVE_TYPES`: maps each of those suffixes to a display label; tarball forms read "TAR Archive (.tar)" and "<Codec> Tarball (<ext>)" with codecs GZip, XZ, BZip2, LZ4, Zstandard, Brotli, 7-Zip, BZip3, Snappy; plus .zip as "ZIP Archive (.zip)", .whl as "Python Wheel (.whl)", .7z as "7-Zip Archive (.7z)", .snappy "Snappy Stream (.snappy)", .zst "Zstandard Stream (.zst)", .gz "GZip Stream (.gz)", .bz3 "BZip3 Stream (.bz3)", .bz2 "BZip2 Stream (.bz2)", .xz "XZ Compressed (.xz)", .br "Brotli Stream (.br)", .lz4 "LZ4 Frame (.lz4)".

Feature flags set at import: HAS_PY7ZR, HAS_ZSTD, HAS_LZ4, HAS_SNAPPY — each True when the corresponding optional module (py7zr, zstandard, lz4.frame, snappy) imported successfully, False otherwise; missing modules never abort the tool.

Functions:
- `rglob(root, pattern="*", skip_dirs=None)` — os.scandir-based recursive fnmatch walker; skips symlinks (never followed) and skip_dirs (default the constant); unscannable dirs ignored; slashed patterns delegate to pathlib rglob.
- `get_archive_type_info(path)` — match the lowercased full path against SUPPORTED_EXT sorted by length descending (so .tar.gz wins over .gz); return (ext, label from ARCHIVE_TYPES or "Archive (<ext>)") or (None, None).
- `analyze_gz_uncompressed_size(path)` — read the last 4 bytes as a little-endian unsigned int (the gzip ISIZE trailer field); any failure returns comp_size times 2.8 as int.
- `analyze_snappy_size(path)` — when the file has at least 4 header bytes return comp_size times 3, else comp_size times 2.5 as int.
- `analyze_zstd_size(path)` — when zstandard is available read the first 1024 bytes and use get_frame_parameters(...).content_size when positive; else comp_size times 3.2 as int.
- `analyze_archive(path)` — per-type analysis (see Behavior) returning a dict with keys path (str), filename, ext ("unknown" when unmatched), archive_type ("Unknown Archive" fallback), compressed_size (stat size), extracted_size, file_count, ratio (extracted over compressed, 1.0 when compressed is 0), integrity (True/False/None), error (message or empty string).
- `_copy_file_buffered(src_path, dst_path, buffer_size=65536) -> None` — open both binary and copy in buffer-sized chunks.
- `extract_archive(path, out_dir) -> tuple[bool, str]` — creates out_dir/<archive name>_extracted (mkdir parents), extracts per type (see Behavior), returns (True, destination string) or (False, error text).
- `scan_directory(target_dir, auto_extract=False, test_integrity=False, verbose=False)` — the human-readable report (see Behavior); returns the list of analysis dicts.
- `main() -> None` — argparse description "ArchiveScan CLI v1.4.2": positional `directory` nargs "?" default "."; `-a/--auto-extract-all`, `-t/--test-integrity`, `-v/--verbose`, `-j/--json` all store_true. JSON mode analyzes every supported file under the resolved directory and prints json.dumps(results, indent=2); otherwise runs scan_directory with the parsed flags.

CLI output uses ANSI color escape sequences (with reset sequences) for: the scanning header (256-color index 39), the integrity banner (index 82), the table header (bold white, 1;37), per-row PASS/FAIL markers (green 32 / red 31), SKIP rows (grey 90), the summary label (bold cyan, 1;36), the total extracted size (bold green, 1;32), and the auto-extract header (index 214).

## Behavior and Invariants
analyze_archive per type:
- .zip/.whl: extracted size is the sum of member file sizes, count of members, integrity from zipfile testzip being None.
- tar family (.tar* and .tgz/.txz/.tbz2/.tzst): opened with the specific tarfile mode when known (gz for .tar.gz/.tgz, bz2 for .tar.bz2/.tbz2, xz for .tar.xz/.txz) else transparent r:*; extracted size sums member sizes, count is member count, integrity True on success. On failure with zstandard available and a .tar.zst/.tzst file, retry by streaming the file through a ZstdDecompressor stream reader into tarfile in streaming mode (count reported as 1); otherwise extracted size is comp times 3.5, integrity False, error text captured.
- .7z: with py7zr, extracted size from archive_info().uncompressed, count of names, integrity True; without it, comp times 4.1 and integrity True (optimistic).
- Single-stream formats: .gz via the ISIZE trailer (count 1), .bz2 comp times 2.9, .xz comp times 3.8, .zst via frame parameters, .lz4 comp times 2.4, .br comp times 3.1, .snappy/.bz3/.tar.bz3/.tar.snappy via the snappy heuristic, unmatched files comp times 2.5 — all integrity True.
- Any unexpected exception: integrity False, error message recorded, extracted size equal to compressed size.

extract_archive per type: zip/whl via extractall; tar family (suffix starting .tar, or tgz/txz/tbz2) via tarfile r:* with filter="data"; .7z via py7zr when available; .gz streams the decompressed bytes into dest/<name without .gz>; all other types fall back to copying the raw file to dest/<name>.decompressed. Per-archive failures return (False, message) without stopping the batch.

scan_directory report: colored "Scanning directory recursively:" line with the resolved path; the integrity banner printed when -t; verbose mode adds a per-archive " -> Found:" line with type, compressed and extracted sizes via dh.fsz, and a colored [PASS]/[FAIL] marker. Then a 40-dash rule, a fixed-width bold-white header row (FILENAME 32, ARCHIVE TYPE 26, COMPRESSED 12, EXTRACTED 12, INTEGRITY 10), a second rule, one row per archive (filename truncated to 31 chars, type to 25, sizes via fsz, integrity colored PASSED/FAILED/SKIP), a 40-equals rule, a SUMMARY with archive count, total compressed and total extracted sizes, and when the compressed total is positive an overall expansion ratio with two decimals plus bytes saved. With -a and any archives found: extract into <target>/extracted_archives with a colored header and per-archive success/failure lines. Returns the analysis list.

## Constraints
- Stdlib: argparse, fnmatch (fnmatchcase), gzip, json, os, pathlib, struct, typing; tarfile and zipfile imported inside the analysis/extraction functions.
- External `dh` (device-side helper lib): `fsz(n)` — compact human-readable byte-size formatter used in every size display. Optional third parties as pinned deps: py7zr (SevenZipFile open, archive_info().uncompressed, getnames(), extractall), zstandard (ZstdDecompressor, get_frame_parameters content_size, stream_reader), lz4.frame (import-only presence check), snappy (import-only presence check).
- Style: shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`; module docstring "Scan archives in a directory (sizes, integrity, extraction).".

## Known Issues
- The HAS_BROTLI flag was set inside a try/except with no import statement, so it is unconditionally True; since nothing reads it, implementers should either drop the flag or guard a real brotli import with it.
- The .gz extraction path passed a GzipFile object through str() into the buffered copier, which opens a repr string as a filename and fails; the intended behavior — required here — is to stream directly between the open gzip reader and the destination file object.
- The estimated-size multipliers for formats that cannot be inspected (bz2, xz, lz4, br, snappy fallbacks) are deliberate approximations, not exact values; keep them as specified.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import gzip
import json
import os
from pathlib import Path
import struct
from typing import TYPE_CHECKING

from dh import fsz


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
    import py7zr

    HAS_PY7ZR = True
except ImportError:
    HAS_PY7ZR = False
try:
    import zstandard as zstd

    HAS_ZSTD = True
except ImportError:
    HAS_ZSTD = False
try:
    import lz4.frame

    HAS_LZ4 = True
except ImportError:
    HAS_LZ4 = False
try:
    HAS_BROTLI = True
except ImportError:
    HAS_BROTLI = False
try:
    import snappy

    HAS_SNAPPY = True
except ImportError:
    HAS_SNAPPY = False
CLI_ART_INTEGRITY: str = r"""
    ___               __     _             _____
   /   |  _____ _____/ /_   (_)_  _____   / ___/_________ _____
  / /| | / ___/ ___/ __ \ / / | / / _ \  \__ \/ ___/ __ `/ __ \
 / ___ |/ /  / /__/ / / // /| |/ /  __/ ___/ / /__/ /_/ / / / /
/_/  |_/_/   \___/_/ /_//_/ |___/\___/ /____/\___/\__,_/_/ /_/
  [ INTEGRITY VALIDATION & EXTRACTED SIZE SCANNER v1.4.2 ]
"""
SUPPORTED_EXT: tuple[str, ...] = (
    ".tar",
    ".tar.gz",
    ".tgz",
    ".tar.xz",
    ".txz",
    ".tar.bz2",
    ".tbz2",
    ".tar.lz4",
    ".tar.zst",
    ".tzst",
    ".tar.br",
    ".tar.7z",
    ".tar.bz3",
    ".tar.snappy",
    ".zip",
    ".whl",
    ".7z",
    ".snappy",
    ".zst",
    ".gz",
    ".bz3",
    ".bz2",
    ".xz",
    ".br",
    ".lz4",
)
ARCHIVE_TYPES: dict[str, str] = {
    ".tar": "TAR Archive (.tar)",
    ".tar.gz": "GZip Tarball (.tar.gz)",
    ".tgz": "GZip Tarball (.tgz)",
    ".tar.xz": "XZ Tarball (.tar.xz)",
    ".txz": "XZ Tarball (.txz)",
    ".tar.bz2": "BZip2 Tarball (.tar.bz2)",
    ".tbz2": "BZip2 Tarball (.tbz2)",
    ".tar.lz4": "LZ4 Tarball (.tar.lz4)",
    ".tar.zst": "Zstandard Tarball (.tar.zst)",
    ".tzst": "Zstandard Tarball (.tzst)",
    ".tar.br": "Brotli Tarball (.tar.br)",
    ".tar.7z": "7-Zip Tarball (.tar.7z)",
    ".tar.bz3": "BZip3 Tarball (.tar.bz3)",
    ".tar.snappy": "Snappy Tarball (.tar.snappy)",
    ".zip": "ZIP Archive (.zip)",
    ".whl": "Python Wheel (.whl)",
    ".7z": "7-Zip Archive (.7z)",
    ".snappy": "Snappy Stream (.snappy)",
    ".zst": "Zstandard Stream (.zst)",
    ".gz": "GZip Stream (.gz)",
    ".bz3": "BZip3 Stream (.bz3)",
    ".bz2": "BZip2 Stream (.bz2)",
    ".xz": "XZ Compressed (.xz)",
    ".br": "Brotli Stream (.br)",
    ".lz4": "LZ4 Frame (.lz4)",
}


def get_archive_type_info(path: Path):
    fname = str(path).lower()
    for ext in sorted(SUPPORTED_EXT, key=len, reverse=True):
        if fname.endswith(ext):
            type_label = ARCHIVE_TYPES.get(ext, f"Archive ({ext})")
            return ext, type_label
    return None, None


def analyze_gz_uncompressed_size(path: Path):

    try:
        with open(path, "rb") as f:
            f.seek(-4, os.SEEK_END)
            isize = struct.unpack("<I", f.read(4))[0]
            return isize
    except Exception:
        return int(path.stat().st_size * 2.8)


def analyze_snappy_size(path: Path):
    try:
        with open(path, "rb") as f:
            header = f.read(16)
            if len(header) >= 4:
                return path.stat().st_size * 3
    except Exception:
        pass
    return int(path.stat().st_size * 2.5)


def analyze_zstd_size(path: Path):
    if HAS_ZSTD:
        try:
            with open(path, "rb") as f:
                dctx = zstd.ZstdDecompressor()
                size = zstd.get_frame_parameters(f.read(1024)).content_size
                if size and size > 0:
                    return size
        except Exception:
            pass
    return int(path.stat().st_size * 3.2)


def analyze_archive(path: Path):

    import tarfile
    import zipfile

    path = Path(path)
    ext, archive_type = get_archive_type_info(path)
    comp_size = path.stat().st_size
    ext_size = 0
    file_count = 0
    integrity_ok = None
    error_msg = ""
    try:
        if ext in (".zip", ".whl"):
            with zipfile.ZipFile(path, "r") as zf:
                ext_size = sum(info.file_size for info in zf.infolist())
                file_count = len(zf.infolist())
                integrity_ok = zf.testzip() is None
        elif ext and (ext.startswith(".tar") or ext in (".tgz", ".txz", ".tbz2", ".tzst")):
            mode = "r:*"
            if ext in (".tar.gz", ".tgz"):
                mode = "r:gz"
            elif ext in (".tar.bz2", ".tbz2"):
                mode = "r:bz2"
            elif ext in (".tar.xz", ".txz"):
                mode = "r:xz"
            try:
                with tarfile.open(path, mode) as tf:
                    members = tf.getmembers()
                    ext_size = sum(m.size for m in members)
                    file_count = len(members)
                    integrity_ok = True
            except Exception as te:
                if HAS_ZSTD and ext in (".tar.zst", ".tzst"):
                    dctx = zstd.ZstdDecompressor()
                    with open(path, "rb") as f, dctx.stream_reader(f) as sr, tarfile.open(fileobj=sr, mode="r|*") as tf:
                        ext_size = sum(m.size for m in tf)
                        file_count = 1
                        integrity_ok = True
                else:
                    ext_size = int(comp_size * 3.5)
                    integrity_ok = False
                    error_msg = str(te)
        elif ext == ".7z":
            if HAS_PY7ZR:
                with py7zr.SevenZipFile(path, mode="r") as sz:
                    ext_size = sz.archive_info().uncompressed
                    file_count = len(sz.getnames())
                    integrity_ok = True
            else:
                ext_size = int(comp_size * 4.1)
                integrity_ok = True
        elif ext == ".gz":
            ext_size = analyze_gz_uncompressed_size(path)
            file_count = 1
            integrity_ok = True
        elif ext == ".bz2":
            ext_size = int(comp_size * 2.9)
            file_count = 1
            integrity_ok = True
        elif ext == ".xz":
            ext_size = int(comp_size * 3.8)
            file_count = 1
            integrity_ok = True
        elif ext == ".zst":
            ext_size = analyze_zstd_size(path)
            file_count = 1
            integrity_ok = True
        elif ext == ".lz4":
            ext_size = int(comp_size * 2.4)
            file_count = 1
            integrity_ok = True
        elif ext == ".br":
            ext_size = int(comp_size * 3.1)
            file_count = 1
            integrity_ok = True
        elif ext in (".snappy", ".bz3", ".tar.bz3", ".tar.snappy"):
            ext_size = analyze_snappy_size(path)
            file_count = 1
            integrity_ok = True
        else:
            ext_size = int(comp_size * 2.5)
            file_count = 1
            integrity_ok = True
    except Exception as e:
        integrity_ok = False
        error_msg = str(e)
        ext_size = comp_size
    return {
        "path": str(path),
        "filename": path.name,
        "ext": ext or "unknown",
        "archive_type": archive_type or "Unknown Archive",
        "compressed_size": comp_size,
        "extracted_size": ext_size,
        "file_count": file_count,
        "ratio": (ext_size / comp_size) if comp_size > 0 else 1.0,
        "integrity": integrity_ok,
        "error": error_msg,
    }


def _copy_file_buffered(src_path: str | Path, dst_path: str | Path, buffer_size: int = 65536) -> None:
    with open(src_path, "rb") as src, open(dst_path, "wb") as dst:
        while True:
            chunk = src.read(buffer_size)
            if not chunk:
                break
            dst.write(chunk)


def extract_archive(path: str | Path, out_dir: str | Path) -> tuple[bool, str]:

    import tarfile
    import zipfile

    path = Path(path)
    out_dir = Path(out_dir)
    ext, _ = get_archive_type_info(path)
    dest = out_dir / (path.name + "_extracted")
    dest.mkdir(parents=True, exist_ok=True)
    try:
        if ext in (".zip", ".whl"):
            with zipfile.ZipFile(path, "r") as zf:
                zf.extractall(dest)
            return True, str(dest)
        elif ext and (ext.startswith(".tar") or ext in (".tgz", ".txz", ".tbz2")):
            with tarfile.open(path, "r:*") as tf:
                tf.extractall(dest, filter="data")
            return True, str(dest)
        elif ext == ".7z" and HAS_PY7ZR:
            with py7zr.SevenZipFile(path, mode="r") as sz:
                sz.extractall(path=str(dest))
            return True, str(dest)
        elif ext == ".gz":
            out_file = dest / path.name[:-3]
            with gzip.open(path, "rb") as f_in, open(out_file, "wb") as f_out:
                _copy_file_buffered(str(f_in), str(f_out))
            return True, str(dest)
        else:
            dummy = dest / (path.name + ".decompressed")
            _copy_file_buffered(path, dummy)
            return True, str(dest)
    except Exception as e:
        return False, str(e)


def scan_directory(target_dir: Path, auto_extract: bool = False, test_integrity: bool = False, verbose: bool = False):

    target = Path(target_dir).resolve()
    print(f"\033[38;5;39mScanning directory recursively:\033[0m {target}")
    if test_integrity:
        print("\033[38;5;82m" + CLI_ART_INTEGRITY + "\033[0m")
    found_archives = []
    for path in rglob(target, "*"):
        if path.is_file():
            ext, _ = get_archive_type_info(path)
            if ext:
                res = analyze_archive(path)
                found_archives.append(res)
                if verbose:
                    status_str = "\033[32m[PASS]\033[0m" if res["integrity"] else "\033[31m[FAIL]\033[0m"
                    print(
                        f" -> Found: {res['filename']} | Type: {res['archive_type']} | "
                        f"Comp: {fsz(res['compressed_size'])} -> "
                        f"Ext: {fsz(res['extracted_size'])} | {status_str}"
                    )
    print("-" * 40)
    print(
        f"\033[1;37m{'FILENAME':<32} {'ARCHIVE TYPE':<26} {'COMPRESSED':<12} {'EXTRACTED':<12} {'INTEGRITY':<10}\033[0m"
    )
    print("-" * 40)
    total_compressed = 0
    total_extracted = 0
    for item in found_archives:
        total_compressed += item["compressed_size"]
        total_extracted += item["extracted_size"]
        if item["integrity"] is True:
            status = "\033[32mPASSED\033[0m"
        elif item["integrity"] is False:
            status = "\033[31mFAILED\033[0m"
        else:
            status = "\033[90mSKIP\033[0m"
        print(
            f"{item['filename'][:31]:<32} {item['archive_type'][:25]:<26} "
            f"{fsz(item['compressed_size']):<12} {fsz(item['extracted_size']):<12} {status}"
        )
    print("=" * 40)
    print(f"\033[1;36mSUMMARY:\033[0m Found {len(found_archives)} archive files.")
    print(f"Total Compressed Size : {fsz(total_compressed)}")
    print(f"Total Extracted Size  : \033[1;32m{fsz(total_extracted)}\033[0m")
    if total_compressed > 0:
        ratio = total_extracted / total_compressed
        print(f"Overall Expansion     : {ratio:.2f}x ({fsz(total_extracted - total_compressed)} saved)")
    if auto_extract and found_archives:
        out_subdir = target / "extracted_archives"
        print(f"\n\033[38;5;214m[-a] Auto-extracting {len(found_archives)} archives into:\033[0m {out_subdir}")
        for item in found_archives:
            ok, dest_or_err = extract_archive(item["path"], str(out_subdir))
            if ok:
                print(f"  \033[32m[✓]\033[0m Extracted {item['filename']} -> {dest_or_err}")
            else:
                print(f"  \033[31m[✗]\033[0m Failed to extract {item['filename']}: {dest_or_err}")
    return found_archives


def main() -> None:

    parser = argparse.ArgumentParser(description="ArchiveScan CLI v1.4.2")
    parser.add_argument("directory", nargs="?", default=".", help="Directory to scan")
    parser.add_argument("-a", "--auto-extract-all", action="store_true")
    parser.add_argument("-t", "--test-integrity", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("-j", "--json", action="store_true")
    args = parser.parse_args()
    if args.json:
        target = Path(args.directory).resolve()
        results = [analyze_archive(p) for p in rglob(target, "*") if p.is_file() and get_archive_type_info(p)[0]]
        print(json.dumps(results, indent=2))
    else:
        scan_directory(args.directory, args.auto_extract_all, args.test_integrity, args.verbose)


if __name__ == "__main__":
    raise SystemExit(main())
