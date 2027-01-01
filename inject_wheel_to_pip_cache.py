#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement inject_wheel_to_pip_cache.py, a CLI tool that copies a wheel into pip's cache directory in the hashed-layout location pip expects, alongside a JSON metadata sidecar.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`; stdlib email (policy, parser.Parser), hashlib, json, pathlib, shutil, subprocess; zipfile and sys may be imported locally.

Functions:
- `extract_wheel_metadata(wheel_path: Path) -> dict` — open the wheel as a zip, find the first name ending .dist-info/METADATA (raise ValueError `No METADATA found in wheel <path>` when absent), parse it with email Parser using compat32 policy. Return a dict with fixed keys: url as file:// plus absolute path, filename, size from stat, sha224 hex digest of the wheel bytes, origin "manual_cache"; plus, for each of the metadata fields Name, Version, Summary, Home-page, Author, License, Requires-Python, Requires-Dist present with a truthy value, add key = field lowercased with hyphens replaced by underscores (e.g. requires_dist).
- `add_wheel_to_pip_cache(wheel_path: Path) -> None` — get the cache root via `pip cache dir`; compute sha224 of the wheel bytes; create <cache>/wheels/<h[:2]>/<h[2:4]>/<h>/ with parents; copy2 the wheel there under its own name; write the metadata dict as <wheel name>.json with indent 2; print `Wheel cached at: <path>` and `Metadata cached at: <path>`.

## Behavior
CLI (main guard): import sys locally; require exactly one argument, else print `Usage: python add_wheel_to_cache.py <path/to/wheel.whl>` and exit 1; verify the path exists, else print `Error: Wheel file <path> does not exist` and exit 1; then add_wheel_to_pip_cache. Requires pip on PATH.
"""

from __future__ import annotations
from email import policy
from email.parser import Parser
import hashlib
import json
from pathlib import Path
import shutil
import subprocess


def extract_wheel_metadata(wheel_path: Path) -> dict:
    import zipfile

    with zipfile.ZipFile(wheel_path, "r") as wheel_zip:
        metadata_files = [f for f in wheel_zip.namelist() if f.endswith(".dist-info/METADATA")]
        if not metadata_files:
            raise ValueError(f"No METADATA found in wheel {wheel_path}")
        metadata_content = wheel_zip.read(metadata_files[0]).decode("utf-8")
        metadata = Parser(policy=policy.compat32).parsestr(metadata_content)
    wheel_metadata = {
        "url": f"file://{wheel_path.absolute()}",
        "filename": wheel_path.name,
        "size": wheel_path.stat().st_size,
        "sha224": hashlib.sha224(wheel_path.read_bytes()).hexdigest(),
        "origin": "manual_cache",
    }
    metadata_fields = [
        "Name",
        "Version",
        "Summary",
        "Home-page",
        "Author",
        "License",
        "Requires-Python",
        "Requires-Dist",
    ]
    for field in metadata_fields:
        value = metadata.get(field)
        if value:
            wheel_metadata[field.lower().replace("-", "_")] = value
    return wheel_metadata


def add_wheel_to_pip_cache(wheel_path: Path):
    cache_dir = subprocess.check_output(["pip", "cache", "dir"]).decode().strip()
    wheels_cache = Path(cache_dir) / "wheels"
    wheel_data = wheel_path.read_bytes()
    hash1 = hashlib.sha224(wheel_data).hexdigest()
    target_dir = wheels_cache / hash1[:2] / hash1[2:4] / hash1
    target_dir.mkdir(parents=True, exist_ok=True)
    target_file = target_dir / wheel_path.name
    shutil.copy2(wheel_path, target_file)
    metadata = extract_wheel_metadata(wheel_path)
    metadata_file = target_dir / f"{wheel_path.name}.json"
    with open(metadata_file, "w") as f:
        json.dump(metadata, f, indent=2)
    print(f"Wheel cached at: {target_file}")
    print(f"Metadata cached at: {metadata_file}")


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 2:
        print("Usage: python add_wheel_to_cache.py <path/to/wheel.whl>")
        sys.exit(1)
    wheel_file = Path(sys.argv[1])
    if not wheel_file.exists():
        print(f"Error: Wheel file {wheel_file} does not exist")
        sys.exit(1)
    add_wheel_to_pip_cache(wheel_file)
