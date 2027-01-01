#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a PyPI classifier that sorts a newline-separated package list into pure-Python, native-extension, and not-found buckets using parallel JSON API queries.

## Interface
Constants:
- POOL_WORKERS = 8; POOL_METHODS = ("map", "starmap", "imap_unordered", "apply_async").
- PYPI_URL = "https://pypi.org/pypi/{name}/json" (formatted with the package name).
- REQUEST_TIMEOUT = 10 (seconds).
- NATIVE_MARKERS = (".so", ".pyd", ".dll", "win_amd64", "manylinux", "macosx") — substring tests against lowercased release filenames.
- PURE_OUTPUT = Path("pure_python.txt"); NATIVE_OUTPUT = Path("native_extensions.txt"); MISSING_OUTPUT = Path("not_found.txt").
- PackageResult type alias: a (name, verdict) tuple with verdict "pure", "native", or "not_found".

Functions:
- has_native_wheels(info: dict[str, Any]) -> bool: inspects the "urls" list; a non-list returns False; each dict entry's lowercased "filename" containing any marker means native.
- check_package(name: str) -> PackageResult.
- _check_package_tuple(item) -> PackageResult: applies check_package to item[0].
- _run_pool(packages: Sequence[str], method: str) -> list[PackageResult].
- load_packages(path: Path) -> list[str]: stripped non-empty lines read as UTF-8; on OSError it logs an error and returns an empty list.
- write_lines(path: Path, lines: Sequence[str]) -> None: newline-joined with NO trailing newline; on OSError it logs an error.
- parse_args() -> argparse.Namespace; main() -> int.

CLI (description from the module docstring): positional package_list (path to a one-package-per-line file); --pool-method (choices POOL_METHODS, default "map"; multiprocessing Pool dispatch method).

## Behavior & Invariants
- check_package: GET with the 10-second timeout; any non-200 status or a non-dict JSON body means "not_found"; a native marker in any release filename means "native"; otherwise "pure". ANY exception is caught, logged at debug level together with the package name, and yields "not_found".
- _run_pool builds a multiprocessing.pool.Pool with exactly 8 processes and supports all four dispatch methods with equivalent results; an unknown method raises ValueError.
- main: a missing input file logs "Package list not found: <path>" (error level) and returns 1; an empty package list logs the warning "No packages to check." and returns 0. Results are bucketed into sets, each output file receives its sorted names, and the summary logs "Done!", "Pure Python: <n>", "Native-required: <n>", "Not found: <n>"; returns 0.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: argparse, collections.abc (Sequence), pathlib, typing (Any, Final, TypeAlias); multiprocessing.pool imported lazily. Third-party, imported lazily inside functions: requests (get with timeout; response attributes status_code and json()) and loguru (logger.debug, logger.error, logger.warning, logger.info).
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final, TypeAlias


POOL_WORKERS: Final[int] = 8
POOL_METHODS: Final[tuple[str, ...]] = ("map", "starmap", "imap_unordered", "apply_async")

PYPI_URL: Final[str] = "https://pypi.org/pypi/{name}/json"
REQUEST_TIMEOUT: Final[int] = 10

NATIVE_MARKERS: Final[tuple[str, ...]] = (".so", ".pyd", ".dll", "win_amd64", "manylinux", "macosx")

PURE_OUTPUT: Final[Path] = Path("pure_python.txt")
NATIVE_OUTPUT: Final[Path] = Path("native_extensions.txt")
MISSING_OUTPUT: Final[Path] = Path("not_found.txt")

PackageResult: TypeAlias = tuple[str, str]  # (name, "pure" | "native" | "not_found")


def has_native_wheels(info: dict[str, Any]) -> bool:
    urls = info.get("urls", [])
    if not isinstance(urls, list):
        return False

    for entry in urls:
        if not isinstance(entry, dict):
            continue
        filename = str(entry.get("filename", "")).lower()
        if any(marker in filename for marker in NATIVE_MARKERS):
            return True
    return False


def check_package(name: str) -> PackageResult:
    from loguru import logger
    import requests

    url = PYPI_URL.format(name=name)
    try:
        resp = requests.get(url, timeout=REQUEST_TIMEOUT)
        if resp.status_code != 200:
            return name, "not_found"
        info = resp.json()
        if not isinstance(info, dict):
            return name, "not_found"
        if has_native_wheels(info):
            return name, "native"
        return name, "pure"
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"Error querying {name}: {exc}")
        return name, "not_found"


def _check_package_tuple(item: tuple[str]) -> PackageResult:
    return check_package(item[0])


def _run_pool(packages: Sequence[str], method: str) -> list[PackageResult]:
    from multiprocessing.pool import AsyncResult, Pool

    with Pool(processes=POOL_WORKERS) as pool:
        if method == "map":
            return pool.map(_check_package_tuple, [(pkg,) for pkg in packages])

        if method == "starmap":
            return pool.starmap(check_package, [(pkg,) for pkg in packages])

        if method == "imap_unordered":
            return list(pool.imap_unordered(_check_package_tuple, [(pkg,) for pkg in packages]))

        if method == "apply_async":
            async_results: list[AsyncResult[PackageResult]] = [
                pool.apply_async(check_package, (pkg,)) for pkg in packages
            ]
            return [result.get() for result in async_results]

    raise ValueError(f"Unsupported pool method: {method}")


def load_packages(path: Path) -> list[str]:
    from loguru import logger

    try:
        return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except OSError as exc:
        logger.error(f"Error reading {path}: {exc}")
        return []


def write_lines(path: Path, lines: Sequence[str]) -> None:
    from loguru import logger

    try:
        path.write_text("\n".join(lines), encoding="utf-8")
    except OSError as exc:
        logger.error(f"Error writing {path}: {exc}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package_list", help="Path to a file with one package per line.")
    parser.add_argument(
        "--pool-method",
        choices=POOL_METHODS,
        default="map",
        help="Multiprocessing pool method to use for PyPI queries.",
    )
    return parser.parse_args()


def main() -> int:
    from loguru import logger

    args: argparse.Namespace = parse_args()
    pool_method: str = args.pool_method
    infile: Path = Path(args.package_list)

    if not infile.exists():
        logger.error(f"Package list not found: {infile}")
        return 1

    packages = load_packages(infile)
    if not packages:
        logger.warning("No packages to check.")
        return 0

    pure: set[str] = set()
    native: set[str] = set()
    missing: set[str] = set()

    for pkg, result in _run_pool(packages, pool_method):
        if result == "pure":
            pure.add(pkg)
        elif result == "native":
            native.add(pkg)
        else:
            missing.add(pkg)

    write_lines(PURE_OUTPUT, sorted(pure))
    write_lines(NATIVE_OUTPUT, sorted(native))
    write_lines(MISSING_OUTPUT, sorted(missing))

    logger.info("Done!")
    logger.info(f"Pure Python: {len(pure)}")
    logger.info(f"Native-required: {len(native)}")
    logger.info(f"Not found: {len(missing)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
