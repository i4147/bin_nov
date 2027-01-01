#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement folderize_wheels.py, a CLI tool that sorts .whl files in a directory into installed/ and not_installed/ subdirectories based on whether an equivalently named package is importable-installed in the current environment, regardless of version.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, docstring stating the installed/installed rule; stdlib pathlib/re/shutil/sys/typing. packaging.utils is optional: import canonicalize_name and parse_wheel_filename, and on ImportError set both to None and fall back to manual parsing.

Functions:
- `canon(name: str) -> str` — PEP 503 canonical form via canonicalize_name when available, else lowercase the name after collapsing runs of hyphen, underscore, and dot into single hyphens.
- `wheel_name(path: Path)` — return the canonical package name from a wheel filename: use parse_wheel_filename when available (falling through on any exception), otherwise split the stem on hyphens and require at least 5 parts (name-version-build-py-abi-plat shape), returning None when unparseable.
- `is_installed(name: str) -> bool` — importlib.metadata; any version counts, PackageNotFoundError means False. Import metadata locally.
- `main(directory: str = ".") -> None` — resolve the root, glob sorted *.whl directly in it. If none, print `No .whl files found.` and return. Create installed/ and not_installed/ with exist_ok. For each wheel: unparseable names print `[?] <file>: could not parse filename -> not_installed` and go to not_installed; installed print `[+] <file>: <name> is installed` to installed; else `[-] <file>: <name> is not installed` to not_installed; then shutil.move each wheel into the chosen directory keeping its filename.

## Behavior
Script entry: main guard calls main with the first CLI argument if given, else the default current directory.
"""

from __future__ import annotations
from pathlib import Path
import re
import shutil
import sys
from typing import TYPE_CHECKING, Any


try:
    from packaging.utils import canonicalize_name, parse_wheel_filename
except ImportError:  # packaging is optional, fall back to manual parsing
    canonicalize_name = parse_wheel_filename = None


def canon(name: str) -> str:
    """PEP 503 canonical form of a distribution name."""

    if canonicalize_name is not None:
        return canonicalize_name(name)
    return re.sub(r"[-_.]+", "-", name).lower()


def wheel_name(path: Path):
    """Return the canonical package name parsed from a wheel filename."""
    if parse_wheel_filename is not None:
        try:
            name, _version, _build, _tags = parse_wheel_filename(path.name)
            return canon(name)
        except Exception:
            pass

    # Fallback: <name>-<version>(-<build>)?-<py>-<abi>-<plat>.whl
    parts = path.stem.split("-")
    if len(parts) < 5:
        return None
    return canon(parts[0])


def is_installed(name: str) -> bool:

    from importlib import metadata

    try:
        metadata.version(name)  # any version counts
        return True
    except metadata.PackageNotFoundError:
        return False


def main(directory: str = ".") -> None:

    root = Path(directory).resolve()
    installed_dir = root / "installed"
    not_installed_dir = root / "not_installed"

    wheels = sorted(root.glob("*.whl"))
    if not wheels:
        print("No .whl files found.")
        return

    installed_dir.mkdir(exist_ok=True)
    not_installed_dir.mkdir(exist_ok=True)

    for whl in wheels:
        name = wheel_name(whl)

        if name is None:
            print(f"[?] {whl.name}: could not parse filename -> not_installed")
            dest = not_installed_dir
        elif is_installed(name):
            print(f"[+] {whl.name}: {name} is installed")
            dest = installed_dir
        else:
            print(f"[-] {whl.name}: {name} is not installed")
            dest = not_installed_dir

        shutil.move(str(whl), str(dest / whl.name))


if __name__ == "__main__":
    main(*sys.argv[1:])
