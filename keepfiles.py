#!/data/data/com.termux/files/usr/bin/env python
"""Filter a list of paths to file paths only (optionally by extension).

Reads a file of paths (one per line), keeps only lines pointing to existing
files, and rewrites the file in place. Default behaviour is identical to the
original script; new flags are all opt-in.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def atomic_write(path: Path, content: str) -> None:
    """Write content to path atomically via a sibling temp file."""
    if not path.parent.is_dir():
        sys.exit(f"Error: directory does not exist: {path.parent}")
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(content)
    tmp.replace(path)


def normalize_exts(exts: list[str]) -> set[str]:
    """Normalize ['py', '.sh, .txt'] -> {'.py', '.sh', '.txt'}."""
    out: set[str] = set()
    for item in exts:
        for piece in item.split(","):
            piece = piece.strip().lower()
            if not piece:
                continue
            if not piece.startswith("."):
                piece = "." + piece
            out.add(piece)
    return out


def matches_exts(path: Path, exts: set[str]) -> bool:
    """True if path's name ends with any of the normalized extensions."""
    if not exts:
        return True
    name = path.name.lower()
    return any(name.endswith(ext) for ext in exts)


def parse_args(argv: list[str]) -> argparse.Namespace:
    prog = Path(argv[0]).name if argv else "remove_dirs.py"
    p = argparse.ArgumentParser(
        prog=prog,
        description="Keep only file paths in a list file and update it in place.",
    )
    p.add_argument("paths_file", type=Path, help="File containing one path per line.")
    p.add_argument(
        "-e",
        "--ext",
        action="append",
        default=[],
        metavar="EXT",
        help="Keep only files with this extension (e.g. .py or py). "
        "May be repeated or comma-separated: -e .py,sh -e .txt.",
    )
    p.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        metavar="FILE",
        help="Write results to FILE instead of updating the input in place.",
    )
    p.add_argument(
        "-r",
        "--removed",
        type=Path,
        default=None,
        metavar="FILE",
        help="Also write the removed lines to FILE.",
    )
    p.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="Do not write any file; only report what would happen.",
    )
    p.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Print summary counts only, not the list of removed lines.",
    )
    p.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Also list the kept lines.",
    )
    return p.parse_args(argv[1:])


def main(argv: list[str] | None = None) -> None:
    if argv is None:
        argv = sys.argv
    args = parse_args(argv)

    paths_file: Path = args.paths_file
    if not paths_file.is_file():
        sys.exit(f"Error: not a file: {paths_file}")

    exts = normalize_exts(args.ext)

    kept: list[str] = []
    removed: list[str] = []

    for raw in paths_file.read_text().splitlines():
        line = raw.strip()
        if not line:
            continue
        p = Path(line).expanduser()
        if not p.is_file() or not matches_exts(p, exts):
            removed.append(line)
            continue
        kept.append(line)

    if not args.dry_run:
        target = args.output if args.output is not None else paths_file
        atomic_write(target, "\n".join(kept) + ("\n" if kept else ""))
        if args.removed is not None:
            atomic_write(args.removed, "\n".join(removed) + ("\n" if removed else ""))

    # --- Reporting (stderr, matching original behaviour) ---
    if removed:
        if args.quiet:
            print(f"Removed {len(removed)} line(s).", file=sys.stderr)
        else:
            print(f"Removed {len(removed)} line(s):", file=sys.stderr)
            for line in removed:
                print(f"  - {line}", file=sys.stderr)
    else:
        print("Removed 0 lines.", file=sys.stderr)

    #    if args.verbose and kept:
    #        print(f"Kept {len(kept)} line(s):", file=sys.stderr)
    #        for line in kept:
    #            print(f"  + {line}", file=sys.stderr)
    #    else:
    #        print(f"Kept {len(kept)} line(s).", file=sys.stderr)

    if args.dry_run:
        print("Dry run: no files were modified.", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
