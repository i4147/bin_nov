#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an archive hygiene tool that strips Requires-Dist lines from packaging metadata files (loose or inside zip/wheel/tar archives) and logs every removed line.

## Goal

Run from the current directory on-device (Android/Termux, log at /sdcard/reqz.txt). Find METADATA / PKGINFO / PKG-INFO files (plus *.metadata) and .zip/.whl/.tar.gz/.tgz/.tar archives below the cwd, remove every line starting with "Requires-Dist:" from the metadata payloads, rewrite archives in place, then print all removed lines and append them to the log file. No command-line arguments.

## Interface

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path] (shared walk helper)
- is_wheel_ok(path: Path) -> bool
- is_valid_archive(path: str | Path) -> bool
- _check_tar(path: str | Path, mode: str) -> bool
- _check_brotli_file(path) / _check_zstd_file(path) / _check_lz4_file(path) / _check_lzma_file(path) -> bool
- _check_tar_with_brotli(path) / _check_tar_with_lz4(path) / _check_tar_with_lzma(path) -> bool
- _check_tar_with_zstd(path) -> bool
- _check_tar_bytes(raw: bytes) -> bool
- clean_text(text: str) -> tuple[str, list[str]]
- clean_file(path: Path) -> None
- process_zip(path: Path) -> None
- process_tar(path: Path) -> None
- dispatch_archive(path: Path) -> None
- find_files_to_process() -> list[Path]
- main() -> None

Constants: TARGET_FILES = {"METADATA", "PKGINFO", "PKG-INFO"}; PREFIX = "Requires-Dist:"; LOG_FILE = Path("/sdcard/reqz.txt"); a module-level removed_lines_accumulator list.

Third parties (imported lazily inside the validators): brotlicffi.decompress(bytes), zstandard.ZstdDecompressor().decompress(bytes), lz4.frame.decompress(bytes).

## Behavior & Invariants

Validity checks never raise: empty or missing files are invalid. Zip/wheel: zipfile testzip must find no corrupt entry. Plain tar: opened in the mode matching the suffix (r: for .tar, r:gz for .tar.gz/.tgz, r:xz for .tar.xz/.txz, r:bz2 for .tar.bz2 variants) with no bad member and readable members. Single-file .br/.zst/.lz4/.lzma: full decompression must succeed. Compound .tar.br/.tar.lz4/.tar.lzma: decompress fully in memory, then tarfile over those bytes (BytesIO, mode r:) must expose members. .tar.zst validates the same in-memory way, with no side effects on disk. Unknown suffixes are invalid.

Metadata cleaning: clean_text drops lines beginning with PREFIX, preserves one trailing newline when the original text ended with one, and returns the cleaned text plus the removed lines. clean_file reads UTF-8 with errors="ignore", returns silently on read failure, rewrites only when something was removed, and extends the accumulator.

Zip rewrite: write a fresh zip to a NamedTemporaryFile, copying every entry; entries whose basename is in TARGET_FILES are decoded as UTF-8 (errors="ignore"), cleaned, and re-encoded (any decode/clean failure leaves the data untouched); the temp file then replaces the original via shutil.move with temp cleanup in a finally block.

Tar rewrite: extract with filter="data" into a TemporaryDirectory, clean every file whose basename equals a TARGET_FILES name found recursively, repack the whole tree as a gzip tar (empty arcname root; a plain .tar input therefore becomes gzip-compressed), and replace the original.

Dispatch: invalid archives print "{path} is not valid archive"; .whl prints "processing ... {path}" and takes the zip path; .tar.gz/.tgz/.tar take the tar path.

Collection (recursive cwd walk with the shared helper): exact names in TARGET_FILES and names ending .metadata match case-sensitively; archive suffixes .zip/.whl/.tar.gz/.tgz/.tar match case-insensitively.

main: clean loose metadata files, dispatch archives; when the accumulator is non-empty, append each removed line plus a newline to LOG_FILE (a PermissionError is swallowed), print "--- Saved {n} lines to {LOG_FILE} ---", then "Removed Lines:" between dash rules listing every removed line; otherwise print "No matching lines were found or removed."

## Constraints

; from __future__ import annotations. Stdlib: fnmatch, io.BytesIO, lzma, os, pathlib, shutil, tempfile; zipfile and tarfile imported lazily. Third parties exactly brotlicffi, zstandard, lz4. Keep the decompress-then-validate design; bad archives must never raise out of is_valid_archive.

## Known Issues

Two fixes over the observed behavior: (1) the zstd tar validator must validate in memory like the brotli/lz4/lzma variants instead of extracting to a sibling directory derived by string replacement; (2) .zip files pass validation but dispatch silently ignored them — route .zip through the zip rewriting path alongside .whl.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
from io import BytesIO as io_BytesIO
from lzma import decompress as lzma_decompress
import os
from pathlib import Path
import shutil
import tempfile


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


def is_wheel_ok(path: Path) -> bool:
    import zipfile

    try:
        with zipfile.ZipFile(path, "r") as wheel:
            corrupt_file = wheel.testzip()
            return not corrupt_file
    except zipfile.BadZipFile:
        return False
    except FileNotFoundError:
        return False
    except Exception:
        return False


def is_valid_archive(path: str | Path) -> bool:
    path = Path(path)
    try:
        if not path.is_file():
            return False
        if not path.stat().st_size:
            return False
        lower = path.name.lower()
        if lower.endswith((".zip", ".whl")):
            return is_wheel_ok(path)
        if lower.endswith(".tar"):
            return _check_tar(path, mode="r:")
        if lower.endswith((".tar.gz", ".tgz")):
            return _check_tar(path, mode="r:gz")
        if lower.endswith((".tar.xz", ".txz")):
            return _check_tar(path, mode="r:xz")
        if lower.endswith((".tar.bz2", ".tbz2", ".tbz")):
            return _check_tar(path, mode="r:bz2")
        if lower.endswith(".tar.br"):
            return _check_tar_with_brotli(path)
        if lower.endswith(".tar.zst"):
            return _check_tar_with_zstd(path)
        if lower.endswith(".tar.lz4"):
            return _check_tar_with_lz4(path)
        if lower.endswith(".tar.lzma"):
            return _check_tar_with_lzma(path)
        if lower.endswith(".br"):
            return _check_brotli_file(path)
        if lower.endswith(".zst"):
            return _check_zstd_file(path)
        if lower.endswith(".lz4"):
            return _check_lz4_file(path)
        if lower.endswith(".lzma"):
            return _check_lzma_file(path)
        return False
    except Exception:
        return False


def _check_tar(path: str | Path, mode: str) -> bool:
    import tarfile

    path = Path(path)
    with tarfile.open(path, mode) as tf:
        bad = tf.badfile()
        if bad is not None:
            return False
        tf.getmembers()
        return True


def _check_brotli_file(path: str | Path) -> bool:

    from brotlicffi import decompress as brotli_decompress

    path = Path(path)
    try:
        data = Path(path).read_bytes()
        _ = brotli_decompress(data)
        return True
    except:
        return False


def _check_zstd_file(path: str | Path) -> bool:

    from zstandard import ZstdDecompressor as zstd_ZstdDecompressor

    path = Path(path)
    try:
        dctx = zstd_ZstdDecompressor()
        with open(path, "rb") as f:
            _ = dctx.decompress(f.read())
        return True
    except:
        return False


def _check_lz4_file(path: str | Path) -> bool:

    from lz4.frame import decompress as lz4_decompress

    path = Path(path)
    try:
        with open(path, "rb") as f:
            _ = lz4_decompress(f.read())
        return True
    except:
        return False


def _check_lzma_file(path: str | Path) -> bool:

    path = Path(path)
    try:
        with open(path, "rb") as f:
            _ = lzma_decompress(f.read())
        return True
    except:
        return False


def _check_tar_with_brotli(path: str | Path) -> bool:

    from brotlicffi import decompress as brotli_decompress

    path = Path(path)
    try:
        with open(path, "rb") as f:
            raw = brotli_decompress(f.read())
        return _check_tar_bytes(raw)
    except:
        return False


def _check_tar_with_zstd(path: str | Path) -> bool:
    import tarfile

    path = Path(path).resolve()
    xpath = path.with_name(path.name.replace(".tar.zst", ""))
    try:
        with tarfile.open(path, "r:zst") as f:
            f.extractall(path=xpath, filter="data")
        return True
    except:
        return False


def _check_tar_with_lz4(path: str | Path) -> bool:

    from lz4.frame import decompress as lz4_decompress

    path = Path(path)
    try:
        with open(path, "rb") as f:
            raw = lz4_decompress(f.read())
        return _check_tar_bytes(raw)
    except:
        return False


def _check_tar_with_lzma(path: str | Path) -> bool:

    path = Path(path)
    try:
        with open(path, "rb") as f:
            raw = lzma_decompress(f.read())
        return _check_tar_bytes(raw)
    except:
        return False


def _check_tar_bytes(raw: bytes) -> bool:

    import tarfile

    try:
        with tarfile.open(fileobj=io_BytesIO(raw), mode="r:") as tf:
            tf.getmembers()
        return True
    except:
        return False


TARGET_FILES = {"METADATA", "PKGINFO", "PKG-INFO"}
PREFIX = "Requires-Dist:"
LOG_FILE = Path("/sdcard/reqz.txt")
removed_lines_accumulator = []


def clean_text(text: str) -> tuple[str, list[str]]:
    lines = text.splitlines()
    cleaned = []
    removed = []
    for line in lines:
        if line.startswith(PREFIX):
            removed.append(line)
        else:
            cleaned.append(line)
    final_text = "\n".join(cleaned)
    if text.endswith("\n"):
        final_text += "\n"
    return (final_text, removed)


def clean_file(path: Path) -> None:
    try:
        original = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return
    cleaned, removed = clean_text(original)
    if removed:
        removed_lines_accumulator.extend(removed)
        path.write_text(cleaned, encoding="utf-8")


def process_zip(path: Path) -> None:
    import zipfile

    with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp_file:
        tmp_path = Path(tmp_file.name)
    try:
        with zipfile.ZipFile(path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                base = Path(item.filename).name
                if base in TARGET_FILES:
                    try:
                        text = data.decode("utf-8", errors="ignore")
                        cleaned, removed = clean_text(text)
                        if removed:
                            removed_lines_accumulator.extend(removed)
                        data = cleaned.encode("utf-8")
                    except Exception:
                        pass
                zout.writestr(item, data)
        shutil.move(str(tmp_path), str(path))
    finally:
        tmp_path.unlink(missing_ok=True)


def process_tar(path: Path) -> None:
    import tarfile

    with tempfile.TemporaryDirectory() as tmp_dir:
        temp_dir = Path(tmp_dir)
        tmp_tar = temp_dir / "temp.tar.gz"
        with tarfile.open(path, "r:*") as tar:
            tar.extractall(temp_dir, filter="data")
        for target_file in TARGET_FILES:
            for path in rglob(temp_dir, target_file):
                if path.is_file():
                    clean_file(path)
        with tarfile.open(tmp_tar, "w:gz") as tar:
            tar.add(temp_dir, arcname="")
        shutil.move(str(tmp_tar), str(path))


def dispatch_archive(path: Path) -> None:
    if not is_valid_archive(str(path)):
        print(f"{path} is not valid archive")
        return
    path_str = str(path).lower()
    if path_str.endswith(".whl"):
        print(f"processing ... {path}")
        process_zip(path)
    elif path_str.endswith((".tar.gz", ".tgz", ".tar")):
        process_tar(path)


def find_files_to_process() -> list[Path]:
    files_to_process = []
    current_dir = Path.cwd()
    for path in rglob(current_dir, "*"):
        if not path.is_file():
            continue
        file_name = path.name
        file_name_lower = file_name.lower()
        if (
            file_name in TARGET_FILES
            or file_name.endswith(".metadata")
            or file_name_lower.endswith((".zip", ".whl", ".tar.gz", ".tgz", ".tar"))
        ):
            files_to_process.append(path)
    return files_to_process


def main() -> None:
    files_to_process = find_files_to_process()
    for path in files_to_process:
        file_name = path.name
        file_name_lower = file_name.lower()
        if file_name in TARGET_FILES or file_name.endswith(".metadata"):
            clean_file(path)
        elif file_name_lower.endswith((".zip", ".whl", ".tar.gz", ".tgz", ".tar")):
            dispatch_archive(path)
    if removed_lines_accumulator:
        try:
            with LOG_FILE.open("a", encoding="utf-8") as f:
                f.writelines(line + "\n" for line in removed_lines_accumulator)
            print(f"--- Saved {len(removed_lines_accumulator)} lines to {LOG_FILE} ---")
        except PermissionError:
            pass
        print("\nRemoved Lines:")
        print("-" * 40)
        for line in removed_lines_accumulator:
            print(line)
        print("-" * 40)
    else:
        print("No matching lines were found or removed.")


if __name__ == "__main__":
    raise SystemExit(main())
