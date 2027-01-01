#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement subdir.py, a CLI tool that moves each file in the current directory into a per-file folder named from the file's stem prefix and extracts archives in place (tar variants, zip, wheel), deleting the archive on success.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`; stdlib pathlib, shutil; tarfile/zipfile imported locally; third-party py7zr is required (imported locally, its Bad7zFile is caught in error handling).

Functions:
- `safe_mkdir(base: Path) -> Path` — create base if absent; otherwise create and return base_1, base_2, ... (name underscore counter suffix) until an unused name is found.
- `unzip_file(archive: Path, target_dir: Path) -> bool` — dispatch on the lowercased file name: .tar.gz/.tgz via tarfile mode r:gz with extraction filter "data"; .tar.bz2/.tbz2 via r:bz2; .tar.xz/.txz via r:xz; bare .tar via r:; .whl suffix or .zip via zipfile extractall. Return True when extraction was performed; return False on tarfile.TarError, zipfile.BadZipFile, py7zr Bad7zFile, OSError, EOFError, or FileNotFoundError; also False for unrecognized formats (no exception).
- `main() -> None` — for each file (skip directories) directly in cwd: derive the base folder name from the stem up to the first underscore (or the first 8 characters when there is none), after stripping dots, hyphens, and underscores from that prefix; safe_mkdir it; move the file inside; unzip into that folder; on success unlink the archive and print `[OK] Unzipped and removed: <original name>`, otherwise print `[SKIP] Not a zip or unzip failed: <original name>` (the file stays inside the new folder).

## Behavior
Entry: under main guard `raise SystemExit(main())`.
"""

from __future__ import annotations
from pathlib import Path
import shutil


def safe_mkdir(base: Path) -> Path:
    if not base.exists():
        base.mkdir()
        return base
    i = 1
    while True:
        candidate = base.with_name(f"{base.name}_{i}")
        if not candidate.exists():
            candidate.mkdir()
            return candidate
        i += 1


def unzip_file(archive: Path, target_dir: Path) -> bool:
    import tarfile
    import zipfile
    import py7zr

    archive_lower = archive.name.lower()
    try:
        if archive_lower.endswith((".tar.gz", ".tgz")):
            with tarfile.open(archive, "r:gz") as tar:
                tar.extractall(target_dir, filter="data")
            return True
        if archive_lower.endswith((".tar.bz2", ".tbz2")):
            with tarfile.open(archive, "r:bz2") as tar:
                tar.extractall(target_dir)
            return True
        if archive_lower.endswith((".tar.xz", ".txz")):
            with tarfile.open(archive, "r:xz") as tar:
                tar.extractall(target_dir)
            return True
        if archive_lower.endswith(".tar"):
            with tarfile.open(archive, "r:") as tar:
                tar.extractall(target_dir)
            return True
        if archive.suffix == ".whl" or archive_lower.endswith(".zip"):
            with zipfile.ZipFile(archive, "r") as zip_ref:
                zip_ref.extractall(target_dir)
            return True
    except (tarfile.TarError, zipfile.BadZipFile, py7zr.exceptions.Bad7zFile, OSError, EOFError, FileNotFoundError):
        return False


def main() -> None:
    cwd = Path.cwd()
    for item in cwd.iterdir():
        if not item.is_file():
            continue
        if "_" in item.stem:
            indx = item.stem.index("_")
        else:
            indx = 8
        base_dir = cwd / item.stem[:indx].replace(".", "").replace("-", "").replace("_", "")
        target_dir = safe_mkdir(base_dir)
        moved_file = target_dir / item.name
        shutil.move(str(item), moved_file)
        ok = unzip_file(moved_file, target_dir)
        if ok:
            moved_file.unlink()
            print(f"[OK] Unzipped and removed: {item.name}")
        else:
            print(f"[SKIP] Not a zip or unzip failed: {item.name}")


if __name__ == "__main__":
    raise SystemExit(main())
