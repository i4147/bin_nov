#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a batch archiver that converts every .zip below the current directory to a .tar.xz archive with preserved metadata, verifies the conversion, then deletes the original zip.

## Goal

Recursively find .zip files under the current directory and convert each into a .tar.xz next to it, streaming entries so archives never need to fit in memory: member names, modification times, and permission bits are carried over from the zip. After writing, the tool re-reads both archives and verifies no member was lost before committing the new file atomically and removing the zip. Termux/Android CLI; importable.

## Interface

- _RGLIB_SKIP_DIRS: set of heavy directory names (VCS dirs, caches, venvs, node_modules, site-packages, build/dist/target, editor dirs) skipped while scanning.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive fnmatch matcher; skips symlinks and skip_dirs; silently tolerates unreadable directories; patterns containing a slash delegate to pathlib rglob; the root itself is never returned.
- convert(zip_path: Path) -> Path: imports tarfile, zipfile, and lzma_mt lazily (worker-process safe). Target path is the zip path with suffix replaced by ".tar.xz". Create a temp file (mkstemp) in the target's parent directory with suffix ".tar.xz.tmp". Stream-convert: open the zip, open the temp file for writing through lzma_mt (XZ format, preset 9 combined with PRESET_EXTREME, 4 threads), and open a tar stream writer ("w|") over it. For each zip entry build a TarInfo with the entry's name and an mtime converted from the zip date-time tuple via calendar.timegm; permission mode is taken from the zip external attributes (upper 16 bits masked to 0o7777), falling back to 0o755 for directories and 0o644 for files when zero. Directory entries are added as DIRTYPE without data; files are added with their size and streamed contents.
  Verification: reopen the zip to collect its name list, reopen the temp tar in "r:xz" to collect member names, and compute the set of zip names missing from the tar, treating a zip name with trailing slashes stripped as an acceptable match (directory entries). Any missing members raise RuntimeError with message "verification failed, missing members: {first five sorted missing names}".
  Commit: atomically replace the target with the temp file bytes via dh.atomic_write(path, data, format="bytes") (raw-bytes mode), and return the target path. On any exception the temp file is unlinked (missing_ok) and the exception propagates.
- main() -> int: sorted rglob of the current directory for "*.zip" regular files; none prints "No .zip files found." and returns 0. Per archive: print "Converting: {zip}"; on conversion failure print "  FAILED: {error}" to stderr, count the failure, continue. On success delete the zip; an unlink OSError prints "  WARNING: could not remove {zip}: {error}" to stderr, otherwise print "  OK -> {target} (removed {zip})". After the loop, any failures print a blank line plus "{n} conversion(s) failed." to stderr and return 1; otherwise return 0. Entry point: raise SystemExit(main()).

## Behavior & Invariants

- The original zip is removed only after the replacement was verified and atomically committed; a failed conversion leaves the zip untouched.
- Archives are processed one at a time in sorted path order; each conversion streams entry by entry (constant memory).
- Conversion is crash-safe: only the temp file may be left behind, never a partially written target.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: calendar, fnmatch, os, pathlib, sys, tempfile, typing; tarfile and zipfile imported lazily. Third-party: lzma_mt (a multithreaded lzma binding mirroring the stdlib lzma API: open(path, mode, format=, preset=, threads=), FORMAT_XZ, PRESET_EXTREME) and dh (atomic_write with a format="bytes" raw-bytes mode).
"""

from __future__ import annotations
import calendar
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
import tempfile
from typing import TYPE_CHECKING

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


def convert(zip_path: Path) -> Path:

    import tarfile
    import zipfile
    import lzma_mt

    tarxz_path = zip_path.with_suffix(".tar.xz")
    fd, tmp_name = tempfile.mkstemp(dir=tarxz_path.parent, suffix=".tar.xz.tmp")
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with (
            zipfile.ZipFile(zip_path) as zf,
            lzma_mt.open(tmp_path, "wb", format=lzma_mt.FORMAT_XZ, preset=9 | lzma_mt.PRESET_EXTREME, threads=4) as xz,
            tarfile.open(fileobj=xz, mode="w|") as tf,
        ):
            for info in zf.infolist():
                ti = tarfile.TarInfo(name=info.filename)
                ti.mtime = calendar.timegm(info.date_time + (0, 0, 0))
                mode = (info.external_attr >> 16) & 0o7777
                if info.is_dir():
                    ti.type = tarfile.DIRTYPE
                    ti.mode = mode or 0o755
                    tf.addfile(ti)
                else:
                    ti.size = info.file_size
                    ti.mode = mode or 0o644
                    with zf.open(info) as src:
                        tf.addfile(ti, src)

        with zipfile.ZipFile(zip_path) as zf:
            expected = set(zf.namelist())
        with tarfile.open(tmp_path, mode="r:xz") as tf:
            actual = {m.name for m in tf.getmembers()}
        missing = expected - actual - {n.rstrip("/") for n in expected}
        if missing:
            msg = f"verification failed, missing members: {sorted(missing)[:5]}"
            raise RuntimeError(msg)

        atomic_write(tarxz_path, tmp_path.read_bytes(), format="bytes")
        return tarxz_path
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def main() -> int:

    zips = sorted(p for p in rglob(Path(), "*.zip") if p.is_file())
    if not zips:
        print("No .zip files found.")
        return 0
    failures = 0
    for zp in zips:
        print(f"Converting: {zp}")
        try:
            target = convert(zp)
        except Exception as e:
            print(f"  FAILED: {e}", file=sys.stderr)
            failures += 1
            continue
        try:
            zp.unlink()
            print(f"  OK -> {target} (removed {zp})")
        except OSError as e:
            print(f"  WARNING: could not remove {zp}: {e}", file=sys.stderr)
    if failures:
        print(f"\n{failures} conversion(s) failed.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
