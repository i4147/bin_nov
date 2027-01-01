#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a resumable PyPI update checker that queries pypi.org for newer versions of every installed package, persists per-package state so interrupted runs resume, and writes a human-readable updates.txt report.

## Goal

Scan the Python environment's installed distributions, ask PyPI for the latest version of each, and record which packages need updating. Termux CLI; results land in ~/.package_updates/updates.txt with resumable state in ~/.package_updates/updates_state.json. Built for slow or interrupted networks: SIGINT saves progress and exits cleanly, and previously processed packages are skipped on the next run. No CLI flags.

## Interface

class PackageUpdateChecker:
- __init__(self): create the state directory Path.home() / ".package_updates" (exist_ok), set txt_file to updates.txt and json_file to updates_state.json inside it, initialize processed_packages as an empty dict and interrupted as False, install a SIGINT handler bound to signal_handler, then load_state().
- signal_handler(self, sig, frame): print an interrupt notice, set interrupted True, save_state(), print a confirmation that progress was saved to the state file, then sys.exit(0).
- load_state(self): when the state file exists, load the JSON and take processed_packages from its "processed_packages" key; on JSONDecodeError or KeyError print a warning and start fresh.
- save_state(self): write {"last_updated": now as an ISO string, "processed_packages": {...}} as JSON with indent 2; any exception prints a warning and never raises.
- get_installed_packages(self) -> dict[str, str]: importlib.metadata.distributions(); the key is the distribution Name lowercased with hyphens replaced by underscores, the value is dist.version; skip entries missing either; failures print a warning and return whatever was collected.
- get_latest_version(self, package_name: str) -> dict | None: try the name, then the hyphen variant (underscores replaced); GET https://pypi.org/pypi/{name}/json with a 10 second timeout; on status 200 return {"latest_version": info.version, "download_url": ..., "pypi_name": name}. Download URL preference: the first sdist packagetype URL from the urls list; else the first URL ending .tar.gz or .zip; else info.home_page or project_url. requests.RequestException and KeyError or ValueError print a per-name warning and continue to the next candidate; both failing returns None.
- write_updates_to_file(self, updates: dict[str, dict]): write the report: title "Package Updates Available", a line of 50 equals signs, a blank line; when updates is empty "No packages need updating."; else per package in sorted order "Package: {name}", "  Current version: {v}", "  Latest version:  {v}", "  Download URL:    {url or N/A}", then a line of 40 dashes. Write failures print a warning.
- check_updates(self): the main flow described below.
- main(): construct the checker and run check_updates(). Entry raises SystemExit(main()); main returns None so the exit code is 0.

## Behavior and Invariants

- Version comparison uses packaging.version.parse: needs_update is latest greater than current, falling back to plain inequality when version.InvalidVersion is raised.
- Only packages absent from processed_packages are queried, processed in sorted order with a "[{i}/{total}] Checking {name}..." line per package. Each package is recorded with current_version, latest_version, download_url, needs_update and checked_at (ISO now); when PyPI has no such package, latest_version and download_url are None and error is "Package not found on PyPI"; any other exception records error str(e) without stopping the run.
- Every 20 packages call save_state() and print a progress-saved line; sleep 0.5 seconds between packages; the loop breaks early when interrupted. After the loop save_state() unconditionally, then write_updates_to_file for the needs_update subset.
- Final output: a banner, "Update check complete!", the total packages checked, the updates-available count, both file paths, and when updates exist a sorted bullet list "{pkg}: {current} -> {latest}".
- Network access is one GET per name candidate, always with the 10 second timeout; nothing else touches the network.

## Constraints

- . No argparse; no __future__ import.
- Stdlib: datetime, json, pathlib, signal, sys, time; importlib.metadata, requests and packaging.version are imported lazily inside the methods that use them.
- Third-party as used: requests.get(url, timeout=10) with status_code and json(); packaging.version.parse, InvalidVersion, and ordering comparison of parsed versions.
"""

from datetime import datetime
import json
from pathlib import Path
import signal
import sys
import time


class PackageUpdateChecker:
    def __init__(self):
        self.output_dir = Path.home() / ".package_updates"
        self.output_dir.mkdir(exist_ok=True)
        self.txt_file = self.output_dir / "updates.txt"
        self.json_file = self.output_dir / "updates_state.json"
        self.processed_packages: dict[str, dict] = {}
        self.interrupted = False
        signal.signal(signal.SIGINT, self.signal_handler)
        self.load_state()

    def signal_handler(self, sig, frame):
        print("\n\n⚠️  Interrupt received! Saving progress...")
        self.interrupted = True
        self.save_state()
        print(f"✅ Progress saved to {self.json_file}")
        sys.exit(0)

    def load_state(self):
        if self.json_file.exists():
            try:
                with open(self.json_file, "r") as f:
                    data = json.load(f)
                    self.processed_packages = data.get("processed_packages", {})
                    print(f"📂 Loaded previous state: {len(self.processed_packages)} packages already processed")
            except (json.JSONDecodeError, KeyError):
                print("⚠️  Could not load previous state, starting fresh")
                self.processed_packages = {}

    def save_state(self):
        state = {"last_updated": datetime.now().isoformat(), "processed_packages": self.processed_packages}
        try:
            with open(self.json_file, "w") as f:
                json.dump(state, f, indent=2)
        except Exception as e:
            print(f"⚠️  Error saving state: {e}")

    def get_installed_packages(self) -> dict[str, str]:
        import importlib.metadata

        packages = {}
        try:
            for dist in importlib.metadata.distributions():
                name = dist.metadata.get("Name", "").lower().replace("-", "_")
                version_str = dist.version
                if name and version_str:
                    packages[name] = version_str
        except Exception as e:
            print(f"⚠️  Error getting installed packages: {e}")
        return packages

    def get_latest_version(self, package_name: str) -> dict | None:
        import requests

        names_to_try = [package_name, package_name.replace("_", "-")]
        for name in names_to_try:
            url = f"https://pypi.org/pypi/{name}/json"
            try:
                response = requests.get(url, timeout=10)
                if response.status_code == 200:
                    data = response.json()
                    latest_version = data["info"]["version"]
                    download_url = None
                    urls = data.get("urls", [])
                    for url_info in urls:
                        if url_info.get("packagetype") == "sdist":
                            download_url = url_info.get("url")
                            break
                    if not download_url:
                        for url_info in urls:
                            if url_info.get("url", "").endswith((".tar.gz", ".zip")):
                                download_url = url_info.get("url")
                                break
                    if not download_url:
                        download_url = data["info"].get("home_page") or data["info"].get("project_url")
                    return {"latest_version": latest_version, "download_url": download_url, "pypi_name": name}
            except requests.RequestException as e:
                print(f"  ⚠️  Network error for {name}: {e}")
                continue
            except (KeyError, ValueError) as e:
                print(f"  ⚠️  Error parsing data for {name}: {e}")
                continue
        return None

    def write_updates_to_file(self, updates: dict[str, dict]):
        try:
            with open(self.txt_file, "w") as f:
                f.write("Package Updates Available\n")
                f.write("=" * 50 + "\n\n")
                if not updates:
                    f.write("No packages need updating.\n")
                    return
                for pkg_name, info in sorted(updates.items()):
                    f.write(f"Package: {pkg_name}\n")
                    f.write(f"  Current version: {info['current_version']}\n")
                    f.write(f"  Latest version:  {info['latest_version']}\n")
                    f.write(f"  Download URL:    {info['download_url'] or 'N/A'}\n")
                    f.write("-" * 40 + "\n")
        except Exception as e:
            print(f"⚠️  Error writing to text file: {e}")

    def check_updates(self):
        from packaging import version

        print("🔍 Checking installed packages...")
        installed_packages = self.get_installed_packages()
        print(f"📦 Found {len(installed_packages)} installed packages")
        packages_to_check = {
            name: ver for name, ver in installed_packages.items() if name not in self.processed_packages
        }
        if not packages_to_check:
            print("✅ All packages already processed")
        else:
            print(f"🔄 Checking {len(packages_to_check)} packages for updates...")
            for i, (pkg_name, current_version) in enumerate(sorted(packages_to_check.items()), 1):
                if self.interrupted:
                    break
                print(f"  [{i}/{len(packages_to_check)}] Checking {pkg_name}...")
                try:
                    latest_info = self.get_latest_version(pkg_name)
                    if latest_info:
                        latest_version = latest_info["latest_version"]
                        try:
                            needs_update = version.parse(latest_version) > version.parse(current_version)
                        except version.InvalidVersion:
                            needs_update = latest_version != current_version
                        self.processed_packages[pkg_name] = {
                            "current_version": current_version,
                            "latest_version": latest_version,
                            "download_url": latest_info.get("download_url"),
                            "needs_update": needs_update,
                            "checked_at": datetime.now().isoformat(),
                        }
                        if needs_update:
                            print(f"    ⬆️  Update available: {current_version} → {latest_version}")
                        else:
                            print(f"    ✓ Up to date ({current_version})")
                    else:
                        self.processed_packages[pkg_name] = {
                            "current_version": current_version,
                            "latest_version": None,
                            "download_url": None,
                            "needs_update": False,
                            "checked_at": datetime.now().isoformat(),
                            "error": "Package not found on PyPI",
                        }
                        print(f"    ⚠️  Not found on PyPI")
                except Exception as e:
                    print(f"    ❌ Error checking {pkg_name}: {e}")
                    self.processed_packages[pkg_name] = {
                        "current_version": current_version,
                        "latest_version": None,
                        "download_url": None,
                        "needs_update": False,
                        "checked_at": datetime.now().isoformat(),
                        "error": str(e),
                    }
                if i % 20 == 0:
                    self.save_state()
                    print(f"    💾 Progress saved")
                time.sleep(0.5)
        self.save_state()
        updatable = {name: info for name, info in self.processed_packages.items() if info.get("needs_update", False)}
        self.write_updates_to_file(updatable)
        print("\n" + "=" * 50)
        print("✅ Update check complete!")
        print(f"📊 Total packages checked: {len(self.processed_packages)}")
        print(f"⬆️  Updates available: {len(updatable)}")
        print(f"📄 Results saved to: {self.txt_file}")
        print(f"💾 State saved to: {self.json_file}")
        if updatable:
            print("\n📋 Packages with updates:")
            for pkg, info in sorted(updatable.items()):
                print(f"  • {pkg}: {info['current_version']} → {info['latest_version']}")


def main():
    checker = PackageUpdateChecker()
    checker.check_updates()


if __name__ == "__main__":
    raise SystemExit(main())
