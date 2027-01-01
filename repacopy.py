#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a package repacker that finds installed Python packages (local scan or active environment), copies their files plus dist-info metadata into wheel-like directory trees under an output base, and reports progress and failures.

## Goal
Given the active environment (via -s/--skip-scan) or site-packages/dist-packages directories discovered under the current working directory, copy every package that has a *.dist-info/RECORD into `<output>/<env>/<name>-<version>-<tags>/` structures resembling unpacked wheels, so packages can be archived or reinstalled offline. Default output base ~/tmp/repack. CLI: `repacopy [--output OUT] [-v] [-s]`. `main() -> int` returns 0 on success, 1 on fatal error or when no site-packages directories are found; entry `raise SystemExit(main())`.

## Interface
Module constant `_RGLIB_SKIP_DIRS`: the standard heavy-dir skip set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

Function `rglob(root, pattern="*", skip_dirs=None)` — os.scandir-based recursive walker matching fnmatch patterns, skipping symlinks (never followed) and skip_dirs (default the constant above); unscannable dirs ignored; slashed patterns delegate to pathlib rglob; returns a list of Paths.

Class `PackageRepacker`:
- `__init__(self, output_base: str = "~/tmp/repack") -> None` — expanduser the base, mkdir parents, keep `found_site_packages: list[Path]` (initially empty).
- `find_site_packages_dirs() -> list[Path]` — scan Path.cwd() (list with a single entry): for each venv marker name (.venv, venv, env, virtualenv) found via rglob, probe the conventional interpreter layouts (lib/python*/site-packages via glob, lib/site-packages, Lib/site-packages); then rglob for any directory named site-packages, then dist-packages. Dedupe, sort, store in found_site_packages and return. Permission/OSError during scanning is logged at debug level and scanning continues.
- `get_package_info_from_dist_info(dist_info_dir: Path) -> dict` — returns {"name": first hyphen-separated token of the dist-info directory name, "version": last token of the stem (before METADATA parsing) else None, "requires_python": None, "dependencies": []}; then parses METADATA line by line, overriding version from "Version:", setting "requires_python" from "Requires-Python:", appending each "Requires-Dist:" value to dependencies; unreadable metadata logs a WARNING and keeps whatever was parsed.
- `create_wheel_structure(package_name, metadata, files, site_packages_path, base_output_dir, original_dist_info_dir, is_pure_python) -> Path | None` — version defaults to "0.0.0" when metadata lacks one. Pure-python packages get tags py3/none/any and Root-Is-Purelib true; packages containing .so files get tags from packaging.tags.sys_tags() (first tag's interpreter/abi/platform) and Root-Is-Purelib false, with a fallback to CPython version-derived tags when packaging is unavailable. Creates wheel_dir named per wheel naming rules, a dist-info subdirectory `name-version.dist-info`, copies each RECORD-relative file: entries containing ".dist-info" go to dist-info/<basename>, everything else to wheel_dir/<relative path> (parent dirs created; missing sources logged as WARNING). Writes a WHEEL file (Wheel-Version 1.0, Generator auto-repacker 1.0, Root-Is-Purelib, Tag). Copies the original METADATA when present, else writes a minimal Metadata-Version 2.1 stub with Name and Version; copies the original RECORD, or warns when absent. Returns wheel_dir.
- `copy_package_files(dist_info_dir: Path, site_packages_path: Path, output_dir: Path) -> bool` — requires RECORD (else warn and False); get metadata; empty name -> warn and False; read RECORD comma-separated first field per line, skipping the .dist-info/RECORD entry itself, marking non-pure on any .so entry, keeping only existing paths; no files -> warn and False; build the wheel structure; success prints and returns True. Any exception is logged with traceback and returns False.
- `copy_all_packages() -> None` — for each found site-packages dir: choose output subdir name "local_env" unless the path indicates a virtualenv (contains venv/env), in which case use the environment directory name two levels above site-packages; mkdir it; glob *.dist-info and copy each via copy_package_files, counting successes; print per-dir and total counts and the final output base.

CLI: `--output/-o` default "~/tmp/repack"; `--verbose/-v` store_true (accepted; verbose logging switch); `-s/--skip-scan` store_true — use site.getsitepackages() plus site.getusersitepackages() (existing paths only) instead of scanning the cwd. No site-packages found: log ERROR, exit 1. Fatal exceptions: log with traceback, exit 1.

## Behavior and Invariants
- The scan never follows symlinks and skips heavy directories, so it stays fast on large trees.
- A package is only repacked if its dist-info contains a RECORD and at least one RECORD-listed file exists on disk.
- Packages with C extensions are tagged platform-specific; pure-python ones are tagged py3-none-any.
- Per-package failures never abort the run; every dist-info is attempted, counts are reported.
- Output mirrors RECORD-relative paths exactly (the wheel root corresponds to site-packages).

## Constraints
- Stdlib: argparse, fnmatch (fnmatchcase), os, pathlib, platform, shutil (copy2), site, sys, typing.
- Third-party: loguru — logger imported inside methods, default sink/level (no custom configuration); debug/warning/error/exception calls as described. packaging — only packaging.tags.sys_tags(), used for non-pure tags, wrapped so that missing packaging falls back to computed CPython tags. Describe both as pinned deps.
- Style: shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`; module docstring with usage and examples.

## Known Issues
- The original built wheel directory names with stray spaces before each hyphen and a trailing space (invalid wheel names), and the non-pure fallback platform tag contained stray spaces. The fixed behavior specified above uses the standard wheel naming: name with hyphens replaced by underscores, then hyphen-joined version, python tag, abi tag, platform tag with no extra whitespace.
- Several progress prints passed printf-style placeholders plus arguments to print (which does not interpolate); the intended behavior is fully formatted messages with actual values.
- The venv environment name derivation should resolve to the venv directory itself (e.g. ".venv"), not an intermediate "lib" directory; implementers must derive the environment name from the site-packages path so the output subdir identifies the environment.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import platform
import shutil
import site
import sys
from typing import TYPE_CHECKING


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


class PackageRepacker:
    def __init__(self, output_base: str = "~/tmp/repack") -> None:

        self.output_base = Path(output_base).expanduser()
        self.output_base.mkdir(parents=True, exist_ok=True)
        self.found_site_packages: list[Path] = []

    def find_site_packages_dirs(self) -> list[Path]:

        from loguru import logger

        site_packages_dirs = []
        search_paths = [Path.cwd()]
        venv_patterns = [".venv", "venv", "env", "virtualenv"]
        for search_path in search_paths:
            if not search_path.exists():
                continue
            try:
                for pattern in venv_patterns:
                    for venv_dir in rglob(search_path, pattern):
                        if venv_dir.is_dir():
                            possible_paths = [
                                venv_dir / "lib" / "python*" / "site-packages",
                                venv_dir / "lib" / "site-packages",
                                venv_dir / "Lib" / "site-packages",
                            ]
                            for possible_path in possible_paths:
                                for site_pkg in possible_path.parent.glob(possible_path.name):
                                    if site_pkg.exists() and site_pkg.is_dir():
                                        if site_pkg not in site_packages_dirs:
                                            site_packages_dirs.append(site_pkg)
                                            print("Found virtualenv site-packages: %s", site_pkg)
                for site_pkg in rglob(search_path, "site-packages"):
                    if site_pkg.is_dir() and site_pkg not in site_packages_dirs:
                        site_packages_dirs.append(site_pkg)
                        print("Found site-packages: %s", site_pkg)
                for dist_pkg in rglob(search_path, "dist-packages"):
                    if dist_pkg.is_dir() and dist_pkg not in site_packages_dirs:
                        site_packages_dirs.append(dist_pkg)
                        print("Found dist-packages: %s", dist_pkg)
            except (PermissionError, OSError) as e:
                logger.debug("Permission denied scanning {}: {}", search_path, e)
        unique_dirs = list(set(site_packages_dirs))
        unique_dirs.sort()
        self.found_site_packages = unique_dirs
        return unique_dirs

    def get_package_info_from_dist_info(self, dist_info_dir: Path) -> dict:

        from loguru import logger

        metadata = {
            "name": dist_info_dir.name.split("-")[0],
            "version": None,
            "requires_python": None,
            "dependencies": [],
        }
        parts = dist_info_dir.stem.split("-")
        if len(parts) >= 2:
            metadata["version"] = parts[-1]
        metadata_file = dist_info_dir / "METADATA"
        if metadata_file.exists():
            try:
                with Path(metadata_file).open(encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith("Version:"):
                            metadata["version"] = line.split(":", 1)[1].strip()
                        elif line.startswith("Requires-Python:"):
                            metadata["requires_python"] = line.split(":", 1)[1].strip()
                        elif line.startswith("Requires-Dist:"):
                            dep = line.split(":", 1)[1].strip()
                            metadata["dependencies"].append(dep)
            except Exception as e:
                logger.warning("Could not read metadata from {}: {}", metadata_file, e)
        return metadata

    def create_wheel_structure(
        self,
        package_name: str,
        metadata: dict,
        files: list[Path],
        site_packages_path: Path,
        base_output_dir: Path,
        original_dist_info_dir: Path,
        is_pure_python: bool,
    ) -> Path | None:

        from loguru import logger
        from packaging.tags import sys_tags

        version = metadata["version"] or "0.0.0"
        if is_pure_python:
            python_tag = "py3"
            abi_tag = "none"
            platform_tag = "any"
            root_is_purelib = "true"
        else:
            print("Detected C extensions for %s; generating platform-specific tags.", package_name)
            root_is_purelib = "false"
            try:
                best_tag = next(sys_tags())
                python_tag = best_tag.interpreter
                abi_tag = best_tag.abi
                platform_tag = best_tag.platform
                logger.debug("Using 'packaging' lib. Tags: {}-{}-{}", python_tag, abi_tag, platform_tag)
            except ImportError:
                logger.warning("`packaging` library not found. (Install with: pip install packaging)")
                logger.warning("Falling back to best-guess tags based on current system.")

                python_ver = sys.version_info
                python_tag = f"cp{python_ver.major}{python_ver.minor}"
                abi_tag = python_tag
                platform_tag = f"{platform.system().lower()} _{platform.machine()} "
                logger.debug("Fallback tags: {}-{}-{}", python_tag, abi_tag, platform_tag)
        wheel_name = f"{package_name.replace('-', '_')} -{version} -{python_tag} -{abi_tag} -{platform_tag} "
        wheel_dir = base_output_dir / wheel_name
        dist_info_dir = wheel_dir / f"{package_name}-{version}.dist-info"
        wheel_dir / f"{package_name}-{version}.data"
        dist_info_dir.mkdir(parents=True, exist_ok=True)
        for path in files:
            relative_path = path
            target_path: Path
            if ".dist-info" in str(relative_path):
                target_path = dist_info_dir / relative_path.name
            else:
                target_path = wheel_dir / relative_path
            target_path.parent.mkdir(parents=True, exist_ok=True)
            source_path = site_packages_path / path
            if source_path.exists():
                shutil.copy2(source_path, target_path)
            else:
                logger.warning("File from RECORD not found at {}", source_path)
        wheel_file = dist_info_dir / "WHEEL"
        with Path(wheel_file).open("w", encoding="utf-8") as f:
            f.write("Wheel-Version: 1.0\n")
            f.write("Generator: auto-repacker 1.0\n")
            f.write(f"Root-Is-Purelib: {root_is_purelib}\n")
            f.write(f"Tag: {python_tag}-{abi_tag}-{platform_tag}\n")
        original_metadata = original_dist_info_dir / "METADATA"
        new_metadata_path = dist_info_dir / "METADATA"
        if not new_metadata_path.exists() and original_metadata.exists():
            shutil.copy2(original_metadata, new_metadata_path)
        elif not new_metadata_path.exists():
            with Path(new_metadata_path).open("w", encoding="utf-8") as f:
                f.write("Metadata-Version: 2.1\n")
                f.write(f"Name: {package_name}\n")
                f.write(f"Version: {version}\n")
        original_record = original_dist_info_dir / "RECORD"
        if original_record.exists():
            shutil.copy2(original_record, dist_info_dir / "RECORD")
        else:
            logger.warning("Could not find original RECORD file at {}", original_record)
        return wheel_dir

    def copy_package_files(self, dist_info_dir: Path, site_packages_path: Path, output_dir: Path) -> bool:

        from loguru import logger

        try:
            record_file = dist_info_dir / "RECORD"
            if not record_file.exists():
                logger.warning(f"Skipping {dist_info_dir.name}: RECORD file not found")
                return False
            metadata = self.get_package_info_from_dist_info(dist_info_dir)
            package_name = metadata["name"]
            if not package_name:
                logger.warning("Could not determine package name for {}", dist_info_dir)
                return False
            files_to_include = []
            is_pure_python = True
            with Path(record_file).open(encoding="utf-8") as f:
                for line in f:
                    path_str = line.split(",")[0].strip()
                    if path_str and not path_str.endswith(".dist-info/RECORD"):
                        if path_str.endswith(".so"):
                            is_pure_python = False
                        full_path = site_packages_path / path_str
                        if full_path.exists():
                            files_to_include.append(Path(path_str))
            if not files_to_include:
                logger.warning("No files found for package {}", package_name)
                return False
            package_structure_path = self.create_wheel_structure(
                package_name, metadata, files_to_include, site_packages_path, output_dir, dist_info_dir, is_pure_python
            )
            if package_structure_path:
                print("Copied package files to: %s", package_structure_path)
                return True
            return False
        except Exception as e:
            logger.exception(f"Error copying files for {dist_info_dir.name}: {e}")
            return False

    def copy_all_packages(self) -> None:
        total_copied = 0
        for site_packages_dir in self.found_site_packages:
            print("Processing site-packages: %s", site_packages_dir)
            env_name = "local_env"
            try:
                if (
                    ".venv" in str(site_packages_dir)
                    or "venv" in str(site_packages_dir)
                    or "env" in str(site_packages_dir)
                ):
                    env_name = site_packages_dir.parent.parent.name
            except Exception:
                pass
            output_dir = self.output_base / env_name
            output_dir.mkdir(parents=True, exist_ok=True)
            dist_info_dirs = list(site_packages_dir.glob("*.dist-info"))
            package_count = 0
            for dist_info_dir in dist_info_dirs:
                if dist_info_dir.is_dir() and self.copy_package_files(dist_info_dir, site_packages_dir, output_dir):
                    package_count += 1
                    total_copied += 1
            print("Copied %s packages from %s", package_count, site_packages_dir)
        print("Total packages copied: %s", total_copied)
        print(f"Package files saved to: {self.output_base}")


def main() -> int:

    from loguru import logger

    parser = argparse.ArgumentParser(description="Automatically find and copy Python packages to a wheel structure")
    parser.add_argument("--output", "-o", default="~/tmp/repack", help="Output directory (default: ~/tmp/repack)")
    parser.add_argument("--verbose", "-v", action="store_true", help="Enable verbose output")
    parser.add_argument(
        "-s", "--skip-scan", action="store_true", help="Skip local scan and use current active environment only"
    )
    args = parser.parse_args()
    if args.verbose:
        pass
    try:
        repacker = PackageRepacker(output_base=args.output)
        if args.skip_scan:
            current_site_packages = site.getsitepackages()
            user_site = site.getusersitepackages()
            if user_site:
                current_site_packages.append(user_site)
            repacker.found_site_packages = [Path(p) for p in current_site_packages if Path(p).exists()]
            print(f"Using current active environment site-packages: {repacker.found_site_packages}")
        else:
            print("Scanning current directory for site-packages directories...")
            site_packages_dirs = repacker.find_site_packages_dirs()
            print(f"Found {len(site_packages_dirs)} site-packages directories")
        if not repacker.found_site_packages:
            logger.error("No site-packages directories found!")
            return 1
        repacker.copy_all_packages()
    except Exception as e:
        logger.exception("Fatal error: {}", e)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
