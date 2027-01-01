#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement sanity-check.py, a Termux health check that audits every installed dpkg package and reports pending apt upgrades.

## Goal
List all installed packages via dpkg-query, verify each one's dpkg status, then simulate an apt-get upgrade and summarize problems and available updates.

## Interface
- get_installed_packages() -> list[str]: raw dpkg-query output lines, one per package.
- check_package_health(package_name: str) -> tuple[bool, str]: (True, OK) when healthy, else (False, reason).
- check_for_updates() -> str: simulated-upgrade report text.
- main() -> None: report driver.
Script entry: run main() and exit with its return.

## Behavior and Invariants
All shell work goes through dh.runcmd(cmd, show_output=True), which returns (rc, stdout, stderr).
- get_installed_packages: run dpkg-query -W with a single-quoted format emitting Package, Status, Version separated by tab characters per line; return stdout lines. On any failure print Error listing installed packages and exit 1.
- check_package_health: run dpkg -l <name>; find the line containing the package name, take its first whitespace-separated token; a token starting with ii means healthy (True, OK); otherwise (False, Status: <token>). On failure return (False, Error checking package). A package with no matching line yields a not-healthy outcome rather than crashing the caller.
- main splits each installed line on tabs, strips stray single quotes from the package name, and prints a [!] <name>: <message> line per unhealthy package with a running issue count.
- Update check: run apt-get -s upgrade; if the output contains 0 upgraded, 0 newly installed print All packages are up to date., otherwise print Updates are available. Run 'sudo apt-get upgrade' to update., an Update Info header, and the full simulation output.
- Final summary prints Issues found: N plus a closing verdict line (All packages are properly installed. when zero).

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib: sys. External: dh.runcmd only. Keep the four-function split.

## Known Issues
The original entry wrapped the exit value in a second SystemExit, forcing exit status 1; exit with main's return value directly.
"""

from __future__ import annotations
import sys

from dh import runcmd


def get_installed_packages() -> list[str]:
    try:
        _ret, txt, _err = runcmd(["dpkg-query", "-W", "-f='${Package}\t${Status}\t${Version}\n'"], show_output=True)
        return txt.splitlines()
    except:
        print("Error listing installed packages")
        sys.exit(1)


def check_package_health(package_name: str):
    try:
        _ret, txt, _err = runcmd(["dpkg", "-l", package_name], show_output=True)
        lines = txt.splitlines()
        for line in lines:
            if package_name in line:
                status = line.split()[0]
                if status.startswith("ii"):
                    return (True, "OK")
                return (False, f"Status: {status}")
    except:
        return (False, "Error checking package")


def check_for_updates() -> str:
    try:
        _res, txt, _err = runcmd(["apt-get", "-s", "upgrade"], show_output=True)
        return txt
    except:
        return "Error checking for updates"


def main() -> None:
    print("=== Installed Packages Sanity Check ===")
    installed_pkgs = get_installed_packages()
    print(f"Found {len(installed_pkgs)} installed packages.\n")
    issues_found = 0
    for pkg_info in installed_pkgs:
        pkg_name, _status, _version = pkg_info.split("\t")
        pkg_name = pkg_name.strip("'")
        is_ok, msg = check_package_health(pkg_name)
        if not is_ok:
            print(f"[!] {pkg_name}: {msg}")
            issues_found += 1
    print("\n=== Update Check ===")
    update_info = check_for_updates()
    if "0 upgraded, 0 newly installed" in update_info:
        print("All packages are up to date.")
    else:
        print("Updates are available. Run 'sudo apt-get upgrade' to update.")
        print("--- Update Info ---")
        print(update_info)
    print("\n=== Summary ===")
    print(f"Issues found: {issues_found}")
    if issues_found == 0:
        print("All packages are properly installed.")
    else:
        print("Some packages may need attention.")


if __name__ == "__main__":
    raise SystemExit(main())
