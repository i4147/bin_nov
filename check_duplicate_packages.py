#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a diagnostic that reports Python packages installed in both the system site-packages directories and the user site directory, printing each copy's location and version and flagging version mismatches, with the two scans running in parallel threads.

## Goal
Enumerate every site-packages directory known to the site module, split system vs user locations, discover packages in each (regular packages, dist-info/egg-info metadata directories, top-level .py modules), intersect by name, and print a report including versions parsed from package metadata. Runs as a script or an importable module; no CLI options.

## Interface
- get_site_directories() -> tuple[list[pathlib.Path], list[pathlib.Path]]: (system dirs, user dirs).
- scan_directory_for_packages(directory: pathlib.Path) -> dict[str, pathlib.Path]
- find_duplicate_packages(system_packages: dict[str, pathlib.Path], user_packages: dict[str, pathlib.Path]) -> dict[str, tuple[pathlib.Path, pathlib.Path]]
- process_system_directories(system_dirs: list[pathlib.Path]) -> dict[str, pathlib.Path]; process_user_directories(user_dirs: list[pathlib.Path]) -> dict[str, pathlib.Path]
- analyze_package_versions(package_name: str, system_location: pathlib.Path, user_location: pathlib.Path) -> dict[str, str] with keys "system_version"/"user_version", default "unknown"
- main() -> None

## Behavior & Invariants
- Site discovery: system candidates are site.getsitepackages() minus the user site path; the user location is site.getusersitepackages(), included only when it exists.
- Package detection per directory entry: a subdirectory containing __init__.py maps its directory name to the path; a directory whose suffix is .dist-info or .egg-info maps the name part before the first hyphen; a top-level file with the .py suffix maps its stem. PermissionError prints "Warning: Permission denied accessing {directory}" to stderr; any other scan error prints "Warning: Error scanning {directory}: {e}".
- Each side runs its directory scans in a ThreadPoolExecutor with one worker per directory (minimum 1); per-directory results merge as futures complete; a future failure prints "Error processing {directory}: {e}" to stderr and is otherwise ignored.
- Duplicates are the intersection of the two name maps, emitted in sorted name order.
- main: prints "Python Package Duplicate Checker" over a 40-dash rule, both directory lists ("System site directories:" then "User site directory:"), then "Scanning for packages...". The two side scans run concurrently in a ThreadPoolExecutor(max_workers=2). With no user site directory it prints "No user site-packages directory found." and returns. A "Results:" block reports "  System packages found: {n}", "  User packages found: {n}", "  Duplicate packages: {n}". Each duplicate prints an empty line, the literal line "📦 {pkg_name}", "   System:  {path}" plus an indented "            Version: {v}" when known, "   User:    {path}" likewise, and "   ⚠️  Version mismatch!" when both versions are known and differ. With no duplicates it prints "✅ No duplicate packages found." A closing advisory block explains the shadowing risk and suggests removing user copies of system-wide packages, ending with a 40-dash rule.
- Version lookup: for a .dist-info/.egg-info location, read METADATA then PKG-INFO and take the first line starting with "Version:" (text after the colon, stripped). Otherwise search the entry's parent directory (or the file's parent for a module) for "{name}-*.dist-info" then "{name}-*.egg-info", take the first hit, and read METADATA then PKG-INFO the same way. Every failure is swallowed into "unknown".
- Site enumeration failure prints "Error getting site directories: {e}" to stderr and exits 1.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required.
- Stdlib only: pathlib, site, sys, typing; concurrent.futures imported at point of use.

## Known Issues
The original scanner contained an unreachable branch that re-checked whether a plain file was also a directory for dist-info/egg-info suffixes; the fixed behavior implements only the three live detection rules above.
"""

from __future__ import annotations
import pathlib
import site
import sys
from typing import TYPE_CHECKING


def get_site_directories() -> tuple[list[pathlib.Path], list[pathlib.Path]]:

    site_dirs = [pathlib.Path(p) for p in site.getsitepackages()]
    user_site = pathlib.Path(site.getusersitepackages())
    system_site_dirs = [d for d in site_dirs if d != user_site]
    user_site_dirs = [user_site] if user_site.exists() else []
    return system_site_dirs, user_site_dirs


def scan_directory_for_packages(directory: pathlib.Path) -> dict[str, pathlib.Path]:

    packages = {}
    if not directory.exists():
        return packages
    try:
        for item in directory.iterdir():
            if item.is_dir():
                if (item / "__init__.py").exists():
                    packages[item.name] = item
                elif item.suffix in {".dist-info", ".egg-info"}:
                    pkg_name = item.name.split("-")[0]
                    packages[pkg_name] = item
            elif item.is_file():
                if item.suffix == ".py":
                    packages[item.stem] = item
                elif (item.suffix in {".dist-info", ".egg-info"}) and item.is_dir():
                    pkg_name = item.name.split("-")[0]
                    packages[pkg_name] = item
    except PermissionError:
        print(f"Warning: Permission denied accessing {directory}", file=sys.stderr)
    except Exception as e:
        print(f"Warning: Error scanning {directory}: {e}", file=sys.stderr)
    return packages


def find_duplicate_packages(
    system_packages: dict[str, pathlib.Path], user_packages: dict[str, pathlib.Path]
) -> dict[str, tuple[pathlib.Path, pathlib.Path]]:
    duplicates = {}
    common_packages = set(system_packages.keys()) & set(user_packages.keys())
    for pkg_name in sorted(common_packages):
        duplicates[pkg_name] = (system_packages[pkg_name], user_packages[pkg_name])
    return duplicates


def process_system_directories(system_dirs: list[pathlib.Path]) -> dict[str, pathlib.Path]:

    import concurrent.futures

    system_packages = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(system_dirs) or 1) as executor:
        future_to_dir = {
            executor.submit(scan_directory_for_packages, directory): directory for directory in system_dirs
        }
        for future in concurrent.futures.as_completed(future_to_dir):
            directory = future_to_dir[future]
            try:
                packages = future.result()
                system_packages.update(packages)
            except Exception as e:
                print(f"Error processing {directory}: {e}", file=sys.stderr)
    return system_packages


def process_user_directories(user_dirs: list[pathlib.Path]) -> dict[str, pathlib.Path]:

    import concurrent.futures

    user_packages = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(user_dirs) or 1) as executor:
        future_to_dir = {executor.submit(scan_directory_for_packages, directory): directory for directory in user_dirs}
        for future in concurrent.futures.as_completed(future_to_dir):
            directory = future_to_dir[future]
            try:
                packages = future.result()
                user_packages.update(packages)
            except Exception as e:
                print(f"Error processing {directory}: {e}", file=sys.stderr)
    return user_packages


def analyze_package_versions(
    package_name: str, system_location: pathlib.Path, user_location: pathlib.Path
) -> dict[str, str]:
    versions = {"system_version": "unknown", "user_version": "unknown"}
    for location_type, location in [("system", system_location), ("user", user_location)]:
        try:
            if location.suffix in [".dist-info", ".egg-info"]:
                metadata_files = ["METADATA", "PKG-INFO"]
                for metadata_file in metadata_files:
                    metadata_path = location / metadata_file
                    if metadata_path.exists():
                        with open(metadata_path) as f:
                            for line in f:
                                if line.startswith("Version:"):
                                    version_key = f"{location_type}_version"
                                    versions[version_key] = line.split(":", 1)[1].strip()
                                    break
            else:
                parent_dir = location.parent if location.is_file() else location
                dist_info_dirs = list(parent_dir.glob(f"{package_name}-*.dist-info"))
                if not dist_info_dirs:
                    dist_info_dirs = list(parent_dir.glob(f"{package_name}-*.egg-info"))
                for dist_dir in dist_info_dirs[:1]:
                    metadata_path = dist_dir / "METADATA"
                    if not metadata_path.exists():
                        metadata_path = dist_dir / "PKG-INFO"
                    if metadata_path.exists():
                        with open(metadata_path) as f:
                            for line in f:
                                if line.startswith("Version:"):
                                    version_key = f"{location_type}_version"
                                    versions[version_key] = line.split(":", 1)[1].strip()
                                    break
        except Exception:
            pass
    return versions


def main() -> None:

    import concurrent.futures

    print("Python Package Duplicate Checker")
    print("-" * 40)
    try:
        system_dirs, user_dirs = get_site_directories()
    except Exception as e:
        print(f"Error getting site directories: {e}", file=sys.stderr)
        sys.exit(1)
    print("\nSystem site directories:")
    for d in system_dirs:
        print(f"  - {d}")
    print("\nUser site directory:")
    for d in user_dirs:
        print(f"  - {d}")
    if not user_dirs:
        print("\nNo user site-packages directory found.")
        return
    print("\nScanning for packages...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        system_future = executor.submit(process_system_directories, system_dirs)
        user_future = executor.submit(process_user_directories, user_dirs)
        system_packages = system_future.result()
        user_packages = user_future.result()
    duplicates = find_duplicate_packages(system_packages, user_packages)
    print("\nResults:")
    print(f"  System packages found: {len(system_packages)}")
    print(f"  User packages found: {len(user_packages)}")
    print(f"  Duplicate packages: {len(duplicates)}")
    if duplicates:
        print("\n" + "=" * 40)
        print("Packages installed in BOTH system and user directories:")
        print("-" * 40)
        for pkg_name, (system_loc, user_loc) in duplicates.items():
            versions = analyze_package_versions(pkg_name, system_loc, user_loc)
            print(f"\n📦 {pkg_name}")
            print(f"   System:  {system_loc}")
            if versions["system_version"] != "unknown":
                print(f"            Version: {versions['system_version']}")
            print(f"   User:    {user_loc}")
            if versions["user_version"] != "unknown":
                print(f"            Version: {versions['user_version']}")
            if (versions["system_version"] != "unknown" and versions["user_version"] != "unknown") and versions[
                "system_version"
            ] != versions["user_version"]:
                print("   ⚠️  Version mismatch!")
    else:
        print("\n✅ No duplicate packages found.")
    print("\n" + "=" * 40)
    print("Note: Having packages in both locations can lead to confusion about")
    print("which version is being used. Consider removing user installations of")
    print("packages that are already available system-wide.")


if __name__ == "__main__":
    raise SystemExit(main())
