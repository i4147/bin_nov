#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a PyPI update checker that records per-package check results in a resumable JSON state file, queries pypi.org in parallel for unchecked packages, and writes a requirements file of upgradable pins.

## Goal
List installed packages via dh, skip those already recorded in pkgs_state.json, query https://pypi.org/pypi/{name}/json for the rest through a multiprocessing pool, store PackageInfo results, save state, and emit requirements_upgradable.txt listing name==latest for upgradable packages plus a summary. A keyboard interrupt exits 0 with state saved; fatal errors exit 1.

## Interface
setup_logging(verbose: bool = True) -> None — removes loguru handlers; adds a stdout sink at DEBUG (verbose) or INFO with format "[{time:YYYY-MM-DD HH:mm:ss}] {level:<8} | {message}", plus a DEBUG file sink on pkg_updater.log. Invoked at import time with verbose=True.
PackageInfo dataclass: pkgname: str, installed_version: str, latest_version: str | None = None, upgradable: bool = False, checked_at: str = "", error: str | None = None; to_dict(self) -> dict (asdict); from_dict(data) classmethod returning cls(**data).
PackageStateManager: __init__(self, state_file: Path = Path("pkgs_state.json")) -> None — loads JSON into PackageInfo values, printing "✓ Resumed state: {n} packages loaded from {file}", or on JSONDecodeError/KeyError logging "✗ Failed to load state: {e}. Starting fresh." and resetting, or printing "📁 No existing state file. Starting fresh."; save_state(self) -> None (indent-2 JSON dump, debug log "💾 State saved: {file}"); update_package(self, pkg_info) -> None; get_pending_packages(self, all_packages: list[str]) -> names missing from state; get_upgradable_packages(self) -> list[PackageInfo].
query_pypi(package_name: str, installed_version: str, retries: int = 2) -> PackageInfo; _is_upgradable(installed: str, latest: str) -> bool; main() -> None.

## Behavior & Invariants
- query_pypi: GET with timeout 10 and raise_for_status; latest version from data["info"]["version"]; upgradable decided by _is_upgradable; a debug line prefixes "🔄 upgradable" or "✓ up-to-date" with padded columns. Timeout retries once per remaining attempt after a 1-second sleep, then sets error "Timeout" with warning "⏱ Timeout: {name}". HTTP 404 sets error "Not found on PyPI" and warns "❌ Not found: {name}"; other HTTP errors set "HTTP {code}" and warn "⚠ HTTP error: {name} ({code})". Any other exception stores its text as error. checked_at is a "%Y-%m-%d %H:%M:%S" timestamp captured before querying.
- _is_upgradable: packaging.version.parse comparison; on failure compare the first three dot-separated integer components as tuples; otherwise False.
- main: banner lines of 40 equals around "🚀 PyPI Package Update Checker (Multiprocessing Enabled)"; installed pairs (name, version) from dh.get_installed_packages(); pending names not in state; print "📊 Status: {checked} checked, {pending} pending"; when nothing is pending print "✓ All packages already checked. Skipping PyPI queries.", otherwise build (name, installed version) pairs (version looked up from the installed list) and run Pool(min(cpu_count, 8)) starmap query_pypi with chunksize max(1, len divided by workers), then merge the results; print "✓ Completed {n} PyPI queries". save_state always runs. Upgradable packages are written to requirements_upgradable.txt as "{name}=={latest}" lines sorted by name, with the message "📝 {n} upgradable packages saved to {file}"; otherwise print "✓ All packages are up-to-date!". A final summary block between equals lines shows total, upgradable and up-to-date counts.
- Entry guard: KeyboardInterrupt prints a new line plus "⏹ Interrupted by user. State saved." and exits 0; any other exception logs "✗ Fatal error: {e}" with traceback via loguru and exits 1.

## Constraints
Shebang; from __future__ import annotations; stdlib dataclasses, json, pathlib, sys, time, typing; multiprocessing imported lazily. Third-party: loguru; requests (lazy; exceptions.Timeout and exceptions.HTTPError); packaging (version, lazy). dh.get_installed_packages() -> list of (name, installed_version) pairs.
"""

from __future__ import annotations
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys
import time
from typing import Any

from dh import get_installed_packages
from loguru import logger


def setup_logging(verbose: bool = True) -> None:
    logger.remove()
    logger.add(
        sys.stdout, level="DEBUG" if verbose else "INFO", format="[{time:YYYY-MM-DD HH:mm:ss}] {level:<8} | {message}"
    )
    logger.add("pkg_updater.log", level="DEBUG", format="[{time:YYYY-MM-DD HH:mm:ss}] {level:<8} | {message}")


setup_logging(verbose=True)


@dataclass
class PackageInfo:
    pkgname: str
    installed_version: str
    latest_version: str | None = None
    upgradable: bool = False
    checked_at: str = ""
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PackageInfo:
        return cls(**data)


class PackageStateManager:
    def __init__(self, state_file: Path = Path("pkgs_state.json")) -> None:
        self.state_file = state_file
        self.state: dict[str, PackageInfo] = {}
        self._load_state()

    def _load_state(self) -> None:
        if self.state_file.exists():
            try:
                with open(self.state_file) as f:
                    raw_state = json.load(f)
                self.state = {name: PackageInfo.from_dict(data) for name, data in raw_state.items()}
                print(f"✓ Resumed state: {len(self.state)} packages loaded from {self.state_file}")
            except (json.JSONDecodeError, KeyError) as e:
                logger.error(f"✗ Failed to load state: {e}. Starting fresh.")
                self.state = {}
        else:
            print("📁 No existing state file. Starting fresh.")

    def save_state(self) -> None:
        state_dict = {name: pkg.to_dict() for name, pkg in self.state.items()}
        with open(self.state_file, "w") as f:
            json.dump(state_dict, f, indent=2)
        logger.debug(f"💾 State saved: {self.state_file}")

    def update_package(self, pkg_info: PackageInfo) -> None:
        self.state[pkg_info.pkgname] = pkg_info

    def get_pending_packages(self, all_packages: list[str]) -> list[str]:
        return [p for p in all_packages if p not in self.state]

    def get_upgradable_packages(self) -> list[PackageInfo]:
        return [pkg for pkg in self.state.values() if pkg.upgradable]


def query_pypi(package_name: str, installed_version: str, retries: int = 2) -> PackageInfo:

    import requests

    url = f"https://pypi.org/pypi/{package_name}/json"
    pkg_info = PackageInfo(
        pkgname=package_name, installed_version=installed_version, checked_at=time.strftime("%Y-%m-%d %H:%M:%S")
    )
    for attempt in range(retries):
        try:
            response = requests.get(url, timeout=10)
            response.raise_for_status()
            data = response.json()
            latest_version = data["info"]["version"]
            pkg_info.latest_version = latest_version
            pkg_info.upgradable = _is_upgradable(installed_version, latest_version)
            status = "🔄 upgradable" if pkg_info.upgradable else "✓ up-to-date"
            logger.debug(f"{status:20} | {package_name:30} {installed_version} → {latest_version}")
            return pkg_info
        except requests.exceptions.Timeout:
            if attempt < retries - 1:
                time.sleep(1)
                continue
            pkg_info.error = "Timeout"
            logger.warning(f"⏱ Timeout: {package_name}")
            return pkg_info
        except requests.exceptions.HTTPError:
            if response.status_code == 404:
                pkg_info.error = "Not found on PyPI"
                logger.warning(f"❌ Not found: {package_name}")
            else:
                pkg_info.error = f"HTTP {response.status_code}"
                logger.warning(f"⚠ HTTP error: {package_name} ({response.status_code})")
            return pkg_info
        except Exception as e:
            pkg_info.error = str(e)
            logger.warning(f"⚠ Error: {package_name} - {e}")
            return pkg_info
    return pkg_info


def _is_upgradable(installed: str, latest: str) -> bool:
    from packaging import version

    try:
        return version.parse(latest) > version.parse(installed)
    except Exception:
        try:
            installed_parts = [int(x) for x in installed.split(".")[:3]]
            latest_parts = [int(x) for x in latest.split(".")[:3]]
            return tuple(latest_parts) > tuple(installed_parts)
        except (ValueError, IndexError):
            return False


def main() -> None:
    from multiprocessing import Pool, cpu_count

    print("=" * 40)
    print("🚀 PyPI Package Update Checker (Multiprocessing Enabled)")
    print("=" * 40)
    state_manager = PackageStateManager()
    installed = get_installed_packages()
    all_package_names = [name for name, _ in installed]
    pending = state_manager.get_pending_packages(all_package_names)
    already_checked = len(all_package_names) - len(pending)
    print(f"📊 Status: {already_checked} checked, {len(pending)} pending")
    if not pending:
        print("✓ All packages already checked. Skipping PyPI queries.")
    else:
        pending_packages = [(name, next(v for n, v in installed if n == name)) for name in pending]
        num_workers = min(cpu_count(), 8)
        print(f"🔄 Spawning {num_workers} workers to query PyPI...")
        with Pool(processes=num_workers) as pool:
            results = pool.starmap(query_pypi, pending_packages, chunksize=max(1, len(pending_packages) // num_workers))
        for pkg_info in results:
            state_manager.update_package(pkg_info)
        print(f"✓ Completed {len(results)} PyPI queries")
    state_manager.save_state()
    upgradable = state_manager.get_upgradable_packages()
    if upgradable:
        req_file = Path("requirements_upgradable.txt")
        with open(req_file, "w") as f:
            f.writelines(
                f"{pkg.pkgname}=={pkg.latest_version}\n" for pkg in sorted(upgradable, key=lambda x: x.pkgname)
            )
        print(f"📝 {len(upgradable)} upgradable packages saved to {req_file}")
    else:
        print("✓ All packages are up-to-date!")
    print("=" * 40)
    print("📈 SUMMARY")
    print(f"   Total packages: {len(state_manager.state)}")
    print(f"   Upgradable: {len(upgradable)}")
    print(f"   Up-to-date: {len(state_manager.state) - len(upgradable)}")
    print("=" * 40)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n⏹ Interrupted by user. State saved.")
        sys.exit(0)
    except Exception as e:
        logger.error(f"✗ Fatal error: {e}", exc_info=True)
        sys.exit(1)
