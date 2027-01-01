#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a dpkg file-list collector: read package names from a text file, run dpkg-query --listfiles for each, and write one sorted, deduplicated list of owned files.

## Interface
- Module-level constants evaluated at import: INPUT_FILE = Path(sys.argv[1].strip()), so the first CLI argument is consumed at import time; OUTPUT_FILE = Path("list.txt").
- list_pkg_files(pkg: str) -> tuple[list[str], int, str]: run ["dpkg-query", "--listfiles", <pkg>] captured and text; return the stdout lines, the returncode and the stripped stderr.
- main() -> int: returns 1 when the input file is missing ("Error: <path> not found" to stderr) or when no valid package lines remain ("Error: no packages found in <path>" to stderr); 0 on full success; 2 when any package query failed.

## Behavior & Invariants
Package parsing: splitlines, strip, drop empty lines and lines starting with #, dedupe preserving order. Progress goes to stderr: "[i/N] <pkg>: FAILED (<err>)" for a nonzero returncode, with the package recorded as missing, or "[i/N] <pkg>: +K new files" otherwise. File collection: skip blank entries and entries ending with a trailing slash, which is how dpkg marks directories; count only first-seen paths. Write OUTPUT_FILE utf-8 with every unique file path sorted, one per line with a newline. Final stderr summary "Wrote list.txt: <n> unique files from <m> packages." followed, when failures occurred, by "Packages with errors (<k>):" and "  - <pkg>" bullets.

## Known Issues
The module docstring claims the output is x11_files.txt but the implemented constant writes list.txt; list.txt is the contract. Importing the module without a CLI argument raises IndexError by design of the import-time constant; running as a script always passes one.

## Constraints
 (no future import in this module); stdlib only: pathlib, subprocess, sys; requires the dpkg-query binary on PATH.
"""

from pathlib import Path
import subprocess
import sys


INPUT_FILE = Path(sys.argv[1].strip())
OUTPUT_FILE = Path("list.txt")


def list_pkg_files(pkg: str):
    """Return (stdout_lines, returncode, stderr_text) for dpkg-query --listfiles."""
    proc = subprocess.run(["dpkg-query", "--listfiles", pkg], capture_output=True, text=True)
    return proc.stdout.splitlines(), proc.returncode, proc.stderr.strip()


def main() -> int:
    if not INPUT_FILE.is_file():
        print(f"Error: {INPUT_FILE} not found", file=sys.stderr)
        return 1

    # Read package list: strip whitespace, drop empty lines & comments, dedupe
    seen_pkgs = set()
    pkgs = []
    for raw in INPUT_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line in seen_pkgs:
            continue
        seen_pkgs.add(line)
        pkgs.append(line)

    if not pkgs:
        print(f"Error: no packages found in {INPUT_FILE}", file=sys.stderr)
        return 1

    missing = []
    unique_files = set()

    for i, pkg in enumerate(pkgs, 1):
        files, rc, err = list_pkg_files(pkg)
        if rc != 0:
            missing.append(pkg)
            print(f"[{i}/{len(pkgs)}] {pkg}: FAILED ({err})", file=sys.stderr)
            continue

        added = 0
        for f in files:
            # dpkg lists directories with a trailing '/'; skip those and blanks
            if not f or f.endswith("/"):
                continue
            if f not in unique_files:
                unique_files.add(f)
                added += 1

        print(f"[{i}/{len(pkgs)}] {pkg}: +{added} new files", file=sys.stderr)

    # Write a flat, sorted, unique list of file paths
    with OUTPUT_FILE.open("w", encoding="utf-8") as out:
        for f in sorted(unique_files):
            out.write(f + "\n")

    print(f"\nWrote {OUTPUT_FILE}: {len(unique_files)} unique files from {len(pkgs)} packages.", file=sys.stderr)
    if missing:
        print(f"Packages with errors ({len(missing)}):", file=sys.stderr)
        for p in missing:
            print(f"  - {p}", file=sys.stderr)

    return 0 if not missing else 2


if __name__ == "__main__":
    raise SystemExit(main())
