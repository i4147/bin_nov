#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a cargo-to-wheel packager that compiles a Rust cdylib, derives the platform wheel tag, and assembles a wheel with dist-info metadata and RECORD hashes.

## Goal
Run from a Rust crate root with a working cargo toolchain: run cargo build --release, locate the built shared library, compute a cp3XX wheel tag (free-threaded aware, normalized for 32-bit ARM), and pack the .so plus a generated .dist-info (WHEEL, METADATA, RECORD) into target/wheels/{name}-{version}-{py}-{abi}-{plat}.whl.

## Interface
- get_cargo_metadata() -> (name, version): parse Cargo.toml with tomllib; the package name has dashes replaced by underscores; a missing name prints "[-] Error: Could not parse package name from Cargo.toml" to stderr and sys.exit(1); the version defaults to "0.1.0".
- get_wheel_tags() -> (py_tag, abi_tag, platform): py_tag is cp{major}{minor} plus "t" when sysconfig reports Py_GIL_DISABLED == 1; abi_tag equals py_tag; the platform comes from sysconfig.get_platform with hyphens and dots replaced by underscores, and on Linux with armv7l or armv8l it normalizes to linux_armv7l.
- build_cargo() -> None: print "[+] Compiling Rust crate via Cargo..." then run cargo build --release; a failure prints "[-] Cargo compilation failed." to stderr and sys.exit(1) (see Known Issues).
- create_wheel() -> None: the shared library is sought at target/release/lib{name}.so, then target/release/{name}.so; when neither exists print "[-] Shared library not found at: {path}. Ensure crate-type is ['cdylib']" to stderr and exit 1. The archived name is {pkg}.{py_tag}-{plat_tag}.so. The scratch directory target/wheel_scratch is removed if present and recreated; the dist-info directory {pkg}-{version}.dist-info receives WHEEL (Wheel-Version: 1.0, Generator: custom_cargo_wrapper (1.0.0), Root-Is-Purelib: false, Tag: {py}-{abi}-{plat}), METADATA (Metadata-Version: 2.1, Name: with dashes, Version, Summary: Manually compiled rust extension module.), and RECORD listing the .so, WHEEL, and METADATA as "path,sha256={url-safe base64 of the SHA-256 without padding},{size}" plus the final "{dist-info}/RECORD,," line, all written via dh.atomic_write with a trailing newline. The output target/wheels/{stem}.whl is written with ZIP_DEFLATED; .so entries get external_attr mode 0o755, everything else 0o644. Prints "[+] Packing files into wheel archive: {path}" and "[+] Wheel successfully generated!".

## CLI contract
No arguments; the main guard runs build_cargo() then create_wheel().

## Known Issues
build_cargo uses subprocess.run(check=True), so a failed build raises CalledProcessError before the friendly "[-] Cargo compilation failed." message can print. Fixed behavior: run with check=False (or catch the exception), print the message to stderr, and exit 1 cleanly.

## Constraints
; from __future__ import annotations. Stdlib: base64, hashlib, os, pathlib, shutil, subprocess, sys, sysconfig, tomllib, zipfile (imported inside create_wheel). Third-party: dh (atomic_write(path, text)).
"""

from __future__ import annotations
import base64
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
import tomllib

from dh import atomic_write


def get_cargo_metadata() -> tuple[str, str]:

    with open("Cargo.toml", "rb") as f:
        cargo_data = tomllib.load(f)
    package = cargo_data.get("package", {})
    name = package.get("name", "").replace("-", "_")
    version = package.get("version", "0.1.0")
    if not name:
        print("[-] Error: Could not parse package name from Cargo.toml", file=sys.stderr)
        sys.exit(1)
    return name, version


def get_wheel_tags() -> tuple[str, str, str]:

    py_version = f"{sys.version_info.major}{sys.version_info.minor}"
    is_freethreaded = sysconfig.get_config_var("Py_GIL_DISABLED") == 1
    py_tag = f"cp{py_version}{'t' if is_freethreaded else ''}"
    abi_tag = py_tag
    platform = sysconfig.get_platform().replace("-", "_").replace(".", "_")
    if "linux" in platform and ("armv8l" in platform or "armv7l" in platform):
        platform = "linux_armv7l"
    return py_tag, abi_tag, platform


def build_cargo() -> None:

    print("[+] Compiling Rust crate via Cargo...")
    result = subprocess.run(["cargo", "build", "--release"], check=True)
    if result.returncode != 0:
        print("[-] Cargo compilation failed.", file=sys.stderr)
        sys.exit(1)


def create_wheel() -> None:

    import zipfile

    pkg_name, version = get_cargo_metadata()
    py_tag, abi_tag, plat_tag = get_wheel_tags()
    wheel_stem = f"{pkg_name}-{version}-{py_tag}-{abi_tag}-{plat_tag}"
    dist_info_dir = f"{pkg_name}-{version}.dist-info"
    so_source = Path("target") / "release" / f"lib{pkg_name}.so"
    if not so_source.exists():
        so_source = Path("target") / "release" / f"{pkg_name}.so"
    if not so_source.exists():
        print(f"[-] Shared library not found at: {so_source}. Ensure crate-type is ['cdylib'].", file=sys.stderr)
        sys.exit(1)
    so_target_name = f"{pkg_name}.{py_tag}-{plat_tag}.so"
    build_dir = Path("target") / "wheel_scratch"
    if build_dir.exists():
        shutil.rmtree(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(so_source, build_dir / so_target_name)
    dist_info_path = build_dir / dist_info_dir
    dist_info_path.mkdir(exist_ok=True)
    wheel_metadata = (
        f"Wheel-Version: 1.0\n"
        f"Generator: custom_cargo_wrapper (1.0.0)\n"
        f"Root-Is-Purelib: false\n"
        f"Tag: {py_tag}-{abi_tag}-{plat_tag}\n"
    )
    atomic_write((dist_info_path / "WHEEL"), wheel_metadata)
    metadata_content = (
        f"Metadata-Version: 2.1\n"
        f"Name: {pkg_name.replace('_', '-')}\n"
        f"Version: {version}\n"
        f"Summary: Manually compiled rust extension module.\n"
    )
    atomic_write((dist_info_path / "METADATA"), metadata_content)
    record_entries = []

    def add_to_record(file_path: Path) -> None:

        rel_path = file_path.relative_to(build_dir)
        content = file_path.read_bytes()
        digest = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).decode("utf-8").rstrip("=")
        record_entries.append(f"{rel_path},sha256={digest},{len(content)}")

    add_to_record(build_dir / so_target_name)
    add_to_record(dist_info_path / "WHEEL")
    add_to_record(dist_info_path / "METADATA")
    record_entries.append(f"{dist_info_dir}/RECORD,,")
    atomic_write((dist_info_path / "RECORD"), "\n".join(record_entries) + "\n")
    dist_out = Path("target") / "wheels"
    dist_out.mkdir(exist_ok=True)
    wheel_file_path = dist_out / f"{wheel_stem}.whl"
    print(f"[+] Packing files into wheel archive: {wheel_file_path}")
    with zipfile.ZipFile(wheel_file_path, "w", compression=zipfile.ZIP_DEFLATED) as zipf:
        for root, _, files in os.walk(build_dir):
            for file in files:
                full_path = Path(root) / file
                archive_name = full_path.relative_to(build_dir)
                zinfo = zipfile.ZipInfo(str(archive_name))
                if full_path.suffix == ".so":
                    zinfo.external_attr = 0o755 << 16
                else:
                    zinfo.external_attr = 0o644 << 16
                zipf.writestr(zinfo, full_path.read_bytes())
    print(f"[+] Wheel successfully generated!")


if __name__ == "__main__":
    build_cargo()
    create_wheel()
