#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement wheel_cleaner.py, a stdlib-only Termux CLI that finds "empty" Python wheels (archives containing only dist-info metadata and no importable code) and broken installed packages whose dist-info directory references nothing outside itself.

## Goal

Three operations behind one tool: the wheels subcommand scans a directory for .whl files, classifies each as EMPTY or OK with pluggable detectors, optionally cross-checks empty wheels against packages installed in the current environment, and optionally moves the empty ones into a destination subdirectory; the installed subcommand scans a site-packages directory for .dist-info directories whose RECORD file only points inside that directory; the scan subcommand produces both reports in one pass. Input: a directory path (default current directory) and flags; output: printed report lines and summary blocks on stdout, warnings on stderr, exit code 0 on success.

## Interface

argparse with prog "wheel_cleaner.py", RawDescriptionHelpFormatter, a description about detecting empty wheels and broken installations, and an epilog that documents the detector list plus a mapping from five legacy script names to equivalent modern invocations. Subparsers on dest "command" with metavar "{wheels,installed,scan}". main(argv: Optional[Sequence[str]] = None) -> int: parses, and when no subcommand was given prints help and returns 2; otherwise returns int(args.func(args)); a KeyboardInterrupt anywhere in the command prints "Interrupted." to stderr and returns 130.

Subcommand flags, exactly:

- wheels: positional directory, nargs "?", default "."; -d/--dest, default DEFAULT_DEST; -r/--recursive store_true; --detect, action append, metavar NAME, repeatable or comma separated, accepted values are the four detector names or "all"/"any", defaulting to DEFAULT_DETECTOR; --move store_true; -y with long aliases --yes and --auto-move-all, dest assume_yes, store_true; --dry-run store_true; --check-installed store_true; -v/--verbose store_true; -q/--quiet store_true.
- installed: --path, default None (site-packages directory to inspect, default sysconfig purelib). No positional.
- scan: positional directory nargs "?" default "."; -r/--recursive; --path default None; --detect append; -q/--quiet.

Module constants that are part of the contract: DEFAULT_DEST = "empty_wheels", DEFAULT_DETECTOR = "dist-info-only", _CODE_SUFFIXES = (".py", ".so", ".pyi"), __all__ = ["main"], DETECTORS (ordered dict name to detector function), DETECTOR_HELP (the detectors documentation block), and DetectorFn = Callable[[zipfile.ZipFile, Sequence[str]], bool].

Public functions:

- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive matcher; skips symlinks and the standard heavy-directory table (git/hg/svn, __pycache__, tool caches, venvs, node_modules, site-packages, build/dist/target, IDE dirs, .cache, __pypackages__, .gradle); patterns containing a slash delegate to pathlib rglob; unreadable directories are ignored silently.
- _dist_info_prefix(names) -> Optional[str]: the first archive name ending ".dist-info/", else the first path component containing ".dist-info/" plus a trailing slash, else None.
- Detectors, each (zf, names) -> bool: dist-info-only is True when every entry is a directory entry or lives under the dist-info prefix; record is True when prefix + RECORD exists and every csv row of that RECORD starts with the prefix (KeyError, UnicodeDecodeError, BadZipFile, or OSError during reading means False); no-code is True when no entry name lowercased ends with any code suffix; no-payload reproduces legacy logic: no ".py" entry and no non-directory entry outside top-level "dist-info/" and "__pycache__/" prefixes.
- resolve_detectors(raw: Optional[Iterable[str]]) -> list[str]: falsy input returns the default detector; otherwise split each item on commas, strip and lowercase, expand "all"/"any" to every detector, dedupe preserving order, raise SystemExit with a message naming the valid choices for an unknown token; an all-blank result falls back to the default.
- wheel_is_empty(path: Path, detectors: Sequence[str], quiet: bool = False) -> bool: opens the wheel as a zip and returns True when any selected detector matches; BadZipFile and OSError print a warning to stderr (suppressed when quiet) and return False.
- find_wheels(directory: Path, recursive: bool, exclude: Optional[Path] = None) -> list[Path]: *.whl via rglob when recursive else directory.glob; keeps only regular files; drops candidates inside exclude (prefix test via relative_to); returns a sorted list.
- unique_path(directory: Path, name: str) -> Path: returns directory/name when free, otherwise stem_1, stem_2, ... with the same suffix.
- parse_wheel_name(path: Path) -> tuple[Optional[str], Optional[str]]: splits the stem on hyphens; with two or more parts returns (first part with underscores replaced by hyphens, second part) as (package, version), else (None, None).
- default_site_packages() -> Path: sysconfig.get_paths()["purelib"].
- installed_packages() -> dict[str, str]: runs python -m pip list --format=freeze with capture_output, text, check=True; any failure prints a warning to stderr and returns an empty dict; otherwise parses name==version lines into a dict keyed by lowercase name.
- pip_show(name: str) -> Optional[dict[str, str]]: runs python -m pip show name; nonzero returncode or spawn failure returns None; parses "Key: value" lines into lowercase-key dict.
- pip_show_location_and_files(name: str) -> tuple[Optional[str], bool]: runs python -m pip show -f name; failure returns (None, False); extracts the Location value and sets has_files when any of the up to nine lines following "Files:" is non-empty and does not contain ".dist-info".
- is_empty_dist_info(dist_info: Path) -> bool: requires a RECORD file; every csv row's first field resolved against dist_info.parent must stay inside the resolved dist_info directory; OSError during resolution, ValueError from the containment check, UnicodeDecodeError, csv.Error, or any OSError reading the file return False.
- find_empty_installed_packages(site_packages: Path) -> list[str]: for sorted entries named "*.dist-info" that are directories and pass is_empty_dist_info, collect their string paths; a missing site_packages yields an empty list.
- Command handlers cmd_wheels, cmd_installed, cmd_scan(args) -> int and build_parser() -> argparse.ArgumentParser implement the CLI.

## Behavior & Invariants

- cmd_wheels: a nonexistent directory prints an error to stderr and returns 2. The dest subdirectory (directory / dest) is excluded from the wheel search so relocations are never re-scanned. Each wheel prints "Checking <name> ... EMPTY" or "... OK". With --check-installed, the freeze list is loaded first and its size reported; an empty wheel whose parsed package is installed prints a WARNING with the version, then the pip show -f location and, when the installation has no real files, an "installation appears incomplete!" note; these become conflicts. A SUMMARY block then reports total, valid, and empty counts. Conflicts trigger a CRITICAL block listing wheel to package==version pairs plus RECOMMENDATIONS including reinstall command lines built with sys.executable. With no empty wheels, print a "no empty wheels" line and return 0. Report-only mode (default, or --dry-run even with --move) lists empty wheel names and returns 0 without touching disk. In move mode the conflicted wheels are never moved; a prompt (skipped with -y) asks y/n, phrased differently when conflicts exist; declining prints that no wheels were moved and returns 0. Moving creates dest with parents, relocates each moveable wheel via unique_path and shutil.move, prints per-move lines, then totals moved and valid-remaining; conflicts produce a final IMPORTANT ACTIONS block with uninstall/install command lines. All moves return 0.
- cmd_installed: missing directory prints an error and returns 2; no findings print a "none found" message; otherwise a header with the path and one line per empty dist-info path. Always returns 0 after the directory check.
- cmd_scan: missing directory returns 2; reports the installed-packages section first (site-packages skipped silently when it does not exist) then the wheels section, with explicit "nothing found" lines when either side is empty; scan does not cross-check installations, prompt, or move.
- A wheel is empty when any selected detector matches (OR semantics).
- Warnings about unreadable or invalid wheels go to stderr and are suppressed by -q; all findings and summaries go to stdout.

## Constraints

- ; module begins with from __future__ import annotations; stdlib only, no third-party dependencies. Required stdlib modules: argparse, csv, fnmatch, os, pathlib, shutil, subprocess, sys, sysconfig, textwrap, typing, zipfile.
- pip interactions must spawn [sys.executable, "-m", "pip", ...] so the tool works in any environment, and every pip call must tolerate pip being missing entirely.
- Keep the scandir-based rglob walker with its skip table, the OR-of-detectors classification, and the never-move-conflicted-wheels safety rule.

## Known Issues

- The no-payload detector only ignores top-level "dist-info/" and "__pycache__/" prefixes, so it misclassifies wheels whose metadata lives under a named "<pkg>-<ver>.dist-info/" prefix; it is retained unchanged for exact backwards compatibility with the legacy ewhl.py behavior and must be documented as such in the help text.
"""

from __future__ import annotations
import argparse
import csv
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
import textwrap
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple
import zipfile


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


__all__ = ["main"]

DEFAULT_DEST = "empty_wheels"
DEFAULT_DETECTOR = "dist-info-only"

_CODE_SUFFIXES: tuple[str, ...] = (".py", ".so", ".pyi")


def _dist_info_prefix(names: Sequence[str]) -> Optional[str]:
    for name in names:
        if name.endswith(".dist-info/"):
            return name
    for name in names:
        if ".dist-info/" in name:
            return name.split("/")[0] + "/"
    return None


def _detect_dist_info_only(zf: zipfile.ZipFile, names: Sequence[str]) -> bool:
    prefix = _dist_info_prefix(names)
    if prefix is None:
        return False
    return all(name.endswith("/") or name.startswith(prefix) for name in names)


def _detect_record(zf: zipfile.ZipFile, names: Sequence[str]) -> bool:
    prefix = _dist_info_prefix(names)
    if prefix is None:
        return False
    record = f"{prefix}RECORD"
    if record not in names:
        return False
    try:
        with zf.open(record) as handle:
            reader = csv.reader(line.decode("utf-8") for line in handle)
            for row in reader:
                if not row:
                    continue
                if not row[0].startswith(prefix):
                    return False
    except (KeyError, UnicodeDecodeError, zipfile.BadZipFile, OSError):
        return False
    return True


def _detect_no_code(zf: zipfile.ZipFile, names: Sequence[str]) -> bool:
    return not any(name.lower().endswith(_CODE_SUFFIXES) for name in names)


def _detect_no_payload(zf: zipfile.ZipFile, names: Sequence[str]) -> bool:
    has_py = any(name.endswith(".py") for name in names)
    has_other = any(
        not name.startswith(("dist-info/", "__pycache__/"))
        and not name.endswith("/")
        and not name.endswith(".dist-info/")
        for name in names
    )
    return not (has_py or has_other)


DetectorFn = Callable[[zipfile.ZipFile, Sequence[str]], bool]

DETECTORS: dict[str, DetectorFn] = {
    "dist-info-only": _detect_dist_info_only,
    "record": _detect_record,
    "no-code": _detect_no_code,
    "no-payload": _detect_no_payload,
}

DETECTOR_HELP = """\
detectors:
  dist-info-only  every entry lives under a single *.dist-info/ directory (default)
  record          every RECORD row points inside the *.dist-info/ directory
  no-code         the archive contains no .py / .so / .pyi file
  no-payload      literal ewhl.py logic (no .py file and no extra file)
  all             union of every detector above
"""


def resolve_detectors(raw: Optional[Iterable[str]]) -> list[str]:
    if not raw:
        return [DEFAULT_DETECTOR]

    chosen: list[str] = []
    for item in raw:
        for part in str(item).split(","):
            part = part.strip().lower()
            if not part:
                continue
            if part in ("all", "any"):
                for name in DETECTORS:
                    if name not in chosen:
                        chosen.append(name)
            elif part in DETECTORS:
                if part not in chosen:
                    chosen.append(part)
            else:
                raise SystemExit(f"Error: unknown detector {part!r}. Choose from: {', '.join(DETECTORS)} (or 'all')")
    return chosen or [DEFAULT_DETECTOR]


def wheel_is_empty(path: Path, detectors: Sequence[str], quiet: bool = False) -> bool:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = zf.namelist()
            return any(DETECTORS[det](zf, names) for det in detectors)
    except zipfile.BadZipFile:
        if not quiet:
            print(f"  Warning: {path} is not a valid zip file", file=sys.stderr)
        return False
    except OSError as exc:
        if not quiet:
            print(f"  Warning: cannot read {path}: {exc}", file=sys.stderr)
        return False


def find_wheels(directory: Path, recursive: bool, exclude: Optional[Path] = None) -> list[Path]:
    candidates = rglob(directory, "*.whl") if recursive else directory.glob("*.whl")
    result: list[Path] = []
    for candidate in candidates:
        if not candidate.is_file():
            continue
        if exclude is not None:
            try:
                candidate.relative_to(exclude)
                continue
            except ValueError:
                pass
        result.append(candidate)
    return sorted(result)


def unique_path(directory: Path, name: str) -> Path:
    target = directory / name
    if not target.exists():
        return target
    stem, suffix = Path(name).stem, Path(name).suffix
    counter = 1
    while target.exists():
        target = directory / f"{stem}_{counter}{suffix}"
        counter += 1
    return target


def parse_wheel_name(path: Path) -> tuple[Optional[str], Optional[str]]:
    parts = path.stem.split("-")
    if len(parts) >= 2:
        return parts[0].replace("_", "-"), parts[1]
    return None, None


def default_site_packages() -> Path:
    return Path(sysconfig.get_paths()["purelib"])


def installed_packages() -> dict[str, str]:
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "list", "--format=freeze"], capture_output=True, text=True, check=True
        )
    except Exception as exc:  # noqa: BLE001 - pip may be missing entirely
        print(f"Warning: could not list installed packages: {exc}", file=sys.stderr)
        return {}

    packages: dict[str, str] = {}
    for line in proc.stdout.strip().splitlines():
        if "==" in line:
            name, version = line.split("==", 1)
            packages[name.lower()] = version
    return packages


def pip_show(name: str) -> Optional[dict[str, str]]:
    try:
        proc = subprocess.run([sys.executable, "-m", "pip", "show", name], capture_output=True, text=True)
    except Exception:  # noqa: BLE001
        return None
    if proc.returncode != 0:
        return None
    info: dict[str, str] = {}
    for line in proc.stdout.strip().splitlines():
        if ": " in line:
            key, value = line.split(": ", 1)
            info[key.lower()] = value
    return info


def pip_show_location_and_files(name: str) -> tuple[Optional[str], bool]:
    try:
        proc = subprocess.run([sys.executable, "-m", "pip", "show", "-f", name], capture_output=True, text=True)
    except Exception:  # noqa: BLE001
        return None, False
    if proc.returncode != 0:
        return None, False

    lines = proc.stdout.strip().split("\n")
    location: Optional[str] = None
    has_files = False
    for index, line in enumerate(lines):
        if line.startswith("Location:"):
            location = line.split(":", 1)[1].strip()
        elif line.startswith("Files:"):
            window = lines[index + 1 : index + 10]
            if any(entry.strip() and ".dist-info" not in entry for entry in window):
                has_files = True
    return location, has_files


def is_empty_dist_info(dist_info: Path) -> bool:
    record = dist_info / "RECORD"
    if not record.is_file():
        return False

    root = dist_info.resolve()
    try:
        with record.open(newline="", encoding="utf-8") as handle:
            for row in csv.reader(handle):
                if not row:
                    continue
                try:
                    target = (dist_info.parent / row[0]).resolve()
                except OSError:
                    return False
                try:
                    target.relative_to(root)
                except ValueError:
                    return False
    except (OSError, UnicodeDecodeError, csv.Error):
        return False
    return True


def find_empty_installed_packages(site_packages: Path) -> list[str]:
    found: list[str] = []
    if not site_packages.is_dir():
        return found
    for entry in sorted(site_packages.iterdir()):
        if entry.name.endswith(".dist-info") and entry.is_dir() and is_empty_dist_info(entry):
            found.append(str(entry))
    return found


def cmd_wheels(args: argparse.Namespace) -> int:
    directory = Path(args.directory)
    if not directory.is_dir():
        print(f"Error: directory '{args.directory}' does not exist", file=sys.stderr)
        return 2

    detectors = resolve_detectors(args.detect)
    dest_dir = directory / args.dest
    wheels = find_wheels(directory, args.recursive, exclude=dest_dir)

    if not wheels:
        print(f"No .whl files found in {directory}")
        return 0

    print(f"Found {len(wheels)} wheel file(s) to check (detectors: {', '.join(detectors)})")

    installed: dict[str, str] = {}
    if args.check_installed:
        installed = installed_packages()
        print(f"Found {len(installed)} installed package(s) in the current environment")

    empty: list[Path] = []
    valid: list[Path] = []
    conflicts: list[tuple[Path, str, str]] = []

    for wheel in wheels:
        if wheel_is_empty(wheel, detectors, quiet=args.quiet):
            print(f"Checking {wheel.name} ... EMPTY")
            empty.append(wheel)
        else:
            print(f"Checking {wheel.name} ... OK")
            valid.append(wheel)
            continue

        if not args.check_installed:
            continue

        package, _ = parse_wheel_name(wheel)
        if not package:
            continue
        version = installed.get(package.lower())
        if version is None:
            if args.verbose:
                print(f"  info: package '{package}' is not installed")
            continue

        print(f"  WARNING: package '{package}' is INSTALLED (version {version})")
        location, has_files = pip_show_location_and_files(package)
        if location:
            print(f"  installed at: {location}")
            if not has_files:
                print("  installation appears incomplete!")
        conflicts.append((wheel, package, version))

    print("-" * 40)
    print("SUMMARY")
    print("-" * 40)
    print(f"Total wheels : {len(wheels)}")
    print(f"Valid wheels : {len(valid)}")
    print(f"Empty wheels : {len(empty)}")

    if conflicts:
        print(f"\nCRITICAL: {len(conflicts)} empty wheel(s) correspond to INSTALLED packages!")
        for wheel, package, version in conflicts:
            print(f"  - {wheel.name} -> {package}=={version}")
        print("\nRECOMMENDATIONS:")
        print("  1. DO NOT move/delete these wheels if you still need the packages")
        print("  2. The packages are likely broken installs")
        print("  3. Consider reinstalling them:")
        for _, package, _ in conflicts:
            print(f"     {sys.executable} -m pip uninstall {package} -y")
            print(f"     {sys.executable} -m pip install {package}")

    if not empty:
        print("\nNo empty wheels found!")
        return 0

    if args.dry_run or not args.move:
        print(f"\nFound {len(empty)} empty wheel(s) (report only -- pass --move to relocate them)")
        for wheel in empty:
            print(f"  {wheel.name}")
        return 0

    installed_paths = {wheel for wheel, _, _ in conflicts}
    moveable = [w for w in empty if w not in installed_paths]

    if not args.assume_yes:
        if conflicts:
            question = (
                f"\n{len(conflicts)} empty wheel(s) belong to INSTALLED packages. "
                f"Move only the remaining {len(moveable)} uninstalled empty wheel(s)? (y/n): "
            )
        else:
            question = f"\nMove {len(empty)} empty wheel(s) to '{args.dest}/'? (y/n): "
        answer = input(question).strip().lower()
        if answer not in ("y", "yes"):
            print("No wheels were moved.")
            return 0

    if not moveable:
        print("Nothing to move (every empty wheel belongs to an installed package).")
        return 0

    dest_dir.mkdir(parents=True, exist_ok=True)
    moved = 0
    for wheel in moveable:
        target = unique_path(dest_dir, wheel.name)
        shutil.move(str(wheel), str(target))
        print(f"Moved: {wheel.name} -> {args.dest}/{target.name}")
        moved += 1

    print(f"\nMoved {moved} empty wheel(s) to {dest_dir}")
    print(f"Valid wheels remaining: {len(valid)}")

    if conflicts:
        print("\n" + "=" * 40)
        print("IMPORTANT ACTIONS TO TAKE")
        print("-" * 40)
        print("These packages were installed from empty wheels and are likely broken:")
        for _, package, version in conflicts:
            print(f"  - {package} (version {version})")
        print("\nTo fix them:")
        for _, package, _ in conflicts:
            print(f"   {sys.executable} -m pip uninstall {package}")
            print(f"   {sys.executable} -m pip install {package}  # or use a valid wheel")

    return 0


def cmd_installed(args: argparse.Namespace) -> int:
    site_packages = Path(args.path) if args.path else default_site_packages()
    if not site_packages.is_dir():
        print(f"Error: site-packages directory '{site_packages}' does not exist", file=sys.stderr)
        return 2

    found = find_empty_installed_packages(site_packages)
    if not found:
        print(f"No empty installed packages found in {site_packages}.")
        return 0

    print(f"=== Empty installed packages ({site_packages}) ===")
    for path in found:
        print(f"  {path}")
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    directory = Path(args.directory)
    if not directory.is_dir():
        print(f"Error: directory '{args.directory}' does not exist", file=sys.stderr)
        return 2

    site_packages = Path(args.path) if args.path else default_site_packages()
    detectors = resolve_detectors(args.detect)

    empty_packages = find_empty_installed_packages(site_packages) if site_packages.is_dir() else []
    empty_wheels = [
        wheel for wheel in find_wheels(directory, args.recursive) if wheel_is_empty(wheel, detectors, quiet=args.quiet)
    ]

    if empty_packages:
        print("\n=== Empty installed packages (site-packages) ===")
        for path in empty_packages:
            print(f"  {path}")
    else:
        print("\nNo empty installed packages found.")

    if empty_wheels:
        print("\n=== Empty wheel files ===")
        for wheel in empty_wheels:
            print(f"  {wheel}")
    else:
        print("\nNo empty wheel files found.")

    if not empty_packages and not empty_wheels:
        print("\nNo empty packages or wheels found.")

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wheel_cleaner.py",
        description=(
            "Detect (and optionally move) 'empty' Python wheels -- wheels that "
            "contain only *.dist-info metadata and no importable code -- and "
            "find broken installations in site-packages."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent(f"""\
            {DETECTOR_HELP}
            original script mapping:
              ewhl.py               ->  wheels . --move -y
              ewhl2.py              ->  wheels . --move --check-installed
              emptypkg.py           ->  scan .
              emptywhl.py           ->  wheels --detect record --move -y
              find_empty_wheels.py  ->  wheels . -r --detect no-code --move -y
            """),
    )

    subparsers = parser.add_subparsers(dest="command", metavar="{wheels,installed,scan}")

    wheels = subparsers.add_parser(
        "wheels",
        help="scan a directory for empty .whl files",
        description="Scan a directory for empty .whl files and optionally move them.",
    )
    wheels.add_argument(
        "directory", nargs="?", default=".", help="directory containing .whl files (default: current directory)"
    )
    wheels.add_argument(
        "-d", "--dest", default=DEFAULT_DEST, help=f"destination subdirectory name (default: {DEFAULT_DEST!r})"
    )
    wheels.add_argument(
        "-r",
        "--recursive",
        action="store_true",
        help="search subdirectories recursively (find_empty_wheels.py behaviour)",
    )
    wheels.add_argument(
        "--detect",
        action="append",
        metavar="NAME",
        help="empty-wheel detector(s); repeatable or comma separated "
        f"({', '.join(DETECTORS)}, or 'all'). Default: {DEFAULT_DETECTOR}",
    )
    wheels.add_argument("--move", action="store_true", help="move the empty wheels into --dest (default: report only)")
    wheels.add_argument(
        "-y",
        "--yes",
        "--auto-move-all",
        dest="assume_yes",
        action="store_true",
        help="do not prompt before moving (ewhl2.py --auto-move-all / ewhl.py behaviour)",
    )
    wheels.add_argument("--dry-run", action="store_true", help="explicitly report only, never move anything")
    wheels.add_argument(
        "--check-installed",
        action="store_true",
        help="cross-check empty wheels against the packages installed in the current environment (ewhl2.py behaviour)",
    )
    wheels.add_argument("-v", "--verbose", action="store_true", help="show detailed per-wheel output")
    wheels.add_argument(
        "-q", "--quiet", action="store_true", help="suppress warnings about unreadable/invalid wheel files"
    )
    wheels.set_defaults(func=cmd_wheels)

    installed = subparsers.add_parser(
        "installed",
        help="find empty *.dist-info directories in site-packages",
        description="Find installed packages that consist of metadata only.",
    )
    installed.add_argument(
        "--path", default=None, help="site-packages directory to inspect (default: sysconfig purelib)"
    )
    installed.set_defaults(func=cmd_installed)

    scan = subparsers.add_parser(
        "scan",
        help="report empty installed packages AND empty wheels (emptypkg.py)",
        description="Combined report: empty site-packages entries and empty wheels.",
    )
    scan.add_argument(
        "directory", nargs="?", default=".", help="directory containing .whl files (default: current directory)"
    )
    scan.add_argument("-r", "--recursive", action="store_true", help="search subdirectories recursively")
    scan.add_argument("--path", default=None, help="site-packages directory to inspect (default: sysconfig purelib)")
    scan.add_argument(
        "--detect",
        action="append",
        metavar="NAME",
        help="empty-wheel detector(s); repeatable or comma separated "
        f"({', '.join(DETECTORS)}, or 'all'). Default: {DEFAULT_DETECTOR}",
    )
    scan.add_argument(
        "-q", "--quiet", action="store_true", help="suppress warnings about unreadable/invalid wheel files"
    )
    scan.set_defaults(func=cmd_scan)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if getattr(args, "command", None) is None:
        parser.print_help()
        return 2

    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
