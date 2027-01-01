#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement poi.py, a Termux CLI tool that installs wheel files in a single pip invocation and then deletes the archives unless asked to keep them.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, stdlib argparse/pathlib/subprocess/sys/typing only.

Functions:
- `collect_wheels(targets: list[str]) -> list[Path]` — expand targets: for each, if a directory, add resolved Paths of every *.whl glob inside; elif an existing file with .whl suffix, add it resolved; else print `[!] skipping (not a wheel or directory): <target>` to stderr. Return a sorted list of the de-duplicated resolved Paths.
- `install_wheels(wheels: list[Path]) -> bool` — print `[+] installing N package(s):` and one indented `    - <name>` per wheel, then run `<sys.executable> -m pip install --no-deps --force-reinstall <wheels...>` without check; return True exactly when returncode is 0.
- `parse_args(argv: list[str] | None = None) -> argparse.Namespace` — argparse with default prog, description "Install wheel files without dependencies and remove them afterwards."; positional `targets` (nargs +, help "wheel files or directories containing wheel files"); flag `-k/--keep` store_true, help "keep wheel files after a successful install".
- `main(argv: list[str] | None = None) -> int`.

## Behavior
Flow: parse args; collect wheels; if none, print `[!] no wheel files found` to stderr and return 1. If install fails, print `[!] pip install failed; no wheel files were removed` to stderr and return 1 (no deletions). On success and keep unset, unlink every wheel and print `[+] removed N wheel file(s)`; return 0 otherwise. Entry: under main guard `raise SystemExit(main())`.
"""

from __future__ import annotations
import argparse
from pathlib import Path
import subprocess
import sys
from typing import TYPE_CHECKING


def collect_wheels(targets: list[str]) -> list[Path]:
    """Expand the given paths into a sorted, de-duplicated list of wheel files."""

    wheels: set[Path] = set()
    for target in targets:
        path = Path(target)
        if path.is_dir():
            wheels.update(p.resolve() for p in path.glob("*.whl"))
        elif path.is_file() and path.suffix == ".whl":
            wheels.add(path.resolve())
        else:
            print(f"[!] skipping (not a wheel or directory): {target}", file=sys.stderr)
    return sorted(wheels)


def install_wheels(wheels: list[Path]) -> bool:
    """Install all wheels in one pip invocation. Returns True on success."""

    print(f"[+] installing {len(wheels)} package(s):")
    for wheel in wheels:
        print(f"    - {wheel.name}")

    cmd: list[str] = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--no-deps",
        "--force-reinstall",
        *(str(wheel) for wheel in wheels),
    ]
    result = subprocess.run(cmd, check=False)
    return result.returncode == 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:

    parser = argparse.ArgumentParser(description="Install wheel files without dependencies and remove them afterwards.")
    parser.add_argument("targets", nargs="+", help="wheel files or directories containing wheel files")
    parser.add_argument("-k", "--keep", action="store_true", help="keep wheel files after a successful install")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:

    args = parse_args(argv)
    wheels = collect_wheels(args.targets)

    if not wheels:
        print("[!] no wheel files found", file=sys.stderr)
        return 1

    if not install_wheels(wheels):
        print("[!] pip install failed; no wheel files were removed", file=sys.stderr)
        return 1

    if not args.keep:
        for wheel in wheels:
            wheel.unlink()
        print(f"[+] removed {len(wheels)} wheel file(s)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
