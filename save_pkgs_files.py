#!/data/data/com.termux/files/usr/bin/env python
"""
Read package names from x11.txt, run `dpkg-query --listfiles <pkg>` for each,
filter out directories (dpkg marks dirs with a trailing '/'), deduplicate,
and write a flat sorted unique file list to x11_files.txt.
"""

import subprocess
import sys
from pathlib import Path

INPUT_FILE = Path(sys.argv[1].strip())
OUTPUT_FILE = Path("list.txt")


def list_pkg_files(pkg: str):
    """Return (stdout_lines, returncode, stderr_text) for dpkg-query --listfiles."""
    proc = subprocess.run(
        ["dpkg-query", "--listfiles", pkg],
        capture_output=True,
        text=True,
    )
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

    print(
        f"\nWrote {OUTPUT_FILE}: {len(unique_files)} unique files from {len(pkgs)} packages.",
        file=sys.stderr,
    )
    if missing:
        print(f"Packages with errors ({len(missing)}):", file=sys.stderr)
        for p in missing:
            print(f"  - {p}", file=sys.stderr)

    return 0 if not missing else 2


if __name__ == "__main__":
    raise SystemExit(main())
