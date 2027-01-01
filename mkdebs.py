#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a tool that repackages installed Termux packages into .deb archives by copying their files, generating a DEBIAN control file, and assembling the ar members with unix_ar.

## Goal
For each package named on the command line (default: python, mc, python2), build ~/debs/{pkg}.deb from the installed file list and package metadata, working in a scratch directory that is removed afterwards. Failures are reported per package without aborting the run.

## Interface
Import-time side effects: BASE_DIR = Path.home() / "debs" created (parents allowed) and apt_pkg.init_system() called.
Functions:
- get_installed_packages() -> list[str]
- get_package_files(pkg_name: str) -> list[str]
- get_package_metadata(pkg_name: str) -> dict[str, str]
- create_control_file(path: Path, meta: dict[str, str]) -> None
- copy_pkg_files(files: list[str], dest: Path) -> None
- build_tar_xz(source_dir: Path, output_path: Path) -> None
- build_deb(pkg_dir: Path, output_deb: Path) -> None
- process_pkg(pkg_name: str) -> str | None
- main() -> None

## Behavior & Invariants
- get_installed_packages: apt.Cache; the names of packages with is_installed.
- get_package_files: read {pkg}.list from /data/data/com.termux/files/usr/var/lib/dpkg/info; return only the lines whose paths currently exist; any failure gives [].
- get_package_metadata: an unknown package raises ValueError. Version comes from the installed version when installed, else the candidate version; architecture defaults to "all". Description and maintainer fall back through the apt package object, then its candidate, then parsing the dpkg status file at /data/data/com.termux/files/usr/var/lib/dpkg/status (find the "Package: {name}" section; Description takes the field line plus following indented continuation lines joined with single spaces; Maintainer takes the field value); final fallbacks are "No description available" and "Unknown Maintainer"; newlines are stripped from the description. Returns the keys Package, Version, Architecture, Maintainer, Description.
- create_control_file writes a control file containing exactly those five "Key: value" lines.
- copy_pkg_files: skip non-regular files; destination path is dest plus the absolute path stripped of its leading slash, creating parent directories; copy2 then chmod to the source mode; on PermissionError, OSError or shutil.Error retry with raw byte read and write (chmod best-effort with failures swallowed).
- build_tar_xz: tarfile opened "w:xz" adding the source directory under arcname ".".
- build_deb: tar the DEBIAN directory into control.tar.xz and the files directory into data.tar.xz (both inside pkg_dir), then write the deb with unix_ar: member "debian-binary" containing the ASCII text "2.0" followed by a newline, then the control.tar.xz and data.tar.xz bytes; the ar file is always closed.
- process_pkg: recreate a fresh BASE_DIR/{pkg} scratch directory with files/ and DEBIAN/ subdirs; an empty file list prints "[!] No files found for {pkg}" and returns None; otherwise copy the files, write the control file, build BASE_DIR/{pkg}.deb, print "[✔] {pkg} → {path}", remove the scratch directory and return the deb path string; any exception prints "[✖] {pkg} FAILED: {e}" and returns None.
- main: package names from sys.argv[1:] (each stripped) or the default list; prints "[+] Building {n} packages" plus a blank line, then processes each package in order.

## Constraints
Shebang; from __future__ import annotations; stdlib contextlib, os, pathlib, shutil, sys (tarfile imported lazily). Third-party: apt_pkg (init_system), apt (Cache and package objects), unix_ar (open, add_file, close). No argparse.
"""

from __future__ import annotations
import contextlib
import os
from pathlib import Path
import shutil
import sys

import apt_pkg


BASE_DIR = Path.home() / "debs"
BASE_DIR.mkdir(parents=True, exist_ok=True)
apt_pkg.init_system()


def get_installed_packages() -> list[str]:
    import apt

    cache = apt.Cache()
    return [pkg.name for pkg in cache if pkg.is_installed]


def get_package_files(pkg_name: str) -> list[str]:
    try:
        dpkg_info_dir = Path("/data/data/com.termux/files/usr/var/lib/dpkg/info")
        list_file = dpkg_info_dir / f"{pkg_name}.list"
        if not list_file.exists():
            return []
        files = list_file.read_text().splitlines()
        return [f for f in files if Path(f).exists()]
    except Exception:
        return []


def get_package_metadata(pkg_name: str) -> dict[str, str]:
    import apt

    cache = apt.Cache()
    if pkg_name not in cache:
        raise ValueError(f"Package {pkg_name} not found")
    pkg = cache[pkg_name]
    if pkg.is_installed:
        version = pkg.installed.version
    else:
        version = pkg.candidate.version
    architecture = pkg.architecture or "all"
    try:
        if hasattr(pkg, "description"):
            description = pkg.description
        elif hasattr(pkg, "candidate") and hasattr(pkg.candidate, "description"):
            description = pkg.candidate.description
        else:
            status_file = Path("/data/data/com.termux/files/usr/var/lib/dpkg/status")
            if status_file.exists():
                content = status_file.read_text()
                sections = content.split("\n\n")
                for section in sections:
                    if f"Package: {pkg_name}" in section:
                        lines = section.split("\n")
                        for line in lines:
                            if line.startswith("Description:"):
                                desc = line.replace("Description:", "").strip()
                                desc_lines = [desc]
                                idx = lines.index(line) + 1
                                while idx < len(lines) and lines[idx].startswith(" "):
                                    desc_lines.append(lines[idx].strip())
                                    idx += 1
                                description = " ".join(desc_lines)
                                break
                        break
                else:
                    description = "No description available"
            else:
                description = "No description available"
    except:
        description = "No description available"
    try:
        if hasattr(pkg, "maintainer"):
            maintainer = pkg.maintainer
        elif hasattr(pkg, "candidate") and hasattr(pkg.candidate, "maintainer"):
            maintainer = pkg.candidate.maintainer
        else:
            status_file = Path("/data/data/com.termux/files/usr/var/lib/dpkg/status")
            if status_file.exists():
                content = status_file.read_text()
                sections = content.split("\n\n")
                for section in sections:
                    if f"Package: {pkg_name}" in section:
                        lines = section.split("\n")
                        for line in lines:
                            if line.startswith("Maintainer:"):
                                maintainer = line.replace("Maintainer:", "").strip()
                                break
                        break
                else:
                    maintainer = "Unknown Maintainer"
            else:
                maintainer = "Unknown Maintainer"
    except:
        maintainer = "Unknown Maintainer"
    return {
        "Package": pkg_name,
        "Version": version,
        "Architecture": architecture,
        "Maintainer": maintainer,
        "Description": description.replace("\n", " ").strip(),
    }


def create_control_file(path: Path, meta: dict[str, str]) -> None:
    control_content = f"""Package: {meta["Package"]}
Version: {meta["Version"]}
Architecture: {meta["Architecture"]}
Maintainer: {meta["Maintainer"]}
Description: {meta["Description"]}
"""
    (path / "control").write_text(control_content)


def copy_pkg_files(files: list[str], dest: Path) -> None:
    for f in files:
        path = Path(f)
        if not path.is_file():
            continue
        target = dest / f.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copy2(f, target)
            stat_info = os.stat(f)
            os.chmod(target, stat_info.st_mode)
        except (PermissionError, OSError, shutil.Error):
            try:
                content = path.read_bytes()
                target.write_bytes(content)
                with contextlib.suppress(BaseException):
                    os.chmod(target, path.stat().st_mode)
            except:
                pass


def build_tar_xz(source_dir: Path, output_path: Path) -> None:
    import tarfile

    with tarfile.open(output_path, "w:xz") as tar:
        tar.add(source_dir, arcname=".")


def build_deb(pkg_dir: Path, output_deb: Path) -> None:
    import unix_ar

    debian_binary_content = b"2.0\n"
    control_tar_path = pkg_dir / "control.tar.xz"
    data_tar_path = pkg_dir / "data.tar.xz"
    build_tar_xz(pkg_dir / "DEBIAN", control_tar_path)
    build_tar_xz(pkg_dir / "files", data_tar_path)
    control_data = control_tar_path.read_bytes()
    data_data = data_tar_path.read_bytes()
    ar = unix_ar.open(str(output_deb), "w")
    try:
        ar.add_file("debian-binary", debian_binary_content)
        ar.add_file("control.tar.xz", control_data)
        ar.add_file("data.tar.xz", data_data)
    finally:
        ar.close()


def process_pkg(pkg_name: str) -> str | None:
    try:
        pkg_dir = BASE_DIR / pkg_name
        if pkg_dir.exists():
            shutil.rmtree(pkg_dir)
        pkg_dir.mkdir()
        files_dir = pkg_dir / "files"
        debian_dir = pkg_dir / "DEBIAN"
        files_dir.mkdir()
        debian_dir.mkdir()
        meta = get_package_metadata(pkg_name)
        files = get_package_files(pkg_name)
        if not files:
            print(f"[!] No files found for {pkg_name}")
            return
        copy_pkg_files(files, files_dir)
        create_control_file(debian_dir, meta)
        output_deb = BASE_DIR / f"{pkg_name}.deb"
        build_deb(pkg_dir, output_deb)
        print(f"[✔] {pkg_name} → {output_deb}")
        shutil.rmtree(pkg_dir)
        return str(output_deb)
    except Exception as e:
        print(f"[✖] {pkg_name} FAILED: {e}")
        return


def main() -> None:

    args = sys.argv[1:]
    pkgs = [p.strip() for p in args] if args else ["python", "mc", "python2"]
    print(f"[+] Building {len(pkgs)} packages\n")
    for pkg in pkgs:
        process_pkg(pkg)


if __name__ == "__main__":
    raise SystemExit(main())
