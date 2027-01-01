#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a CLI that finds .py files and packages in a directory whose names would shadow stdlib modules or PyPI distributions, reports them as JSON, and can rename them.

## Goal
Scan one directory for importable names (top-level .py files are modules, directories containing __init__.py are packages), compare each normalized name against the stdlib name set (dh.STDLIB) and the PyPI popularity list at /sdcard/data/pip.json, and write a JSON report. Exit codes: 0 = no conflicts, 1 = conflicts found (fixed or not), 2 = usage error.

## Interface
- PIP_JSON = Path("/sdcard/data/pip.json"); DEFAULT_REPORT = Path("conflict_report.json").
- normalize(name: str) -> str: collapse runs of hyphens, dots and underscores to a hyphen, strip, lowercase.
- load_pypi_names(path: Path) -> set[str]: missing file -> stderr "warning: {path} not found -- PyPI check skipped" and empty set; JSON array records: list/tuple -> normalize(str(rec[0])), bare string -> normalize(rec).
- installed_distributions() -> set[str]: normalized Name metadata of every installed distribution; per-distribution metadata failures skip that distribution.
- collect_targets(root: Path) -> iterator of (path, import_name, kind): sorted root.iterdir(); .py file -> (path, stem, "module"); directory with __init__.py -> (path, name, "package").
- unique_target(path: Path) -> Path: first non-existing {stem}_{n}{suffix}, n starting at 1.
- parse_args() -> argparse.Namespace; main() -> int.
Flags: -a/--autofix store_true (rename conflicting files by inserting _N before the extension); -o/--output type=Path default DEFAULT_REPORT; -d/--dir type=Path default current directory; -i/--installed-only store_true (PyPI conflicts restricted to packages installed in this interpreter; stdlib check unaffected).

## Behavior & Invariants
- -d resolved first; not a directory -> stderr "error: {root} is not a directory", exit 2.
- Stdlib wins: build a normalized-to-original lookup from STDLIB (first name kept); a stdlib hit is reported with type "stdlib" and shadows = original stdlib name; otherwise a PyPI hit reports type "pypi" with shadows = the import name. Records carry type, path, filename, import_name, shadows, kind.
- Report JSON (indent 2, ensure_ascii False, parent directories created): scanned_dir, timestamp (strftime "%Y-%m-%dT%H:%M:%S"), autofix, installed_only, checked, total_conflicts, renamed, conflicts; non-autofix records get fixed: False.
- Autofix: vanished source -> fixed False, fix_error "source disappeared"; rename via unique_target; OSError -> fixed False, fix_error = message; success sets fixed True, new_path, new_filename and counts renamed.
- stdout: "Scanned {checked} importable item(s) in {root}"; "PyPI filter: installed-only" under -i; "Report written to {output}"; no conflicts -> "OK: no filename conflicts detected." exit 0; otherwise "Found {n} conflict(s):" with lines "  [{type}] {filename:<35} shadows {kind} '{shadows}'" plus "  ->  {new_filename}" or "  (fix failed: {err})" when autofixing; then "Renamed {r}/{n} item(s)." or "Run with -a / --autofix to rename them."; exit 1.

## Constraints
Stdlib: argparse, json, pathlib, re, sys, time. Third-party as used: dh.STDLIB (frozenset of stdlib module names); importlib_metadata (the backport package) providing distributions(). Shebang only; no __future__ import in source.
"""

import argparse
from importlib.metadata import distributions
import json
from pathlib import Path
import re
import sys
import time

from dh import STDLIB
from importlib_metadata import distributions


PIP_JSON = Path("/sdcard/data/pip.json")
DEFAULT_REPORT = Path("conflict_report.json")


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).strip().lower()


def load_pypi_names(path: Path) -> set[str]:
    if not path.exists():
        print(f"warning: {path} not found -- PyPI check skipped", file=sys.stderr)
        return set()
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    names: set[str] = set()
    for rec in data:
        if isinstance(rec, (list, tuple)) and rec:
            names.add(normalize(str(rec[0])))
        elif isinstance(rec, str):
            names.add(normalize(rec))
    return names


def installed_distributions() -> set[str]:
    try:
        pass
    except ImportError:  # pragma: no cover - very old Python
        pass

    names: set[str] = set()
    for dist in distributions():
        try:
            raw = dist.metadata["Name"]
        except Exception:
            raw = None
        if raw:
            names.add(normalize(str(raw)))
    return names


def collect_targets(root: Path):
    for p in sorted(root.iterdir()):
        if p.is_file() and p.suffix == ".py":
            yield p, p.stem, "module"
        elif p.is_dir() and (p / "__init__.py").is_file():
            yield p, p.name, "package"


def unique_target(path: Path) -> Path:
    stem, suffix = path.stem, path.suffix
    n = 1
    while True:
        candidate = path.with_name(f"{stem}_{n}{suffix}")
        if not candidate.exists():
            return candidate
        n += 1


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Detect and optionally fix filename conflicts with stdlib / PyPI packages."
    )
    ap.add_argument(
        "-a", "--autofix", action="store_true", help="rename conflicting files by inserting '_N' before the extension"
    )
    ap.add_argument(
        "-o", "--output", type=Path, default=DEFAULT_REPORT, help=f"path of the JSON report (default: {DEFAULT_REPORT})"
    )
    ap.add_argument("-d", "--dir", type=Path, default=Path.cwd(), help="directory to scan (default: current directory)")
    ap.add_argument(
        "-i",
        "--installed-only",
        action="store_true",
        help="only report PyPI conflicts for packages installed in this interpreter (stdlib check is unaffected)",
    )
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    root: Path = args.dir.resolve()
    if not root.is_dir():
        print(f"error: {root} is not a directory", file=sys.stderr)
        return 2

    stdlib_lookup: dict[str, str] = {}
    for n in STDLIB:
        stdlib_lookup.setdefault(normalize(n), n)

    pypi = load_pypi_names(PIP_JSON)
    if args.installed_only:
        installed = installed_distributions()
        pypi &= installed

    conflicts: list[dict] = []
    checked = 0

    for path, import_name, kind in collect_targets(root):
        checked += 1
        key = normalize(import_name)

        real = stdlib_lookup.get(key)
        if real is not None:
            conflicts.append({
                "type": "stdlib",
                "path": str(path),
                "filename": path.name,
                "import_name": import_name,
                "shadows": real,
                "kind": kind,
            })
            continue

        if key in pypi:
            conflicts.append({
                "type": "pypi",
                "path": str(path),
                "filename": path.name,
                "import_name": import_name,
                "shadows": import_name,
                "kind": kind,
            })

    renamed = 0
    if args.autofix:
        for c in conflicts:
            old = Path(c["path"])
            if not old.exists():
                c["fixed"] = False
                c["fix_error"] = "source disappeared"
                continue
            new = unique_target(old)
            try:
                old.rename(new)
                c["fixed"] = True
                c["new_path"] = str(new)
                c["new_filename"] = new.name
                renamed += 1
            except OSError as e:
                c["fixed"] = False
                c["fix_error"] = str(e)
    else:
        for c in conflicts:
            c["fixed"] = False

    report = {
        "scanned_dir": str(root),
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "autofix": args.autofix,
        "installed_only": args.installed_only,
        "checked": checked,
        "total_conflicts": len(conflicts),
        "renamed": renamed,
        "conflicts": conflicts,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    print(f"Scanned {checked} importable item(s) in {root}")
    if args.installed_only:
        print("PyPI filter: installed-only")
    print(f"Report written to {args.output}")
    if not conflicts:
        print("OK: no filename conflicts detected.")
        return 0

    print(f"\nFound {len(conflicts)} conflict(s):")
    for c in conflicts:
        tag = f"[{c['type']}]"
        line = f"  {tag:<8} {c['filename']:<35} shadows {c['kind']} '{c['shadows']}'"
        if args.autofix and c.get("fixed"):
            line += f"  ->  {c['new_filename']}"
        elif args.autofix and not c.get("fixed"):
            line += f"  (fix failed: {c.get('fix_error', '?')})"
        print(line)

    if args.autofix:
        print(f"\nRenamed {renamed}/{len(conflicts)} item(s).")
    else:
        print("\nRun with -a / --autofix to rename them.")

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
