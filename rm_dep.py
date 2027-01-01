#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI that deletes matching "Requires-Dist" lines from installed package METADATA files across site-packages, printing unified diffs and rewriting files in place.

## Goal
Given one or more requirement names (command line, requirement files, or interactive input), remove every matching "Requires-Dist:" header from all .dist-info/METADATA files under the interpreter's site-packages directories. Diffs go to stdout, loguru diagnostics to stderr; exit code 0 on success, 1 on errors.

## Interface
- normalize(name: str) -> str: PEP 503 - collapse runs of hyphens, dots and underscores to a single hyphen, lowercase.
- load_deps(path: Path) -> frozenset[str]: one requirement per line; anything after "#" dropped, blank lines skipped, names normalized.
- prompt_deps() -> list[str]: loguru hint "enter package names, one per line (empty line or Ctrl-D to run)"; loop on input("package name (Enter to run): "), EOFError or empty line stops, each line split on whitespace; returns the names.
- site_packages() -> list[Path]: existing directories from site.getsitepackages().
- iter_metadata(roots: list[Path]) -> iterator of Path: iterative DFS per root; yields {dir}.dist-info/METADATA when that file exists; descends only real, non-symlink directories; unreadable directories log "skip {dir}: {exc}" and are skipped.
- is_target(line: str, deps: frozenset[str]) -> bool: True only for headers whose key part before the first colon is "requires-dist" (case-insensitive) and whose leading distribution name (regex: one alphanumeric, then alphanumerics, dots, underscores, hyphens) normalizes into deps.
- colorize(diff) -> str: unified-diff coloring: header lines starting ---, +++ or @@ in cyan ESC[36m, additions green ESC[32m, deletions red ESC[31m, each colored line closed with ESC[0m; lines rstripped of newlines and joined with newlines.
- process(meta: Path, deps, apply: bool) -> tuple[Path, str | None, str | None]: worker; reads METADATA utf-8 keeping line endings; filters target lines; unchanged returns (meta, None, None); changed builds difflib.unified_diff labeled a/{meta} and b/{meta}, colorizes it, and when apply also rewrites the file; OSError/UnicodeDecodeError returns (meta, None, str(exc)).
- run_once(deps, apply) -> int: no site-packages -> loguru error, 1; multiprocessing.Pool(4) imap_unordered over iter_metadata; print each diff as it arrives; loguru summary "{changed} file(s) affected, {errors} error(s) - {applied|dry run}"; 1 if any error else 0.
- build_parser() -> argparse.ArgumentParser; main(argv: list[str] | None = None) -> int.
CLI: positional dependency (nargs "*", help "one or more requirement names; if omitted, prompts interactively"); -f/--file type=Path action=append default=[] metavar PATH (requirement file, repeatable); -n/--dry-run store_false into dest apply.

## Behavior & Invariants
- Non-interactive run (names or files given): deps are the normalized argv names plus every -f file's names; unreadable file -> loguru error "cannot read {path}: {exc}", exit 1; no names at all -> parser.error("no dependencies found in the given arguments") (exit 2); then one run.
- Interactive run (nothing given): require site-packages (loguru error, exit 1); repeat: collect names, empty input logs "empty input - exiting loop" and stops, otherwise run once (interactive always applies); after the loop log "done", exit 0.
- Rewrites are utf-8 and preserve original line endings via a keepends round-trip.

## Constraints
Stdlib: argparse, difflib, functools.partial, pathlib, re, site; multiprocessing and loguru imported lazily inside functions (cheap startup on Android). Third-party: loguru only. Module constants RED/GREEN/CYAN/RESET (ANSI ESC[31m, ESC[32m, ESC[36m, ESC[0m), NAME_RE, SEP_RE. Shebang + from __future__ import annotations.

## Known Issues
- The parsed -n/--dry-run flag (dest apply) was never forwarded: both paths ran with apply=True, so dry-run never occurred. Correct behavior: pass args.apply to run_once; -n shows diffs without writing, the default applies changes.
"""

from __future__ import annotations
import argparse
import difflib
from functools import partial
from pathlib import Path
import re
import site
from typing import Generator, Iterator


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


def prompt_deps() -> list[str]:
    """Interactively collect package names until the user presses Enter."""

    from loguru import logger

    logger.info("enter package names, one per line (empty line or Ctrl-D to run)")
    names: list[str] = []
    while True:
        try:
            raw = input("package name (Enter to run): ").strip()
        except EOFError:
            break
        if not raw:
            break
        names.extend(part for part in raw.split() if part)
    return names


def site_packages() -> list[Path]:
    return [Path(p) for p in site.getsitepackages() if Path(p).is_dir()]


def iter_metadata(roots: list[Path]) -> Generator[Path, None, None]:
    """Yield every METADATA file under the given roots (iterative DFS)."""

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


def run_once(deps: frozenset[str], apply: bool) -> int:
    """Scan site-packages for one set of dependencies. Returns 1 on errors."""

    import multiprocessing as mp
    from loguru import logger

    roots = site_packages()
    if not roots:
        logger.error("no site-packages directories found")
        return 1

    worker = partial(process, deps=deps, apply=apply)
    changed = errors = 0

    with mp.Pool(4) as pool:
        for meta, diff, err in pool.imap_unordered(worker, iter_metadata(roots)):
            if err:
                errors += 1
                logger.error("{}: {}", meta, err)
            elif diff:
                changed += 1
                print(diff)

    mode = "applied" if apply else "dry run"
    logger.info("{} file(s) affected, {} error(s) — {}", changed, errors, mode)
    return 1 if errors else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "dependency", nargs="*", help="one or more requirement names; if omitted, prompts interactively"
    )
    parser.add_argument(
        "-f",
        "--file",
        type=Path,
        action="append",
        default=[],
        metavar="PATH",
        help="file with one requirement name per line ('#' comments allowed); may be given multiple times",
    )
    parser.add_argument(
        "-n",
        "--dry-run",
        action="store_false",
        dest="apply",
        help="show the diff without writing changes (default is to apply)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:

    from loguru import logger

    parser = build_parser()
    args = parser.parse_args(argv)

    # Non-interactive: names given on the command line, run once and exit.
    if args.dependency or args.file:
        deps: set[str] = {normalize(name) for name in args.dependency}
        for path in args.file:
            try:
                deps |= load_deps(path)
            except OSError as exc:
                logger.error("cannot read {}: {}", path, exc)
                return 1
        if not deps:
            parser.error("no dependencies found in the given arguments")
        return run_once(frozenset(deps), apply=True)

    # Interactive loop: collect, run, repeat until the user enters nothing.
    roots = site_packages()
    if not roots:
        logger.error("no site-packages directories found")
        return 1
    while True:
        names = prompt_deps()
        if not names:
            logger.info("empty input — exiting loop")
            break
        deps = frozenset(normalize(n) for n in names)
        logger.info("running for {} dep(s)", len(deps))
        run_once(deps, apply=True)
        # loop continues automatically; press Enter next time to exit
    logger.info("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
