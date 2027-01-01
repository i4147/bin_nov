#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI audit tool that detects empty (code-free) .whl files in a directory, cross-checks them against the installed pip environment, and moves the safe ones into a subdirectory with explicit warnings about broken installs.

## Goal
Given a directory of wheel files, classify each wheel as EMPTY (no code content) or VALID, warn when an empty wheel corresponds to a package that is currently installed via pip, and interactively move uninstalled empty wheels into a destination subdirectory. Output includes per-wheel verdicts, a summary block, and remediation advice (pip uninstall/install commands) for installed-but-broken packages.

## Interface
Functions:
- is_empty_wheel(wheel_path: Path) -> bool: True when the zip contains neither any name ending in .py nor any non-directory entry outside dist-info/__pycache__ namespaces (see Behavior). On any exception prints "  Error reading <wheel_path>: <e>" and returns False.
- extract_package_info(wheel_path: Path) -> tuple[str, str] | tuple[None, None]: parse the wheel filename stem by splitting on "-"; with at least 2 parts return (first part with underscores replaced by hyphens, second part); otherwise (None, None).
- get_installed_packages() -> dict[str, str]: run pip list --format=freeze with the current interpreter; map lowercase name to version for lines containing "=="; on failure print "Warning: Could not get installed packages: <e>" and return an empty dict.
- check_pip_show(package_name) -> dict[str, str] | None: run pip show; on returncode 0 parse "Key: Value" lines (keys lowercased) into a dict; otherwise None. (Auxiliary; not invoked by the CLI flow.)
- check_package_location(package_name: str) -> tuple[str | None, bool] | tuple[None, bool]: run pip show -f; extract the Location value and set has_files True when, within the 10 lines following a "Files:" header, any non-empty line does not mention ".dist-info"; failure yields (None, False).
- analyze_wheels(source_dir, dest_dir_name: str = "empty_wheels", check_installed=True) -> None: main workflow.
- main() -> None: argparse entry.

CLI contract (argparse):
- positional directory (nargs "?", default "."): directory containing .whl files.
- -d/--dest (default "empty_wheels"): destination subdirectory name.
- --no-install-check (store_true): skip the installed-package cross-check.
- --auto-move-all (store_true): move all empty wheels without prompting (see Known Issues).
Exit status 0 in all normal paths, including the missing-directory error; nonzero only for argparse errors.

## Behavior & Invariants
- Wheel discovery is non-recursive glob of *.whl directly in the source dir. No wheels: print "No .whl files found in <dir>" and return (before any pip call).
- Empty-wheel test on the zip name list: empty if there is NO name ending in .py AND NO entry that simultaneously (a) does not start with "dist-info/" or "__pycache__/", (b) does not end with "/", and (c) does not end with ".dist-info/". A corrupt or unreadable zip counts as VALID (not empty).
- Per wheel print "Checking <name>...", then "  ✓ EMPTY wheel" or "  ✓ VALID wheel (contains code)", then a blank line. For empty wheels with a parseable package name and install check enabled, look up the lowercase package name in the installed map: if installed print "  ⚠ WARNING: Package '<name>' is INSTALLED (version <v>)", then via check_package_location "  📍 Installed at: <location>" and "  ⚠ Installation appears incomplete!" when has_files is False; if not installed print "  ℹ Package '<name>' not found in installed packages". Record installed-empty cases as {wheel, package, version} dicts.
- Summary block: a line of 40 dashes, "SUMMARY", 40 dashes, "Total wheels: N", "Valid wheels: N", "Empty wheels: N".
- If any installed-empty wheels exist, print a CRITICAL block ("⚠ CRITICAL: N empty wheels correspond to INSTALLED packages!") listing "  - <wheel name> -> <package>==<version>" plus RECOMMENDATIONS lines suggesting reinstall, and a final "IMPORTANT ACTIONS TO TAKE" block (40-dash banners, per-package listing, "pip uninstall <pkg>"/"pip install <pkg>" lines, and a combined uninstall command).
- Move phase only when at least one empty wheel exists: print "Found N empty wheel(s) total". If installed-empty wheels exist, prompt "Some empty wheels are INSTALLED. Move ONLY the uninstalled empty wheels? (y/n): " and the move set is the empty wheels EXCLUDING installed ones (the y/n answer does not change the set); otherwise prompt "Move all N empty wheels to '<dest>/'? (y/n): " and move only on answer starting with "y" (case-insensitive). With no installed-empty wheels and a non-y answer print "No wheels were moved."
- Moves create the destination directory, resolve collisions inside it by appending _1, _2, ... to the stem, use shutil.move, and print "Moved: <name> -> <dest>/<final name>", finishing with "Moved N empty wheels to <dest>/".
- main: a nonexistent directory prints "Error: Directory '<dir>' does not exist" and returns; otherwise it delegates to analyze_wheels with check_installed = not --no-install-check.

## Constraints
- Shebang exactly: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required.
- Stdlib only: argparse, pathlib, shutil, subprocess, sys, zipfile (zipfile may be imported lazily inside is_empty_wheel).
- pip is always invoked via [sys.executable, "-m", "pip", ...] with capture_output and text=True, never shell interpolation.
- Keep the exact Unicode markers (✓, ⚠, ℹ, 📍) and banner widths in output; they are part of the observable contract.

## Known Issues
- --auto-move-all was parsed but never used, so it had no effect. Fixed behavior: when set, skip every y/n prompt and move ALL detected empty wheels (including ones matching installed packages) into the destination.
- In the installed-empty prompt branch the user's "n" answer is ignored and uninstalled empty wheels are moved anyway; the fixed behavior preserves the documented semantics (move only uninstalled empty wheels) with the prompt acting as confirmation for that action.
"""

from __future__ import annotations
import argparse
from pathlib import Path
import shutil
import subprocess
import sys


def is_empty_wheel(wheel_path: Path) -> bool:
    import zipfile

    try:
        with zipfile.ZipFile(wheel_path, "r") as zip_ref:
            all_files = zip_ref.namelist()
            has_py_files = any(file.endswith(".py") for file in all_files)
            has_code_dirs = any(
                not (file.startswith(("dist-info/", "__pycache__/")))
                and not file.endswith("/")
                and not file.endswith(".dist-info/")
                for file in all_files
            )
            return not (has_py_files or has_code_dirs)
    except Exception as e:
        print(f"  Error reading {wheel_path}: {e}")
        return False


def extract_package_info(wheel_path: Path) -> tuple[str, str] | tuple[None, None]:
    wheel_name = wheel_path.stem
    parts = wheel_name.split("-")
    if len(parts) >= 2:
        name = parts[0]
        version = parts[1]
        name = name.replace("_", "-")
        return name, version
    return None, None


def get_installed_packages():
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pip", "list", "--format=freeze"], capture_output=True, text=True, check=True
        )
        installed = {}
        for line in result.stdout.strip().split("\n"):
            if "==" in line:
                name, version = line.split("==")
                installed[name.lower()] = version
        return installed
    except Exception as e:
        print(f"Warning: Could not get installed packages: {e}")
        return {}


def check_pip_show(package_name):
    try:
        result = subprocess.run([sys.executable, "-m", "pip", "show", package_name], capture_output=True, text=True)
        if result.returncode == 0:
            info = {}
            for line in result.stdout.strip().split("\n"):
                if ": " in line:
                    key, value = line.split(": ", 1)
                    info[key.lower()] = value
            return info
    except Exception:
        pass
    return None


def check_package_location(package_name: str) -> tuple[str | None, bool] | tuple[None, bool]:
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pip", "show", "-f", package_name], capture_output=True, text=True
        )
        if result.returncode == 0:
            lines = result.stdout.strip().split("\n")
            location = None
            has_files = False
            for i, line in enumerate(lines):
                if line.startswith("Location:"):
                    location = line.split(":", 1)[1].strip()
                elif line.startswith("Files:") and any(
                    file_line.strip() and ".dist-info" not in file_line for file_line in lines[i + 1 : i + 10]
                ):
                    has_files = True
            return location, has_files
    except Exception:
        pass
    return None, False


def analyze_wheels(source_dir, dest_dir_name: str = "empty_wheels", check_installed=True) -> None:
    source_path = Path(source_dir)
    dest_path = source_path / dest_dir_name
    installed_packages = get_installed_packages() if check_installed else {}
    wheel_files = list(source_path.glob("*.whl"))
    if not wheel_files:
        print(f"No .whl files found in {source_dir}")
        return
    print(f"Found {len(wheel_files)} wheel files to check")
    if check_installed:
        print(f"Found {len(installed_packages)} installed packages in current environment\n")
    empty_wheels = []
    installed_empty_wheels = []
    valid_wheels = []
    for wheel_file in wheel_files:
        print(f"Checking {wheel_file.name}...")
        if is_empty_wheel(wheel_file):
            print("  ✓ EMPTY wheel")
            pkg_name, _pkg_version = extract_package_info(wheel_file)
            if check_installed and pkg_name:
                installed_version = installed_packages.get(pkg_name.lower())
                if installed_version:
                    print(f"  ⚠ WARNING: Package '{pkg_name}' is INSTALLED (version {installed_version})")
                    location, has_files = check_package_location(pkg_name)
                    if location:
                        print(f"  📍 Installed at: {location}")
                        if not has_files:
                            print("  ⚠ Installation appears incomplete!")
                    installed_empty_wheels.append({
                        "wheel": wheel_file,
                        "package": pkg_name,
                        "version": installed_version,
                    })
                else:
                    print(f"  ℹ Package '{pkg_name}' not found in installed packages")
            empty_wheels.append(wheel_file)
        else:
            print("  ✓ VALID wheel (contains code)")
            valid_wheels.append(wheel_file)
        print()
    print("-" * 40)
    print("SUMMARY")
    print("-" * 40)
    print(f"Total wheels: {len(wheel_files)}")
    print(f"Valid wheels: {len(valid_wheels)}")
    print(f"Empty wheels: {len(empty_wheels)}")
    if installed_empty_wheels:
        print(f"""
⚠ CRITICAL: {len(installed_empty_wheels)} empty wheels correspond to INSTALLED packages!""")
        for item in installed_empty_wheels:
            print(f"  - {item['wheel'].name} -> {item['package']}=={item['version']}")
        print("\nRECOMMENDATIONS:")
        print("  1. DO NOT move/delete these wheels if you need the packages")
        print("  2. The packages are likely broken installs")
        print("  3. Consider reinstalling these packages:")
        for item in installed_empty_wheels:
            print(f"     pip uninstall {item['package']} -y")
            print(f"     pip install {item['package']}")
    if empty_wheels:
        print(f"\nFound {len(empty_wheels)} empty wheel(s) total")
        if installed_empty_wheels:
            response = input("""
Some empty wheels are INSTALLED. Move ONLY the uninstalled empty wheels? (y/n): """)
            wheels_to_move = [w for w in empty_wheels if w not in [item["wheel"] for item in installed_empty_wheels]]
        else:
            response = input(f"""
Move all {len(empty_wheels)} empty wheels to '{dest_dir_name}/'? (y/n): """)
            wheels_to_move = empty_wheels if response.lower() == "y" else []
        if wheels_to_move:
            dest_path.mkdir(exist_ok=True)
            moved_count = 0
            for wheel_file in wheels_to_move:
                dest_file = dest_path / wheel_file.name
                if dest_file.exists():
                    counter = 1
                    while dest_file.exists():
                        dest_file = dest_path / f"{wheel_file.stem}_{counter}{wheel_file.suffix}"
                        counter += 1
                shutil.move(str(wheel_file), str(dest_file))
                print(f"Moved: {wheel_file.name} -> {dest_dir_name}/{dest_file.name}")
                moved_count += 1
            print(f"\nMoved {moved_count} empty wheels to {dest_dir_name}/")
        else:
            print("No wheels were moved.")
    if installed_empty_wheels:
        print("\n" + "=" * 40)
        print("IMPORTANT ACTIONS TO TAKE")
        print("-" * 40)
        print("These packages were installed from empty wheels and are likely broken:")
        for item in installed_empty_wheels:
            print(f"  - {item['package']} (version {item['version']})")
        print("\nTo fix them:")
        print("1. Check if the packages work correctly")
        print("2. If broken, reinstall with valid wheels:")
        for item in installed_empty_wheels:
            print(f"   pip uninstall {item['package']}")
            print(f"   pip install {item['package']}  # or use a valid wheel")
        print(
            "\n3. Or completely remove them: pip uninstall "
            + " ".join([item["package"] for item in installed_empty_wheels])
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Identify and move empty .whl files, with detection of potentially installed ones"
    )
    parser.add_argument(
        "directory", nargs="?", default=".", help="Directory containing .whl files (default: current directory)"
    )
    parser.add_argument(
        "-d", "--dest", default="empty_wheels", help="Destination subdirectory name (default: 'empty_wheels')"
    )
    parser.add_argument("--no-install-check", action="store_true", help="Skip checking installed packages")
    parser.add_argument(
        "--auto-move-all", action="store_true", help="Automatically move all empty wheels without prompting"
    )
    args = parser.parse_args()
    directory_path = Path(args.directory)
    if not directory_path.exists():
        print(f"Error: Directory '{args.directory}' does not exist")
        return
    analyze_wheels(args.directory, args.dest, check_installed=not args.no_install_check)


if __name__ == "__main__":
    try:
        pass
    except ImportError:
        print("Note: 'packaging' module not found. Install it with: pip install packaging")
        print("Continuing with limited version parsing...\n")
    raise SystemExit(main())
