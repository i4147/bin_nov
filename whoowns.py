#!/data/data/com.termux/files/usr/bin/env python
"""
Report which Termux package owns a given file, and show similar filenames.

Usage:
    python whoowns.py 'libdbus-1.so'
    python whoowns.py /data/data/com.termux/files/usr/bin/python3

Requires: rapidfuzz  (pkg install python-rapidfuzz)
"""

import subprocess
import sys
import os

try:
    from rapidfuzz import fuzz, process
except ImportError:
    print("Error: rapidfuzz is required.\nInstall with:  pkg install python-rapidfuzz", file=sys.stderr)
    sys.exit(2)

SCORE_CUTOFF = 60  # 0..100, rapidfuzz scale
MAX_ROWS = 30


def dpkg_search(pattern: str):
    """Run `dpkg -S <pattern>`; return list of (package, path) tuples."""
    try:
        r = subprocess.run(
            ["dpkg", "-S", pattern],
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        print("Error: 'dpkg' not found. This script expects Termux.", file=sys.stderr)
        sys.exit(2)

    out = []
    for line in r.stdout.splitlines():
        if ": " in line:
            pkg, path = line.split(": ", 1)
            out.append((pkg.strip(), path.strip()))
    return out


def main() -> int:
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <filename>", file=sys.stderr)
        return 1

    query = sys.argv[1]

    # 1. Fast exact/substring lookup via dpkg's own glob
    pattern = query if (query.startswith("/") or query.startswith("*")) else f"*{query}*"
    exact = dpkg_search(pattern)
    exact_pairs = set(exact)

    # 2. Get the full installed-file list, extract basenames for scoring
    files = dpkg_search("*")
    if not files:
        print("No installed files found. Is dpkg's database readable?", file=sys.stderr)
        return 1

    basenames = [os.path.basename(p).lower() for _, p in files]

    # 3. Fuzzy-score every basename against the query
    q = os.path.basename(query.lower())
    hits = process.extract(
        q,
        basenames,
        scorer=fuzz.WRatio,
        limit=None,
        score_cutoff=SCORE_CUTOFF,
    )
    # hits: list of (matched_basename, score, index)

    # 4. Merge exact + fuzzy results; exact hits always shown first
    rows = []
    for base, score, idx in hits:
        pkg, path = files[idx]
        rows.append((pkg, path in exact_pairs, score / 100.0, pkg, path))

    # Make sure exact hits appear even if below the cutoff
    for pkg, path in exact:
        if not any(r[4] == path for r in rows):
            rows.append((pkg, True, 1.0, pkg, path))

    if not rows:
        print(f"No similar filenames found for '{query}' (cutoff={SCORE_CUTOFF}/100)")
        return 1

    # Sort: exact first, then by score descending
    rows.sort(key=lambda r: (-int(r[1]), -r[2]))

    print(f"Results for '{query}':\n")
    print(f"     {'SCORE':>6}  {'PACKAGE':<24}  PATH")
    print("-" * 78)
    for _, is_exact, score, pkg, path in rows[:MAX_ROWS]:
        mark = "=>" if is_exact else "  "
        print(f"{mark}  {score:6.2f}  {pkg:<24}  {path}")

    pkgs = sorted({r[3] for r in rows[:MAX_ROWS]})
    print(f"\nPackage(s): {', '.join(pkgs)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
