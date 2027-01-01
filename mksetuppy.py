#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a module that, when run as a script inside a project directory, reads that project's pyproject.toml, detects the build backend, and calls setuptools.setup() with arguments reconstructed from the backend's metadata.

## Goal

No command-line flags: the module acts on the current working directory, captured at import time as ROOT. It parses pyproject.toml (tomllib with a tomli fallback), dispatches on build-system.build-backend through a handler table, and emulates the backend so that legacy tooling can drive the project through setuptools. It is import-safe: setuptools is imported lazily inside handlers only.

## Interface

Constants: _RGLIB_SKIP_DIRS (heavy-directory skip table); ROOT = Path.cwd() at import time; HANDLERS mapping backend names to handlers: "flit.buildapi" and "flit_core.buildapi" to handle_flit; "flit_core.build_thyself" to handle_flit_thyself; "poetry.masonry.api" and "poetry.core.masonry.api" to handle_poetry; "setuptools.build_meta" and "setuptools.build_meta:__legacy__" to handle_setuptools.

Functions: raise_exception(error: OSError) -> None simply re-raises the error. auto_find_packages(module_name, subdirectory=ROOT) -> dict: when subdirectory/module_name is a directory, packages come from setuptools find_packages(where=str(subdirectory), include=(module_name, module_name + ".*")) and package_dir {"": str(subdirectory)} is included when subdirectory is not ROOT; when subdirectory/module_name.py is a file, py_modules [module_name]; otherwise RuntimeError "No package matching <name> found in <dir>". find_package_data(packages, package_dirs=None) -> dict: "" maps to ["*"] and each package maps to sorted, deduplicated "relpath/*" entries for every subdirectory of the package that lacks __init__.py (subdirectories containing __pycache__ or dotted path parts are skipped; package roots come from package_dirs or the package's dotted path under the base directory). get_pep621_metadata(data, allow_dynamic=()) -> dict | None: None when there is no [project] table; author names and emails joined with ", "; [project.scripts] to console_scripts, [project.gui-scripts] to gui_scripts, [project.entrypoints] groups copied (a console_scripts or gui_scripts group there raises ValueError "<group> is forbidden in [project.entrypoints]"); every key in allow_dynamic must appear exactly once, statically or in dynamic, else ValueError; returns name, version, description, author, author_email, classifiers, entry_points. handle_flit(data), handle_flit_thyself(data), handle_poetry(data), handle_setuptools(data) -> None; main() -> None.

main() behavior: a missing pyproject.toml raises FileNotFoundError "Could not find <path>"; a backend absent from HANDLERS raises NotImplementedError "Build backend <backend> is unknown"; otherwise the matching handler runs. The __main__ block exits with SystemExit(main()).

## Behavior & Invariants

- handle_flit: when [project] exists, PEP 621 metadata is used with version and description allowed as dynamic keys, and coexistence with [tool.flit.metadata] raises ValueError "[project] and [tool.flit.metadata] cannot be used together"; the module name comes from [tool.flit.module].name. On the legacy path, metadata comes from [tool.flit.metadata] (module, author, author-email, home-page, classifiers) plus [tool.flit.scripts] (console_scripts) and [tool.flit.entrypoints]. A missing version or description is resolved by importing the module with ROOT and ROOT/src prepended to sys.path: version from the module's __version__ and description from its __doc__ (whitespace-joined lines). Packages are auto-found in ROOT, falling back to ROOT/src on RuntimeError; package_data is computed; setup() receives the merged metadata.
- handle_flit_thyself: the backend-path directories are prepended to sys.path, the build backend module is imported, and setup() gets name, version and summary from module.metadata plus author, author_email, home_page and classifiers from module.metadata_dict.
- handle_poetry: authors are split with email.utils.parseaddr into names and addresses; when [tool.poetry.packages] is absent the canonical package name (lowercased, dashes and dots replaced by underscores) is auto-found in ROOT then ROOT/src; explicit package entries {include, from, format} skip sdist-only entries and map each found package to its from-directory in package_dir when from is not ROOT; a poetry exclude key raises NotImplementedError "Poetry's exclude option is not implemented"; scripts become console_scripts and plugins become additional entry-point groups; setup() receives name, version, description, author, author_email, homepage url, classifiers, entry_points and package arguments.
- handle_setuptools: when setup.py already exists it is executed as [sys.executable, setup.py, followed by this script's own argv tail] and its returncode is propagated via SystemExit; otherwise bare setup() runs.

## Constraints

Stdlib: collections, collections.abc, email.utils, fnmatch, importlib, os, pathlib, re, subprocess, sys, typing, plus tomllib with tomli as fallback. Third-party: setuptools (setup, find_packages) only. No argparse. Keep ROOT capture at import time, the lazy setuptools imports, and the backend dispatch table.
"""

from __future__ import annotations
from collections import defaultdict
from collections.abc import Callable
import email.utils
from fnmatch import fnmatchcase
import importlib
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import TYPE_CHECKING, Any, cast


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


try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib


ROOT = Path.cwd()


def raise_exception(error: OSError) -> None:
    raise error


def auto_find_packages(module_name: str, subdirectory: Path = ROOT) -> dict[str, Any]:

    from setuptools import find_packages

    package_path = subdirectory / module_name
    result: dict[str, Any] = {}
    if subdirectory != ROOT:
        result["package_dir"] = {"": str(subdirectory)}
    if package_path.is_dir():
        result["packages"] = find_packages(where=str(subdirectory), include=(module_name, f"{module_name}.*"))
    elif (subdirectory / f"{module_name}.py").is_file():
        result["py_modules"] = [module_name]
    else:
        msg = f"No package matching {module_name!r} found in {subdirectory}"
        raise RuntimeError(msg)
    return result


def find_package_data(packages: list[str], package_dirs: dict[str, str] | None = None) -> dict[str, list[str]]:

    package_dirs = package_dirs or {}
    result: defaultdict[str, list[str]] = defaultdict(list)
    result[""] = ["*"]
    for package in packages:
        package_root = package_dirs.get(package)
        if package_root is None:
            base_directory = package_dirs.get("", "")
            package_root = str(Path(base_directory) / Path(package.replace(".", "/")))
        package_path = Path(package_root)
        if not package_path.is_dir():
            continue
        for directory in rglob(package_path, "*"):
            if not directory.is_dir():
                continue
            relative_parts = directory.relative_to(package_path).parts
            if "__pycache__" in relative_parts or any(part.startswith(".") for part in relative_parts):
                continue
            if not (directory / "__init__.py").exists():
                relative_path = directory.relative_to(package_path)
                result[package].append(f"{relative_path}/*")
    return {package: sorted(set(paths)) for package, paths in result.items()}


def get_pep621_metadata(data: dict[str, Any], allow_dynamic: tuple[str, ...] = ()) -> dict[str, Any] | None:

    if "project" not in data:
        return None
    metadata = data["project"]
    authors: list[str] = []
    author_emails: list[str] = []
    for author in metadata.get("authors", []):
        if "name" in author:
            authors.append(author["name"])
        if "email" in author:
            author_emails.append(author["email"])
    entry_points: defaultdict[str, list[str]] = defaultdict(list)
    for name, target in metadata.get("scripts", {}).items():
        entry_points["console_scripts"].append(f"{name} = {target}")
    for name, target in metadata.get("gui-scripts", {}).items():
        entry_points["gui_scripts"].append(f"{name} = {target}")
    for group_name, group_content in metadata.get("entrypoints", {}).items():
        if group_name in {"console_scripts", "gui_scripts"}:
            msg = f"{group_name} is forbidden in [project.entrypoints]"
            raise ValueError(msg)
        for name, target in group_content.items():
            entry_points[group_name].append(f"{name} = {target}")
    for key in allow_dynamic:
        is_static = key in metadata
        is_dynamic = key in metadata.get("dynamic", [])
        if is_static and is_dynamic:
            msg = f"Key {key!r} is declared both statically and dynamically"
            raise ValueError(msg)
        if not is_static and not is_dynamic:
            msg = f"Key {key!r} must be declared either statically or dynamically"
            raise ValueError(msg)
    return {
        "name": metadata["name"],
        "version": metadata.get("version"),
        "description": metadata.get("description"),
        "author": ", ".join(authors),
        "author_email": ", ".join(author_emails),
        "classifiers": metadata.get("classifiers", []),
        "entry_points": dict(entry_points),
    }


def handle_flit(data: dict[str, Any]) -> None:

    from setuptools import setup

    setup_metadata = get_pep621_metadata(data, allow_dynamic=("version", "description"))
    module_name: str | None = None
    if setup_metadata is not None:
        flit_metadata = data.get("tool", {}).get("flit", {}).get("metadata")
        if flit_metadata is not None:
            msg = "[project] and [tool.flit.metadata] cannot be used together"
            raise ValueError(msg)
        module_name = data.get("tool", {}).get("flit", {}).get("module", {}).get("name")
    else:
        flit_data = data["tool"]["flit"]
        metadata = flit_data["metadata"]
        entry_points: defaultdict[str, list[str]] = defaultdict(list)
        for name, target in flit_data.get("scripts", {}).items():
            entry_points["console_scripts"].append(f"{name} = {target}")
        for group_name, group_content in flit_data.get("entrypoints", {}).items():
            for name, target in group_content.items():
                entry_points[group_name].append(f"{name} = {target}")
        setup_metadata: dict[str, Any] = {
            "name": metadata["module"],
            "version": None,
            "description": None,
            "author": metadata.get("author"),
            "author_email": metadata.get("author-email"),
            "url": metadata.get("home-page"),
            "classifiers": metadata.get("classifiers", []),
            "entry_points": dict(entry_points),
        }
    module_name = module_name or setup_metadata["name"]
    assert module_name is not None  # required to import the package
    if setup_metadata["version"] is None or setup_metadata["description"] is None:
        sys.path.insert(0, str(ROOT))
        sys.path.insert(1, str(ROOT / "src"))
        module = importlib.import_module(module_name.replace("/", "."))
        if setup_metadata["version"] is None:
            setup_metadata["version"] = module.__version__
        if setup_metadata["description"] is None:
            assert module.__doc__ is not None
            setup_metadata["description"] = " ".join(module.__doc__.strip().splitlines())
    try:
        package_args = auto_find_packages(module_name)
    except RuntimeError:
        package_args = auto_find_packages(module_name, ROOT / "src")
    setup_metadata.update(package_args)
    setup_metadata["package_data"] = find_package_data(
        cast("list[str]", setup_metadata.get("packages", [])),
        cast("dict[str, str]", setup_metadata.get("package_dir", {})),
    )
    setup(**setup_metadata)


def handle_flit_thyself(data: dict[str, Any]) -> None:

    from setuptools import setup

    build_system = data["build-system"]
    backend_path = build_system["backend-path"]
    if isinstance(backend_path, str):
        backend_path = [backend_path]
    sys.path = [str(ROOT / path) for path in backend_path] + sys.path
    backend_name = build_system["build-backend"]
    module = importlib.import_module(backend_name)
    metadata = module.metadata_dict
    package_name = backend_name.split(".")[0]
    package_args = auto_find_packages(package_name)
    setup(
        name=module.metadata.name,
        version=module.metadata.version,
        description=module.metadata.summary,
        author=metadata["author"],
        author_email=metadata["author_email"],
        url=metadata.get("home_page"),
        classifiers=metadata.get("classifiers", []),
        **package_args,
    )


def handle_poetry(data: dict[str, Any]) -> None:

    from setuptools import find_packages, setup

    metadata = data["tool"]["poetry"]
    authors: list[str] = []
    author_emails: list[str] = []
    for author in metadata.get("authors", []):
        name, address = email.utils.parseaddr(author)
        authors.append(name)
        author_emails.append(address)
    if "packages" not in metadata:
        canonical_name = re.sub(r"[-.]", "_", metadata["name"].lower())
        try:
            package_args = auto_find_packages(canonical_name)
        except RuntimeError:
            package_args = auto_find_packages(canonical_name, ROOT / "src")
    else:
        package_args = {"packages": [], "package_dir": {}}
        for package in metadata["packages"]:
            if package.get("format", "") == "sdist":
                continue
            include = package["include"]
            subdirectory = ROOT / package.get("from", ".")
            packages = find_packages(where=str(subdirectory), include=(include, f"{include}.*"))
            package_args["packages"].extend(packages)
            if subdirectory != ROOT:
                for package_name in packages:
                    package_args["package_dir"][package_name] = str(subdirectory / package_name.replace(".", "/"))
    package_args["package_data"] = find_package_data(
        cast("list[str]", package_args.get("packages", [])), cast("dict[str, str]", package_args.get("package_dir", {}))
    )
    if metadata.get("exclude"):
        msg = "Poetry's exclude option is not implemented"
        raise NotImplementedError(msg)
    entry_points: defaultdict[str, list[str]] = defaultdict(list)
    for name, target in metadata.get("scripts", {}).items():
        entry_points["console_scripts"].append(f"{name} = {target}")
    for group_name, group_content in metadata.get("plugins", {}).items():
        for name, target in group_content.items():
            entry_points[group_name].append(f"{name} = {target}")
    setup(
        name=metadata["name"],
        version=metadata["version"],
        description=metadata["description"],
        author=", ".join(authors),
        author_email=", ".join(author_emails),
        url=metadata.get("homepage"),
        classifiers=metadata.get("classifiers", []),
        entry_points=dict(entry_points),
        **package_args,
    )


def handle_setuptools(data: dict[str, Any]) -> None:

    from setuptools import setup

    setup_py = ROOT / "setup.py"
    if setup_py.exists():
        result = subprocess.run([sys.executable, str(setup_py), *sys.argv[1:]], check=False)
        if result.returncode:
            raise SystemExit(result.returncode)
        return
    setup()


HANDLERS: dict[str, Callable[[dict[str, Any]], None]] = {
    "flit.buildapi": handle_flit,
    "flit_core.buildapi": handle_flit,
    "flit_core.build_thyself": handle_flit_thyself,
    "poetry.masonry.api": handle_poetry,
    "poetry.core.masonry.api": handle_poetry,
    "setuptools.build_meta": handle_setuptools,
    "setuptools.build_meta:__legacy__": handle_setuptools,
}


def main() -> None:
    pyproject_path = ROOT / "pyproject.toml"
    if not pyproject_path.exists():
        msg = f"Could not find {pyproject_path}"
        raise FileNotFoundError(msg)
    with pyproject_path.open("rb") as file:
        data = tomllib.load(file)
    backend = data["build-system"]["build-backend"]
    try:
        handler = HANDLERS[backend]
    except KeyError as error:
        msg = f"Build backend {backend!r} is unknown"
        raise NotImplementedError(msg) from error
    handler(data)


if __name__ == "__main__":
    raise SystemExit(main())
