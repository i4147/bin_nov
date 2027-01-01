#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement autobuild.py, a script that builds .whl files in parallel from extracted PyPI source packages sitting in the current directory.

## Goal
Treat every immediate subdirectory containing a Python packaging entry point as a package, run python -m build --wheel on each with a process pool, write wheels to ./wheels, and print a per-package and summary report.

## Interface
- NUM_WORKERS = 8, CURRENT_DIR = Path.cwd(), OUTPUT_DIR = CURRENT_DIR / "wheels": module constants.
- is_package_dir(path: Path) -> bool: true when path is a directory containing setup.py, pyproject.toml, or setup.cfg.
- build_wheel(pkg_dir: Path) -> tuple[str, bool, str]: builds one package, returning (package name, success flag, message).
- main() -> None: driver.
Script entry: run main() and exit with its return (None).

## Behavior and Invariants
- main creates OUTPUT_DIR if missing, then selects sorted immediate subdirectories of CURRENT_DIR that pass is_package_dir, excluding OUTPUT_DIR itself. None found: print No package directories found in <dir> and return.
- Print the discovered package names, the wheels destination, and the worker count.
- Use multiprocessing.Pool with NUM_WORKERS processes and apply_async per package, collecting results in submission order so output is deterministic.
- build_wheel runs [sys.executable, -m, build, --wheel, --outdir, str(OUTPUT_DIR), str(pkg_dir)] with captured text output. Zero exit: (name, True, OK). Nonzero: (name, False, last 500 characters of stderr, stripped). Any exception: (name, False, Exception: <text>).
- Report each package with a check mark when built or a cross mark plus message when failed, then a final summary: Done. Success: N, Failed: M.

## Constraints
Shebang: Termux env python. No __future__ import. Stdlib only: pathlib, subprocess, sys, multiprocessing (Pool imported inside main). No third-party packages; the build backend itself is invoked as a subprocess.

## Known Issues
The original entry wrapped the exit value in a second SystemExit, forcing exit status 1; exit with main's return value directly.
"""

from pathlib import Path
import subprocess
import sys


NUM_WORKERS = 8
CURRENT_DIR = Path.cwd()
OUTPUT_DIR = CURRENT_DIR / "wheels"


def is_package_dir(path: Path) -> bool:
    if not path.is_dir():
        return False
    return (path / "setup.py").exists() or (path / "pyproject.toml").exists() or (path / "setup.cfg").exists()


def build_wheel(pkg_dir: Path) -> tuple[str, bool, str]:
    try:
        result = subprocess.run(
            [sys.executable, "-m", "build", "--wheel", "--outdir", str(OUTPUT_DIR), str(pkg_dir)],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            return (pkg_dir.name, True, "OK")
        else:
            return (pkg_dir.name, False, result.stderr.strip()[-500:])
    except Exception as e:
        return (pkg_dir.name, False, f"Exception: {e}")


def main() -> None:
    from multiprocessing import Pool

    OUTPUT_DIR.mkdir(exist_ok=True)

    pkg_dirs = sorted(p for p in CURRENT_DIR.iterdir() if is_package_dir(p) and p != OUTPUT_DIR)

    if not pkg_dirs:
        print("No package directories found in", CURRENT_DIR)
        return

    print(f"Found {len(pkg_dirs)} package(s):")
    for p in pkg_dirs:
        print("  -", p.name)
    print(f"\nBuilding wheels into: {OUTPUT_DIR}")
    print(f"Using {NUM_WORKERS} workers\n")

    results = []
    with Pool(processes=NUM_WORKERS) as pool:
        async_results = [(pkg_dir, pool.apply_async(build_wheel, (pkg_dir,))) for pkg_dir in pkg_dirs]

        for pkg_dir, ar in async_results:
            name, ok, msg = ar.get()
            status = "✓" if ok else "✗"
            print(f"[{status}] {name}: {msg if not ok else 'built'}")
            results.append((name, ok))

    # Summary
    success = sum(1 for _, ok in results if ok)
    failed = len(results) - success
    print(f"\nDone. Success: {success}, Failed: {failed}")


if __name__ == "__main__":
    raise SystemExit(main())
