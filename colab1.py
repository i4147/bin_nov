#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Google Colab export script: mount Drive, then copy or zip every top-level entry of the Colab site-packages directory into a Drive folder for backup.

## Interface
- rglob(root, pattern="*", skip_dirs=None): standard scandir recursive matcher (fnmatchcase patterns, never follows symlinks, skips _RGLIB_SKIP_DIRS, ignores unreadable dirs).
- excluded(name: str) -> bool: True when name starts with any of EXCLUDE_PREFIXES = ("setuptools", "pip").
- Module state executed at import (no main guard): drive.mount("/content/drive") from google.colab; site_pkgs = first entry of site.getsitepackages() as a Path; out_dir = Path("/content/drive/MyDrive/wheels") created with parents=True, exist_ok=True; counters copied_files and zipped_dirs initialized to zero.

## Behavior & Invariants
Iterate site_pkgs.iterdir() in directory order, skipping excluded names. Top-level files are copied with shutil.copy2 to out_dir/name and counted. Top-level directories are zipped to out_dir/<name>.zip using zipfile.ZIP_DEFLATED, containing every rglob(entry, "*") path that is a file with a suffix other than .pyc, archived with arcnames relative to site_pkgs, and counted. Final prints: "Export completed successfully.", the site-packages source path, the output directory, "Top-level files copied : N", "Top-level dirs zipped  : N", and a final exclusion note line.

## Known Issues
The final print claims the excluded packages are torch and tensorflow, but the actual exclusion rule is the setuptools/pip prefix list; keep the prefix-list rule as the real behavior and treat the print as informational text only.

## Constraints
; from __future__ import annotations; stdlib fnmatch/os/pathlib/shutil/site/zipfile; third-party google.colab.drive (requires a Colab runtime with Drive available).
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
import site
import zipfile

from google.colab import drive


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


drive.mount("/content/drive")
site_pkgs = Path(site.getsitepackages()[0])
out_dir = Path("/content/drive/MyDrive/wheels")
out_dir.mkdir(parents=True, exist_ok=True)
EXCLUDE_PREFIXES = "setuptools", "pip"


def excluded(name: str) -> bool:
    return name.startswith(EXCLUDE_PREFIXES)


copied_files = 0
zipped_dirs = 0
for entry in site_pkgs.iterdir():
    name = entry.name
    if excluded(name):
        continue
    if entry.is_file():
        shutil.copy2(entry, out_dir / name)
        copied_files += 1
    elif entry.is_dir():
        zip_path = out_dir / f"{name}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in rglob(entry, "*"):
                if path.is_file() and path.suffix != ".pyc":
                    zf.write(path, path.relative_to(site_pkgs))
        zipped_dirs += 1
print("Export completed successfully.")
print(f"Site-packages source : {site_pkgs}")
print(f"Output directory     : {out_dir}")
print(f"Top-level files copied : {copied_files}")
print(f"Top-level dirs zipped  : {zipped_dirs}")
print("Excluded packages     : torch, tensorflow")
