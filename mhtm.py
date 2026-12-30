#!/data/data/com.termux/files/usr/bin/env python
"""
Minify HTML files in place using minify-html (default backend), with
support for additional backends, multiple multiprocessing pool
strategies, and recursive directory input.

Usage examples: python minify_html_cli.py # process CWD recursively
python minify_html_cli.py file.html dir/ # mix of files and dirs
python minify_html_cli.py -b minify-html # explicit backend python
minify_html_cli.py --pool-method starmap # explicit pool method

"""

from __future__ import annotations
import argparse
from collections.abc import Callable, Generator, Iterable
from fnmatch import fnmatchcase
from functools import partial
import multiprocessing as mp
import os
from pathlib import Path
import sys


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


def _minify_html_backend(data: str) -> str:
    import minify_html as mh

    return mh.minify(data)


BACKENDS: dict[str, Callable[[str], str]] = {"minify-html": _minify_html_backend}
DEFAULT_BACKEND: str = "minify-html"

POOL_METHODS: tuple[str, ...] = ("map", "starmap", "apply_async", "imap_unordered")
DEFAULT_POOL_METHOD: str = "imap_unordered"


def process_file(path: Path, backend: str) -> tuple[str, bool, str]:
    rel = str(path)
    minify_fn = BACKENDS[backend]
    try:
        data = path.read_text(encoding="utf-8")
    except OSError as e:
        return rel, False, f"read error: {e}"

    try:
        minified = minify_fn(data)
    except Exception as e:  # noqa: BLE001 - backend errors should not crash the pool
        return rel, False, f"minify error: {e}"

    if minified == data:
        return rel, False, ""

    try:
        path.write_text(minified, encoding="utf-8")
    except OSError as e:
        return rel, False, f"write error: {e}"

    return rel, True, ""


def iter_html_files(targets: Iterable[Path]) -> Generator[Path, None, None]:
    seen: set[Path] = set()
    for target in targets:
        try:
            target = target.resolve()
        except OSError:
            continue
        if target.is_file():
            if target.suffix.lower() in (".html", ".htm") and target not in seen:
                seen.add(target)
                yield target
        elif target.is_dir():
            for ext in ("*.html", "*.htm"):
                for p in rglob(target, ext):
                    if p.is_file() and p not in seen:
                        seen.add(p)
                        yield p


def run_pool(
    files: list[Path], backend: str, pool_method: str, processes: int
) -> Generator[tuple[str, bool, str], None, None]:
    with mp.Pool(processes=processes) as pool:
        if pool_method == "map":
            args_iter = ((f, backend) for f in files)

            results = pool.starmap(process_file, args_iter)
            yield from results

        elif pool_method == "starmap":
            args_iter = ((f, backend) for f in files)
            results = pool.starmap(process_file, args_iter)
            yield from results

        elif pool_method == "apply_async":
            async_results = [pool.apply_async(process_file, (f, backend)) for f in files]
            for ar in async_results:
                yield ar.get()

        elif pool_method == "imap_unordered":
            args_iter = ((f, backend) for f in files)
            yield from (
                pool.starmap_async(process_file, args_iter).get()
                if False
                else pool.imap_unordered(_starmap_adapter(backend), files)
            )

        else:  # pragma: no cover - guarded by argparse choices
            raise ValueError(f"unknown pool method: {pool_method}")


def _starmap_adapter(backend: str) -> Callable[[Path], tuple[str, bool, str]]:

    return partial(process_file, backend=backend)


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Minify HTML files in place using a pluggable backend.")
    ap.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="Files or directories to process. Defaults to the current directory, recursively.",
    )
    ap.add_argument(
        "-b",
        "--backend",
        choices=sorted(BACKENDS),
        default=DEFAULT_BACKEND,
        help=f"Minifier backend to use (default: {DEFAULT_BACKEND}).",
    )
    ap.add_argument(
        "--pool-method",
        choices=POOL_METHODS,
        default=DEFAULT_POOL_METHOD,
        help=f"multiprocessing.Pool dispatch strategy (default: {DEFAULT_POOL_METHOD}).",
    )
    ap.add_argument(
        "-j", "--jobs", type=int, default=mp.cpu_count(), help="Number of worker processes (default: CPU count)."
    )
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    targets: list[Path] = args.paths or [Path.cwd()]

    files = list(iter_html_files(targets))
    if not files:
        print("no HTML files found", file=sys.stderr)
        return 1

    changed_count = 0
    error_count = 0

    for rel, changed, err in run_pool(files, args.backend, args.pool_method, args.jobs):
        if err:
            error_count += 1
            print(f"{rel}: {err}", file=sys.stderr)
        elif changed:
            changed_count += 1
            print(f"{rel}: minified")

    print(f"\nDone: {changed_count}/{len(files)} file(s) minified, {error_count} error(s).")
    return 0 if error_count == 0 else 2


if __name__ == "__main__":
    mp.set_start_method("spawn", force=True)
    raise SystemExit(main())
