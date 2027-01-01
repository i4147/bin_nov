#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement build_setup.py, a Termux tool that generates a ready-to-run setup.py for an existing package folder.

## Goal
Given a package folder and optional version, locate the importable package inside it, scrape metadata dunder values from its __init__.py, and write a setuptools setup.py next to the package that reads a README for the long description.

## Interface
- DEFAULT_VERSION: str = "1.4.7".
- resolve_package(target: Path) -> tuple[str | None, Path | None, Path | None]: when target itself has __init__.py return (target.name, target, target.parent); else the first subdirectory in sorted order containing __init__.py returns (entry.name, entry, target); else the first .py file in sorted order other than setup.py returns (stem, file, target); otherwise three Nones.
- scrape_metadata(pkg_dir: Path, version: str) -> dict[str, str]: keys version, author, author_email, url, license; version defaults to the argument, the rest to empty strings; when __init__.py exists it is read UTF-8 with errors ignored and regex captures of __version__, __author__, __email__, __url__, __license__ (single or double quoted) override the defaults, with __email__ feeding author_email.
- build_setup_py(pkg_name: str, meta: dict[str, str], out_dir: Path) -> str: returns the generated setup.py source text.
- main() -> None; entry raise SystemExit(main()).

CLI (manual sys.argv, no argparse): build_setup.py <package_folder> [version]. No arguments: a usage line on stderr, exit 1. Target is expanduser().resolve(); not a directory: "Error: {target} is not a directory", exit 1. No package found: "Error: no importable package found at {target}", exit 1.

## Behavior & Invariants
- setup.py is written into the discovered package's output directory via dh.atomic_write (temp file plus atomic rename, UTF-8). An existing setup.py produces "Warning: {path} already exists, overwriting." on stderr before the write. Success prints "Wrote {setup_py} (package={name!r}, version={version!r})".
- Generated file: docstring "Auto-generated setup.py."; imports os, pathlib.Path, and setuptools setup plus find_packages; HERE set to the file's parent with os.chdir(HERE); a setup() call with name and description both the package name, the meta version, long_description as a Python expression that reads the first existing of README.md, README.rst, README.txt, README (empty string when none, decided at generation time), long_description_content_type text/markdown, author, author_email, url, license from meta, packages=find_packages(exclude=("tests", "tests.*")), include_package_data=True, python_requires ">=3.7", an empty install_requires list, and classifiers for Python 3, MIT license, OS Independent. All injected values are embedded with repr quoting.

## Constraints
 Stdlib: pathlib, re, sys, typing. External: dh.atomic_write only.
"""

from __future__ import annotations
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING

from dh import atomic_write


DEFAULT_VERSION: str = "1.4.7"


def resolve_package(target: Path) -> tuple[str | None, Path | None, Path | None]:
    if (target / "__init__.py").is_file():
        return target.name, target, target.parent
    for entry in sorted(target.iterdir()):
        if entry.is_dir() and (entry / "__init__.py").is_file():
            return entry.name, entry, target
    for entry in sorted(target.iterdir()):
        if entry.is_file() and entry.suffix == ".py" and entry.name != "setup.py":
            return entry.stem, entry, target
    return None, None, None


def scrape_metadata(pkg_dir: Path, version: str) -> dict[str, str]:

    meta: dict[str, str] = {"version": version, "author": "", "author_email": "", "url": "", "license": ""}
    init: Path = pkg_dir / "__init__.py"
    if init.is_file():
        text: str = init.read_text(encoding="utf-8", errors="ignore")
        patterns: dict[str, str] = {
            "version": r"__version__\s*=\s*['\"]([^'\"]+)['\"]",
            "author": r"__author__\s*=\s*['\"]([^'\"]+)['\"]",
            "author_email": r"__email__\s*=\s*['\"]([^'\"]+)['\"]",
            "url": r"__url__\s*=\s*['\"]([^'\"]+)['\"]",
            "license": r"__license__\s*=\s*['\"]([^'\"]+)['\"]",
        }
        for key, pattern in patterns.items():
            match = re.search(pattern, text)
            if match:
                meta[key] = match.group(1)
    return meta


def build_setup_py(pkg_name: str, meta: dict[str, str], out_dir: Path) -> str:
    readme_expr: str = "''"
    for readme in ("README.md", "README.rst", "README.txt", "README"):
        if (out_dir / readme).is_file():
            readme_expr = f"Path({readme!r}).read_text(encoding='utf-8') if Path({readme!r}).is_file() else ''"
            break
    lines: list[str] = [
        '"""Auto-generated setup.py."""',
        "import os",
        "from pathlib import Path",
        "from setuptools import setup, find_packages",
        "",
        "HERE = Path(__file__).resolve().parent",
        "os.chdir(HERE)",
        "",
        "setup(",
        f"    name={pkg_name!r},",
        f"    version={meta['version']!r},",
        f"    description={pkg_name!r},",
        f"    long_description={readme_expr},",
        "    long_description_content_type='text/markdown',",
        f"    author={meta['author']!r},",
        f"    author_email={meta['author_email']!r},",
        f"    url={meta['url']!r},",
        f"    license={meta['license']!r},",
        "    packages=find_packages(exclude=('tests', 'tests.*')),",
        "    include_package_data=True,",
        "    python_requires='>=3.7',",
        "    install_requires=[",
        "    ],",
        "    classifiers=[",
        "        'Programming Language :: Python :: 3',",
        "        'License :: OSI Approved :: MIT License',",
        "        'Operating System :: OS Independent',",
        "    ],",
        ")",
        "",
    ]
    return "\n".join(lines)


def main() -> None:

    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <package_folder> [version]", file=sys.stderr)
        sys.exit(1)
    target: Path = Path(sys.argv[1]).expanduser().resolve()
    version: str = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_VERSION
    if not target.is_dir():
        print(f"Error: {target} is not a directory", file=sys.stderr)
        sys.exit(1)
    pkg_name, pkg_dir, out_dir = resolve_package(target)
    if pkg_name is None or pkg_dir is None or out_dir is None:
        print(f"Error: no importable package found at {target}", file=sys.stderr)
        sys.exit(1)
    meta: dict[str, str] = scrape_metadata(pkg_dir, version)
    setup_py: Path = out_dir / "setup.py"
    if setup_py.exists():
        print(f"Warning: {setup_py} already exists, overwriting.", file=sys.stderr)
    atomic_write(setup_py, build_setup_py(pkg_name, meta, out_dir), encoding="utf-8")
    print(f"Wrote {setup_py} (package={pkg_name!r}, version={meta['version']!r})")


if __name__ == "__main__":
    raise SystemExit(main())
