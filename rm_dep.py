#!/data/data/com.termux/files/usr/bin/env python
"""Remove Requires-Dist entries from METADATA of all installed distributions."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import argparse
    from collections.abc import Generator
    from collections.abc import Iterable
    from collections.abc import Iterator
    from pathlib import Path
import re
import site
import sys


RED, GREEN, CYAN, RESET = "\033[31m", "\033[32m", "\033[36m", "\033[0m"
NAME_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)")
SEP_RE = re.compile(r"[-_.]+")


def normalize(name: str) -> str:
    """PEP 503 name normalization."""
    return SEP_RE.sub("-", name).lower()


def load_deps(path: Path) -> frozenset[str]:
    """Read one dependency per line; skip blanks and '#' comments."""
    deps: set[str] = set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        name = raw.split("#", 1)[0].strip()
        if name:
            deps.add(normalize(name))
    return frozenset(deps)


def site_packages() -> list[Path]:
    from pathlib import Path

    return [Path(p) for p in site.getsitepackages() if Path(p).is_dir()]


def iter_metadata(roots: Iterable[Path]) -> Generator[Path, None, None]:
    """Yield every METADATA file under the given roots (iterative DFS)."""
    from pathlib import Path
    from loguru import logger

    for root in roots:
        stack: list[Path] = [root]
        while stack:
            current = stack.pop()
            try:
                entries = list(current.iterdir())
            except OSError as exc:
                logger.warning("skip {}: {}", current, exc)
                continue
            for entry in entries:
                if not entry.is_dir() or entry.is_symlink():
                    continue
                if entry.name.endswith(".dist-info"):
                    meta = entry / "METADATA"
                    if meta.is_file():
                        yield meta
                else:
                    stack.append(entry)


def is_target(line: str, deps: frozenset[str]) -> bool:
    key, sep, value = line.partition(":")
    if not sep or key.strip().lower() != "requires-dist":
        return False
    match = NAME_RE.match(value.strip())
    return bool(match) and normalize(match.group(1)) in deps


def colorize(diff: Iterator[str]) -> str:
    out: list[str] = []
    for line in diff:
        line = line.rstrip("\n")
        if line.startswith(("---", "+++", "@@")):
            color = CYAN
        elif line.startswith("+"):
            color = GREEN
        elif line.startswith("-"):
            color = RED
        else:
            color = ""
        out.append(f"{color}{line}{RESET if color else ''}")
    return "\n".join(out)


def process(meta: Path, deps: frozenset[str], apply: bool) -> tuple[Path, str | None, str | None]:
    """Return (path, colored diff or None, error or None). Runs in a worker."""
    import difflib

    try:
        original = meta.read_text(encoding="utf-8").splitlines(keepends=True)
        kept = [ln for ln in original if not is_target(ln, deps)]
        if len(kept) == len(original):
            return meta, None, None
        diff = difflib.unified_diff(original, kept, fromfile=f"a/{meta}", tofile=f"b/{meta}")
        if apply:
            meta.write_text("".join(kept), encoding="utf-8")
        return meta, colorize(diff), None
    except (OSError, UnicodeDecodeError) as exc:
        return meta, None, str(exc)


def build_parser() -> argparse.ArgumentParser:
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dependency", nargs="?", help="single requirement name, e.g. urllib3")
    parser.add_argument(
        "-f",
        "--file",
        type=Path,
        metavar="PATH",
        help="file with one requirement name per line ('#' comments allowed)",
    )
    parser.add_argument("-a", "--apply", action="store_true", help="write changes in place")
    return parser


def main(argv: list[str] | None = None) -> int:
    import multiprocessing as mp
    from functools import partial
    from loguru import logger

    parser = build_parser()
    args = parser.parse_args(argv)

    if bool(args.dependency) == bool(args.file):
        parser.error("provide exactly one of DEPENDENCY or -f/--file")

    if args.file:
        try:
            deps = load_deps(args.file)
        except OSError as exc:
            logger.error("cannot read {}: {}", args.file, exc)
            return 1
        if not deps:
            logger.error("no dependencies found in {}", args.file)
            return 1
        logger.info("loaded {} dependenc(y/ies) from {}", len(deps), args.file)
    else:
        deps = frozenset({normalize(args.dependency)})

    roots = site_packages()
    if not roots:
        logger.error("no site-packages directories found")
        return 1

    worker = partial(process, deps=deps, apply=args.apply)
    changed = errors = 0

    with mp.Pool(4) as pool:
        for meta, diff, err in pool.imap_unordered(worker, iter_metadata(roots)):
            if err:
                errors += 1
                logger.error("{}: {}", meta, err)
            elif diff:
                changed += 1
                print(diff)

    mode = "applied" if args.apply else "dry run (use -a to write)"
    logger.info("{} file(s) affected, {} error(s) — {}", changed, errors, mode)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
