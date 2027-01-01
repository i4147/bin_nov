#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement system_pkgs_reinstaller.py, a resumable Termux batch reinstaller for packages listed in a keys file.

## Goal
Read package names from a text file (one per line, blank lines and #-comments ignored), reinstall each with apt, remember progress in a sidecar file so re-runs resume, and delete cached .deb archives after each success to save disk space.

## Interface
Constants:
- PROGRESS_SUFFIX = ".progress"; the progress file is the package file's sibling named pkg_file.name + ".progress".
- APT_ARCHIVES = Path("/data/data/com.termux/cache/apt/archives").
- APT_ENV: copy of os.environ with the key APT_CONFIG guaranteed present (existing value or empty string); informational, see Known Issues.

Functions:
- read_packages(filepath: Path) -> list[str].
- load_progress(progress_file: Path) -> dict[str, Any]: default {"completed": [], "failed": [], "current": None}; loaded JSON is normalized with setdefault for those keys; JSONDecodeError or OSError prints "Warning: could not read progress file ({e}), starting fresh" and returns the default.
- save_progress(progress_file: Path, progress: dict[str, Any]) -> None: JSON with indent 2 written to a .tmp sibling, then atomically replaced onto the progress file.
- cleanup_deb(pkg: str) -> list[Path]: unlink archives matching pkg_*.deb, pkg-*.deb, and pkg.deb under APT_ARCHIVES; per-file failures print "Could not remove {path}: {e}"; any removals print "Freed: {comma-joined names}"; returns the removed paths.
- reinstall(pkg: str) -> None: dh.runcmd(["apt", "-qq", "install", "-y", "--reinstall", pkg], show_output=True), which streams the command's output live; failures surface as exceptions.
- main() -> None; entry raise SystemExit(main()).

CLI (manual argv): one positional package file; --reset flag.

## Behavior & Invariants
- No positional argument: print "Usage: python reinstall_pkgs.py <pkg_file> [--reset]", exit 1.
- --reset deletes an existing progress file and prints "Progress reset.".
- Empty package list: "No packages found in {pkg_file}", exit 0.
- done = completed plus failed; pending drops both. Nothing pending: "All packages already processed." plus a "Previously failed: ..." line when applicable, exit 0. Resuming prints "Resuming: {done}/{total} already processed, {n} remaining.".
- Per pending package: store it as current and save, print "[{i}/{n}] Reinstalling {pkg} ...", reinstall; success appends to completed and cleans the .deb cache; any exception prints "Failed to install {pkg}: {e}" and appends to failed; then clear current and save again.
- KeyboardInterrupt: print "Interrupted. Progress saved — re-run to continue.", exit 130.
- End: "Done." plus "  Completed: {n}" and "  Failed:    {n}" lines and a failed-package list when any. Normal completion exits 0 (main returns None).

## Known Issues
- APT_ENV is declared but never used; keep it as a module constant for compatibility but the flow must not depend on it.

## Constraints
 Stdlib: glob, json, os, pathlib, sys, typing. External dh: runcmd(cmd list, show_output bool) -> (rc, stdout, stderr). No argparse, no subprocess.
"""

from __future__ import annotations
import glob
import json
import os
from pathlib import Path
import sys
from typing import Any

from dh import runcmd


PROGRESS_SUFFIX: str = ".progress"
APT_ARCHIVES: Path = Path("/data/data/com.termux/cache/apt/archives")

APT_ENV: dict[str, str] = {**os.environ, "APT_CONFIG": os.environ.get("APT_CONFIG", "")}


def read_packages(filepath: Path) -> list[str]:
    pkgs: list[str] = []
    with filepath.open("r") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            pkgs.append(line)
    return pkgs


def load_progress(progress_file: Path) -> dict[str, Any]:
    if not progress_file.exists():
        return {"completed": [], "failed": [], "current": None}
    try:
        with progress_file.open("r") as f:
            data: dict[str, Any] = json.load(f)
        data.setdefault("completed", [])
        data.setdefault("failed", [])
        data.setdefault("current", None)
        return data
    except (json.JSONDecodeError, OSError) as e:
        print(f"Warning: could not read progress file ({e}), starting fresh")
        return {"completed": [], "failed": [], "current": None}


def save_progress(progress_file: Path, progress: dict[str, Any]) -> None:
    tmp: Path = progress_file.with_suffix(progress_file.suffix + ".tmp")
    with tmp.open("w") as f:
        json.dump(progress, f, indent=2)
    tmp.replace(progress_file)


def cleanup_deb(pkg: str) -> list[Path]:
    patterns: list[str] = [f"{pkg}_*.deb", f"{pkg}-*.deb", f"{pkg}.deb"]
    removed: list[Path] = []
    for pat in patterns:
        for path_str in glob.glob(str(APT_ARCHIVES / pat)):
            path = Path(path_str)
            try:
                path.unlink()
                removed.append(path)
            except OSError as e:
                print(f"  Could not remove {path}: {e}")
    if removed:
        print(f"  Freed: {', '.join(p.name for p in removed)}")
    return removed


def reinstall(pkg: str) -> None:
    cmd: list[str] = ["apt", "-qq", "install", "-y", "--reinstall", pkg]
    runcmd(cmd, show_output=True)


def main() -> None:
    args: list[str] = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags: set[str] = {a for a in sys.argv[1:] if a.startswith("--")}

    if not args:
        print("Usage: python reinstall_pkgs.py <pkg_file> [--reset]")
        sys.exit(1)

    pkg_file: Path = Path(args[0])
    progress_file: Path = pkg_file.with_name(pkg_file.name + PROGRESS_SUFFIX)

    if "--reset" in flags and progress_file.exists():
        progress_file.unlink()
        print("Progress reset.")

    pkgs: list[str] = read_packages(pkg_file)
    if not pkgs:
        print(f"No packages found in {pkg_file}")
        sys.exit(0)

    progress: dict[str, Any] = load_progress(progress_file)
    done: set[str] = set(progress["completed"]) | set(progress["failed"])
    pending: list[str] = [p for p in pkgs if p not in done]

    if not pending:
        print("All packages already processed.")
        if progress["failed"]:
            print(f"Previously failed: {', '.join(progress['failed'])}")
        sys.exit(0)

    if done:
        print(f"Resuming: {len(done)}/{len(pkgs)} already processed, {len(pending)} remaining.")

    try:
        for i, pkg in enumerate(pending, 1):
            progress["current"] = pkg
            save_progress(progress_file, progress)

            print(f"\n[{i}/{len(pending)}] Reinstalling {pkg} ...")
            try:
                reinstall(pkg)
                progress["completed"].append(pkg)
                cleanup_deb(pkg)
            except Exception as e:
                print(f"Failed to install {pkg}: {e}")
                progress["failed"].append(pkg)

            progress["current"] = None
            save_progress(progress_file, progress)
    except KeyboardInterrupt:
        print("\nInterrupted. Progress saved — re-run to continue.")
        sys.exit(130)

    print("\nDone.")
    print(f"  Completed: {len(progress['completed'])}")
    print(f"  Failed:    {len(progress['failed'])}")
    if progress["failed"]:
        print(f"  Failed packages: {', '.join(progress['failed'])}")


if __name__ == "__main__":
    raise SystemExit(main())
