#!/data/data/com.termux/files/usr/bin/env python
"""pipmeta — reverse dependency lookups in installed package metadata.

Consolidates find_req.py (which distributions require X?) and
remove_req.py (strip the `Requires-Dist: X` lines from those
distributions' METADATA files).

    pipmeta.py who-requires requests
    pipmeta.py strip requests --dry-run
    pipmeta.py who-requires pillow --root /path/to/site-packages
"""

from __future__ import annotations

import argparse
import site
import sys
from pathlib import Path

from novutil import atomic_write, rglob


def user_site() -> Path:
    try:
        return Path(site.getusersitepackages())
    except Exception:
        return Path.home() / ".local/lib/python3.12/site-packages"


def system_site() -> Path:
    try:
        paths = site.getsitepackages()
        if paths:
            return Path(paths[0])
    except Exception:
        pass
    return Path(
        f"/data/data/com.termux/files/usr/lib/python{sys.version_info.major}{sys.version_info.minor}/site-packages"
    )


def metadata_files(root: Path):
    for path in rglob(root, "METADATA"):
        if path.parent.name.endswith((".dist-info", ".egg-info")):
            yield path


def who_requires(pkg: str, root: Path) -> int:
    needle = f"requires-dist: {pkg.lower()}"
    found = 0
    for meta in metadata_files(root):
        try:
            text = meta.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if needle in text.lower():
            print(meta.parent.name)
            found += 1
    return 0


def strip(pkg: str, root: Path, dry_run: bool) -> int:
    fragment = f"Requires-Dist: {pkg}"
    changed = 0
    for meta in metadata_files(root):
        try:
            lines = meta.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        kept = [ln for ln in lines if fragment not in ln]
        if len(kept) != len(lines):
            changed += 1
            print(f"{meta.parent.name} updated.")
            if not dry_run:
                atomic_write(meta, "\n".join(kept) + "\n")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="pipmeta", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_who = sub.add_parser("who-requires", help="list distributions that require PKG")
    p_who.add_argument("pkg")
    p_who.add_argument("--root", type=Path, default=None, help="site-packages root")

    p_strip = sub.add_parser("strip", help="remove Requires-Dist: PKG lines from METADATA")
    p_strip.add_argument("pkg")
    p_strip.add_argument("--root", type=Path, default=None, help="site-packages root")
    p_strip.add_argument("--dry-run", "-D", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "who-requires":
        return who_requires(args.pkg, args.root or user_site())
    return strip(args.pkg, args.root or system_site(), args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
