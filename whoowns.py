#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Report which Termux package owns a file and show similar installed filenames.

## Goal
Given one filename argument (a basename or a path), run dpkg -S for a fast exact/glob hit, then fuzzy-match the query basename against every installed file's basename with rapidfuzz, and print a ranked table (exact hits first, then score descending, capped at 30 rows) plus the owning packages.

## Interface
- dpkg_search(pattern: str) -> list[tuple[str, str]]: subprocess dpkg -S pattern, captured, text mode; FileNotFoundError → stderr "Error: 'dpkg' not found. This script expects Termux.", exit 2; stdout lines containing ": " split into (package, path) pairs.
- main() -> int.
Import-time guard: failing to import rapidfuzz prints stderr "Error: rapidfuzz is required." plus "Install with:  pkg install python-rapidfuzz" and exits 2. Constants: SCORE_CUTOFF = 60 (0..100 scale), MAX_ROWS = 30.

## Behavior
argv length not exactly 2 → stderr "Usage: {argv0} <filename>", return 1. The dpkg pattern is the query itself when it starts with "/" or "*", otherwise "*query*". The full file list comes from dpkg -S "*"; empty → stderr "No installed files found. Is dpkg's database readable?", return 1. Fuzzy stage: process.extract(lowercased query basename, lowercased basenames, scorer=fuzz.WRatio, limit=None, score_cutoff=60) yielding (match, score, index). Rows carry (package, is_exact, score/100.0, package, path); exact hits below the cutoff are appended with score 1.0. No rows → "No similar filenames found for '{q}' (cutoff=60/100)", return 1. Sort exact-first then score descending. Output: "Results for '{query}':", a header with SCORE right-aligned to 6 and PACKAGE left-aligned to 24, a 78-dash rule, then rows "{=> mark or two spaces}  {score:6.2f}  {package:<24}  {path}" up to 30, and "Package(s): {comma-separated sorted package names}". Return 0.

## Constraints
 required; NO annotations future import. Stdlib: subprocess, sys, os. Third-party: rapidfuzz (fuzz.WRatio, process.extract).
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
