#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement savepkgstocsv.py, a Termux script that snapshots all installed dpkg packages into TSV and CSV backups on the shared storage.

## Goal
Query dpkg for fifteen metadata fields of every installed package, sort by installed size descending, and write both an installed.tsv and an installed.csv file under /sdcard/backups with a header row.

## Interface
Module constants: OUTPUT_DIR = Path("/sdcard/backups"); TSV_FILE = OUTPUT_DIR / "installed.tsv"; CSV_FILE = OUTPUT_DIR / "installed.csv"; FIELDS = the fifteen names Package, Version, Architecture, Status, Priority, Section, Installed-Size, Maintainer, Homepage, Description, Source, Essential, Multi-Arch, Origin, Bugs in this order; FORMAT = the dpkg-query format string that substitutes, per package line and in FIELDS order, the variables binary:Package, Version, Architecture, Status, Priority, Section, Installed-Size, Maintainer, Homepage, binary:Summary, Source, Essential, Multi-Arch, Origin, Bugs joined by tab characters with one terminating newline.
- query_packages() -> list[list[str]]: field rows, size-sorted.
- save_tsv(rows: list[list[str]]) -> None; save_csv(rows: list[list[str]]) -> None.
- main() -> None: driver.
Script entry: run main() and exit with its return.

## Behavior and Invariants
- Query runs dpkg-query -W with the format, check enabled, captured text output. Missing dpkg-query exits with the message dpkg-query not found (not a Debian-based system); nonzero exit exits with the tool's stderr, stripped.
- Rows: non-empty lines split on tabs; lines whose field count differs from len(FIELDS) are silently dropped; each kept row is echoed to stdout.
- Rows are sorted by integer Installed-Size descending, treating an empty field as zero.
- save_tsv writes the FIELDS header joined by tabs plus one row per line. save_csv uses csv.writer with newline disabled in the open call, header first. Both write UTF-8.
- main prints Saved <N> packages and both destination paths.

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib: csv, pathlib, subprocess, sys. No external dependencies. Keep the five constants and three functions.

## Known Issues
The original entry wrapped the exit value in a second SystemExit, forcing exit status 1; exit with main's return directly.
"""

from __future__ import annotations
import csv
from pathlib import Path
import subprocess
import sys


OUTPUT_DIR = Path("/sdcard/backups")
TSV_FILE = OUTPUT_DIR / "installed.tsv"
CSV_FILE = OUTPUT_DIR / "installed.csv"
FIELDS = [
    "Package",
    "Version",
    "Architecture",
    "Status",
    "Priority",
    "Section",
    "Installed-Size",
    "Maintainer",
    "Homepage",
    "Description",
    "Source",
    "Essential",
    "Multi-Arch",
    "Origin",
    "Bugs",
]
FORMAT = """${binary:Package}	${Version}	${Architecture}	${Status}	${Priority}	${Section}	${Installed-Size}	${Maintainer}	${Homepage}	${binary:Summary}	${Source}	${Essential}	${Multi-Arch}	${Origin}	${Bugs}
"""


def query_packages() -> list[list[str]]:
    try:
        proc = subprocess.run(["dpkg-query", "-W", f"-f={FORMAT}"], check=True, capture_output=True, text=True)
    except FileNotFoundError:
        sys.exit("dpkg-query not found (not a Debian-based system)")
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.stderr.strip())
    rows = []
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        cols = line.split("\t")
        if len(cols) != len(FIELDS):
            continue
        print(cols)
        rows.append(cols)
    rows.sort(key=lambda r: int(r[6] or 0), reverse=True)
    return rows


def save_tsv(rows: list[list[str]]) -> None:
    with TSV_FILE.open("w", encoding="utf-8") as f:
        f.write("\t".join(FIELDS) + "\n")
        for row in rows:
            f.write("\t".join(row) + "\n")


def save_csv(rows: list[list[str]]) -> None:
    with CSV_FILE.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(FIELDS)
        writer.writerows(rows)


def main() -> None:
    rows = query_packages()
    save_tsv(rows)
    save_csv(rows)
    print(f"Saved {len(rows)} packages")
    print(f"TSV: {TSV_FILE}")
    print(f"CSV: {CSV_FILE}")


if __name__ == "__main__":
    raise SystemExit(main())
