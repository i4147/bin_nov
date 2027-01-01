#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement egg2whl.py, a Termux CLI tool that converts an extracted Python egg directory into a wheel using setuptools.

## Goal
Given a path to an extracted egg root (containing EGG-INFO and optionally setupmeta), the tool assembles a minimal setup.py in a temporary directory, copies the egg metadata into a standard {egg-name}.egg-info layout, runs the interpreter's setup.py bdist_wheel, and reports the produced wheel path. Usage: python egg2whl.py <egg_directory>. Exit 0 with a success line, exit 1 with a failure line, exit 1 with "Usage: python convert_egg.py <egg_directory>" when the argument count is not exactly one.

## Interface
- parse_pkg_info(egg_info_dir): reads PKG-INFO inside the given directory (utf-8, errors ignored) and returns a dict mapping each "Key: value" header to stripped strings; missing file yields an empty dict.
- create_setup_py(egg_root: Path, temp_dir: Path): builds the setup.py text in temp_dir from EGG-INFO metadata and returns (name, version). Name defaults to "unknown", version to "0.0.0" when absent. The generated file imports setup and find_packages from setuptools and calls setup with name, version, packages=find_packages(), package_data empty dict, include_package_data True, zip_safe False; if EGG-INFO/entry_points.txt exists its raw text is embedded as an entry_points dict entry.
- convert_egg_to_wheel(egg_root_path: str) -> str | None.

## Behavior and Invariants
convert_egg_to_wheel raises FileNotFoundError ("Egg directory not found: {path}") if the path does not exist. Otherwise, inside a temporary directory: copytree EGG-INFO to {egg_root.name}.egg-info and copytree the egg's setupmeta folder into the temp dir. Run [sys.executable, "setup.py", "bdist_wheel", "--dist-dir", {temp}/dist] with cwd the temp dir, capturing output. Nonzero return code prints "Build errors:" plus stderr and returns None. If the dist dir contains any .whl file, print "Wheel created: {path}" and return its path as a string; otherwise return None. CLI prints a check-marked success line with the wheel path, or a cross-marked failure line plus exit 1.

## Constraints
; from __future__ import annotations. Stdlib: pathlib, shutil, subprocess, tempfile, sys. sys must be imported at module top level (the original imported it only inside the main guard, breaking convert_egg_to_wheel when called as a library - fix by importing it unconditionally).

## Known Issues
The original had an unused bare expression referencing the egg's setupmeta path inside create_setup_py (dead code, omit it) and relied on setupmeta existing (copytree raises if absent); keep the copy semantics but sys import must be top-level as noted.
"""

from __future__ import annotations
from pathlib import Path
import shutil
import subprocess
import tempfile


def parse_pkg_info(egg_info_dir):
    pkg_info_path = egg_info_dir / "PKG-INFO"
    metadata = {}
    if pkg_info_path.exists():
        with Path(pkg_info_path).open(encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if ":" in line:
                    key, value = line.split(":", 1)
                    metadata[key.strip()] = value.strip()
    return metadata


def create_setup_py(egg_root: Path, temp_dir: Path):
    egg_info_dir = egg_root / "EGG-INFO"
    egg_root / "setupmeta"
    metadata = parse_pkg_info(egg_info_dir)
    setup_py_content = """from setuptools import setup, find_packages
setup(
    name="{name}",
    version="{version}",
    packages=find_packages(),
    package_data={{}},
    include_package_data=True,
    zip_safe=False,
"""
    entry_points_path = egg_info_dir / "entry_points.txt"
    entry_points = ""
    if entry_points_path.exists():
        entry_points = Path(entry_points_path).read_text(encoding="utf-8")
        setup_py_content += f"    entry_points={{\n{entry_points}}},\n"
    setup_py_content += ")"
    name = metadata.get("Name", "unknown")
    version = metadata.get("Version", "0.0.0")
    setup_py_content = setup_py_content.format(name=name, version=version)
    setup_py_path = temp_dir / "setup.py"
    Path(setup_py_path).write_text(setup_py_content, encoding="utf-8")
    return name, version


def convert_egg_to_wheel(egg_root_path: str) -> str | None:
    egg_root = Path(egg_root_path)
    if not egg_root.exists():
        msg = f"Egg directory not found: {egg_root}"
        raise FileNotFoundError(msg)
    with tempfile.TemporaryDirectory() as temp_dir:
        temp_path = Path(temp_dir)
        standard_egg_info = temp_path / f"{egg_root.name}.egg-info"
        shutil.copytree(egg_root / "EGG-INFO", standard_egg_info)
        setupmeta_src = temp_path / "setupmeta"
        shutil.copytree(egg_root / "setupmeta", setupmeta_src)
        _name, _version = create_setup_py(egg_root, temp_path)
        cmd = [sys.executable, "setup.py", "bdist_wheel", "--dist-dir", str(temp_path / "dist")]
        result = subprocess.run(cmd, cwd=temp_path, capture_output=True, text=True)
        if result.returncode != 0:
            print("Build errors:", result.stderr)
            return None
        wheel_files = list((temp_path / "dist").glob("*.whl"))
        if wheel_files:
            wheel_path = wheel_files[0]
            print(f"Wheel created: {wheel_path}")
            return str(wheel_path)
    return None


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 2:
        print("Usage: python convert_egg.py <egg_directory>")
        sys.exit(1)
    egg_dir = sys.argv[1]
    wheel_path = convert_egg_to_wheel(egg_dir)
    if wheel_path:
        print(f"✓ Successfully converted to wheel: {wheel_path}")
    else:
        print("✗ Conversion failed")
        sys.exit(1)
