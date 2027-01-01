#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement pydevkit.py, a stdlib-only Termux CLI that scaffolds Python projects and scripts, generates setup.py from pyproject.toml, directories, or wheels, converts Cargo.lock to Cargo.toml, and bootstraps dev environments.

## Goal

Single-file Termux CLI (shebang runs the Termux python) merging legacy helper scripts into subcommands: init (scaffold), make-setup (setup.py from pyproject, dir, or wheel), cargo-toml (Cargo.lock to Cargo.toml), dev (dev environment), new-script (script template). Pure stdlib; TOML via tomllib (Python 3.11+) with tomli fallback, and when neither exists the TOML paths fail with a clear message while cargo-toml (regex-based) and new-script still work. Plain print() output: progress to stdout, errors to stderr prefixed "error: ". Every command function returns an int consumed by main().

## Interface

Module-level:
- _RGLIB_SKIP_DIRS and rglob(root, pattern="*", skip_dirs=None) -> list[Path]: skip set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); scandir-based recursive fnmatch walk; symlinked entries and skip-list dirs skipped; slashed patterns delegate to Path.rglob; OSError per directory swallowed.
- die(msg: str, code: int = 1) -> NoReturn: prints "error: {msg}" to stderr and raises SystemExit(code). info(msg: str) -> None: prints to stdout.
- read_text(path: Path) -> str | None: UTF-8, None on OSError. write_text(path: Path, content: str, *, force: bool = False) -> bool: refuses existing without force (info "warning: {path} exists; use --force to overwrite."), else creates parents and writes plainly with the newline parameter set to a single LF character.
- load_toml(path: Path) -> dict[str, Any]: dies "TOML support requires Python >=3.11 or the 'tomli' package.", "file not found: {path}", or "invalid TOML in {path}: {exc}".
- py_repr(value: Any) -> str: pprint.pformat(value, indent=4, width=88, sort_dicts=False); public helper, unused internally.
- module_from_name(name: str) -> str: dashes and dots become underscores, lowercased. load_user_info() -> dict[str, str]: ~/.myinfo JSON object preferred, else key = value lines with # comments and blanks skipped; keys name, email, github_username; empty dict when missing.
- Author dataclass(name=None, email=None) with to_string() ("name <email>" when both set, else whichever, else ""). ProjectMeta dataclass fields and defaults: name="", version="0.0.0", description="", readme_content="", readme_content_type="text/plain", readme_file=None, requires_python="", license_text="", license_file=None, authors/maintainers/keywords/classifiers lists, urls/scripts/gui_scripts dicts, entry_points dict of dicts, dependencies list, optional_dependencies dict of lists, build_backend="", build_requires list, tool dict.
- parse_cargo_lock(text: str) -> dict with version (int, default 3) and packages; _parse_lock_pkg_v2(chunk) and _parse_lock_pkg_v1(chunk) -> dict | None; render_cargo_toml(packages, *, root_name=None, root_version="0.1.0") -> str.
- extract_pep621_meta(pyproject, root) -> ProjectMeta (raises ValueError "[project] must be a table" on a non-dict) and extract_poetry_meta(pyproject, root) -> ProjectMeta (raises ValueError "[tool.poetry] missing or malformed").
- parse_setup_cfg(path) -> ConfigParser (interpolation disabled, "=" the only delimiter); ValueError on configparser errors; a missing file yields an empty parser.
- render_package_finder(package_name: str | None) -> str; render_setup_py_simple(meta, root) -> str; render_setup_py_detailed(meta, root, *, cfg=None, with_cfg=False) -> str; render_setup_py_runtime(meta) -> str; _detect_ext_backend(meta) -> str; detect_entry_points(project_dir, package_name) -> list[dict[str, str]]; parse_requirements(project_dir) -> list[str]; render_setup_py_for_dir(project_dir, package_name) -> str; _read_wheel_metadata(root) -> dict (RuntimeError "no .dist-info directory found"); _read_wheel_entry_points(root) -> dict[str, list[str]]; _find_extensions(root) -> list[str]; render_setup_py_from_wheel(meta, ext_modules, entry_points) -> str.
- scaffold_setuptools_src(args: argparse.Namespace, target: Path), scaffold_hatchling_typer(args, target), scaffold_setuptools_cfg(args, target) -> None (they take the namespace, not a config object).
- cmd_init(args) -> int; cmd_make_setup(args) -> int; cmd_cargo_toml(args) -> int; cmd_dev(args) -> int; cmd_new_script(args) -> int.
- build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int.

CLI contract: prog "pydevkit", RawDescriptionHelpFormatter, epilog mapping legacy scripts (create_cargo_toml.py to cargo-toml; create_setuppy, generate_setuppy, new2old, mksetuppy to make-setup style variants; mk_setup and mksetup to make-setup --from dir/wheel; init_project, initproj, pyproj2 to init styles; pnew to new-script; py_dev to dev). Subparsers dest command, required:
- init: name positional; --style choices setuptools-src, hatchling-typer, setuptools-cfg, default setuptools-src; --version default "0.1.0" (plain option, not a version action); --description default ""; --author, --email, --url default None; --requires-python default ">=3.11"; --simple-cli store_true; --force store_true.
- make-setup: --from {pyproject, dir, wheel} dest source default pyproject; path positional nargs "?" default "."; --style choices simple, detailed, runtime, default detailed; --with-cfg store_true; --package default None; --output-dir default None; --force store_true; --preview store_true.
- cargo-toml: -i/--input default "Cargo.lock"; -o/--output default "Cargo.toml"; --root-name default None; --root-version default "0.1.0"; --preview store_true.
- dev: path positional nargs "?" default "."; --install-hooks store_true.
- new-script: path positional required; --force store_true.
Exit codes: 0 success; 1 die() or refused overwrite; argparse usage errors exit 2.

## Behavior & Invariants

- main dispatches to args.func and returns its int; SystemExit passes through; FileNotFoundError, FileExistsError, ValueError, KeyError, RuntimeError and OSError raised in command code become die(str(exc)) (stderr message, exit 1).
- PEP 621 extraction: readme as dict (content-type honored; file or text) or string (suffix mapping: markdown family text/markdown, .rst text/x-rst, else text/plain; content best-effort, empty on failure); license as text, file (read when text absent), or plain string; authors and maintainers from dicts or "Name <email>" strings; scripts, gui-scripts, entry-points groups, dependencies, optional-dependencies, keywords, classifiers, urls, requires-python, build-backend and build requires captured; the tool table retained. Poetry extraction: the python dependency key becomes requires_python and is dropped; string specs append the constraint (bare name for "*"); dict specs yield name[extras]version skipping "*"; build_backend "poetry.core.masonry.api" with build_requires ["poetry-core"]; homepage maps to urls Homepage.
- make-setup --from pyproject: path resolved, used directly when a file, else pyproject.toml appended; missing dies "pyproject.toml not found at {path}"; metadata from [project] else [tool.poetry] else die "pyproject.toml has neither [project] nor [tool.poetry]". Style simple: docstring noting the original backend and "Generated by pydevkit.py.", a read_text helper, a finder probing {package}/ then src/{package}/ (find_packages with include filters) else empty packages, setup() kwargs only when non-empty (name, version, description, joined author names and emails, long_description from file or inline content with type, license, python_requires, keywords, classifiers, project_urls, install_requires, extras_require, merged entry_points, packages and package_dir). Style detailed: backend detection (setuptools when tool.setuptools.ext-modules exists; else scikit-build, meson, cmake by lowercase substring over backend plus requires; else none), header with ROOT, read_text, long_description, an ext_modules list of Extension(name, sources) for setuptools, kwargs with maintainers, license or license_files, url from the first urls value, include_package_data=True, find_packages where from setup.cfg [options.packages.find] with --with-cfg. Style runtime: a static shim loading pyproject.toml and dispatching to setuptools (both variants), flit (flit_core.buildapi, flit.buildapi), poetry (poetry.core.masonry.api, poetry.masonry.api); unknown backend prints "Unsupported build backend: {backend}" to stderr and returns 1. Written to root/setup.py via write_text(force); refusal returns 1; success prints "Created {out}". --preview has no effect in this branch.
- make-setup --from dir: target must be a directory; package is --package or the dir name with dashes replaced. Entry points: package __main__.py gives script {package} with function main; package cli.py gives main when it defines def main( or imports click, cli when it defines def cli(, else main, with script {package}-cli when __main__.py exists, else {package}; root-level files only as fallback. Requirements from the first of requirements.txt, requirements.in, Pipfile (blank, #, leading-dash lines skipped; Pipfile contributes names left of =). README.md enables a long_description block. Fixed placeholders: author Your Name, version 0.1.0, python_requires >=3.6, three standard classifiers. --preview prints content after the file is created.
- make-setup --from wheel: target must be an existing .whl file; extract to mkdtemp(prefix="pydevkit-wheel-"); metadata from the single *.dist-info/METADATA via email.parser.Parser (name, version, summary, Requires-Dist list), its RuntimeError becoming die(); entry_points.txt parsed section-wise; extensions are .so/.pyd/.dll files as dotted module paths; output dir defaults to output/{meta name} under cwd; existing output without force dies; copytree with dirs_exist_ok, then write setup.py and a minimal setuptools build-system pyproject.toml. Reports "Generated setup.py for {name} in {out_dir}" plus "binary extensions detected" versus "pure Python package".
- cargo-toml: missing input dies "{src} not found"; zero packages dies "no packages found in lock file"; prints "Parsing {src}..." and "Found N packages (lock file vM)". Parsing: lock version from a top-level version = N line (default 3); split on [[package]] boundaries; v2 chunks collect name, version, source and the quoted dependency strings of a possibly multi-line dependencies list; v1 chunks collect "name version" pairs; chunks without name or version are skipped. Rendering: [package] with name from root_name, else the first package, else "generated-project"; version root_version; edition 2021; [dependencies]: when the first package declares deps, sorted deps resolve to locked versions or {dep} = "*" with a trailing comment that the version was not found in the lock file, else every package except the first as name = "version". The output is overwritten unconditionally (no force check); --preview prints "Preview:", a dashed separator, and the rendered text after writing.
- init: target = Path(name); existing without --force dies "directory '{target}' already exists (use --force)"; created with parents; unknown style dies "unknown style: {style}". setuptools-src: pyproject template (setuptools>=68 build-system; [project] name/version/one-entry authors with optional email/requires-python/empty dependencies; optional description line; optional Homepage urls; optional [project.scripts] {name} = {module}:main; packages.find where ["src"]), README "# {name}", short .gitignore, empty LICENSE, src/{module}/__init__.py with __version__, optional __main__.py (greeting main returning 0 behind a __main__ guard), tests package with a version-assert test. hatchling-typer: hatchling template (dynamic version from src/{module}/__init__.py, typer plus rich deps, dev extras, scripts {name} and {name}-admin to cli:app/admin:app, black config), README with usage, cli.py (typer hello and version commands with rich printing, commands carrying docstrings), admin.py (a setup command), a CliRunner hello test. setuptools-cfg: one-line setuptools shim setup.py, setup.cfg (metadata name/version plus optional author, author_email, url; options py_modules {name} and python_requires >=3.11; console_scripts {name} = {name}:main), minimal pyproject (setuptools>=69 plus [project.scripts]), README, top-level {name}.py whose main prints a greeting and whose __main__ calls main() directly. Success prints "Project '{name}' initialized in {target}".
- dev: create the dir when missing ("Created project directory: {path}"); banner lines around "Python Development Environment Setup"; layout src, tests (with __init__.py and conftest.py), docs, scripts, .github/workflows (with ci.yml), __init__.py in file-less dirs. pyproject from the dev template (setuptools build-system, src discovery, dev extras with pyright, debugpy, pynvim, ruff/black/isort/mypy/pytest config) only when absent; requirements.txt touched; requirements-dev.txt always from DEV_PACKAGES (ruff, black, isort, mypy, pytest, pytest-cov, pre-commit); extended .gitignore only when absent. --install-hooks writes the pinned pre-commit config (pre-commit-hooks v4.5.0, ruff v0.3.7, black 24.2.0, isort 5.13.2) and runs pre-commit install with check=True; any Exception becomes a warning line, never fatal. Closes with "Setup complete. Next steps:" (cd, venv activation, editable dev install).
- new-script: refuse existing without force ("{target} exists (use --force)"); write the script template (python3 shebang, process_file stub, collect_files rglobbing *.py from the cwd when no args else expanding files and dirs, main returns 0); chmod adds execute bits (mode bitwise-or 0o111); print "{target.name} created.".

## Constraints

- Shebang and from __future__ import annotations required. Stdlib-only: argparse, configparser, dataclasses, email.parser, fnmatch, importlib, json, os, pathlib, pprint, re, shutil, subprocess, sys, tempfile, textwrap, typing (Any, Iterable, Sequence); zipfile imported lazily inside make-setup; tomllib with tomli fallback and graceful degradation.
- No third-party runtime dependencies: no rich, no loguru, no dh; writes are plain (not atomic) and always create parent directories.
- Keep the scandir walk with the skip table, wheel extraction through a temp dir, and template constants as module-level strings rendered with str.format.

## Known Issues

- The original uses textwrap.dedent at import time (dev gitignore, pre-commit config, runtime shim, parser epilog) without importing textwrap, crashing with a NameError on import. The fixed implementation imports textwrap.
- In --from wheel the temp extraction directory was never removed and extraction ran outside the guarded block, leaking temp dirs. Correct behavior: do all wheel work inside try/finally and always remove the temp dir recursively, ignoring errors.
- render_setup_py_detailed embedded README_FILE = ROOT / None when no readme file existed, making the generated setup.py raise TypeError at import. Correct behavior: use an empty-string repr when readme_file is absent and derive long_description from the readme file only when present, else from inline readme content.
- --preview is a no-op for make-setup --from pyproject (only --from dir prints). Keep accepting the flag and document that it affects only the dir source.

## Spec Gaps

- Templates are specified structurally (sections, keys, ordering, placeholders); byte-identical template text is not required as long as generated files parse and carry every listed element.
"""

from __future__ import annotations
import argparse
import configparser
from dataclasses import dataclass, field
from email.parser import Parser
from fnmatch import fnmatchcase
import importlib
import json
import os
from pathlib import Path
import pprint
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from typing import Any, Iterable, Sequence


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
    import tomllib  # type: ignore[import]
except ModuleNotFoundError:  # pragma: no cover
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ModuleNotFoundError:
        tomllib = None  # type: ignore[assignment]

README_SUFFIXES = {".md", ".markdown", ".mdown", ".mkdn"}
BINARY_SUFFIXES = (".so", ".pyd", ".dll")


def die(msg: str, code: int = 1) -> "NoReturn":  # type: ignore[valid-type]
    print(f"error: {msg}", file=sys.stderr)
    raise SystemExit(code)


def info(msg: str) -> None:
    print(msg)


def read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


def write_text(path: Path, content: str, *, force: bool = False) -> bool:
    if path.exists() and not force:
        info(f"warning: {path} exists; use --force to overwrite.")
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")
    return True


def load_toml(path: Path) -> dict[str, Any]:
    if tomllib is None:
        die("TOML support requires Python >=3.11 or the 'tomli' package.")
    try:
        with path.open("rb") as fh:
            return tomllib.load(fh)
    except FileNotFoundError:
        die(f"file not found: {path}")
    except Exception as exc:  # noqa: BLE001
        die(f"invalid TOML in {path}: {exc}")
    return {}  # unreachable


def py_repr(value: Any) -> str:
    return pprint.pformat(value, indent=4, width=88, sort_dicts=False)


def module_from_name(name: str) -> str:
    return name.replace("-", "_").replace(".", "_").lower()


def load_user_info() -> dict[str, str]:
    info_path = Path.home() / ".myinfo"
    if not info_path.exists():
        return {}
    text = info_path.read_text(encoding="utf-8")

    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items()}
    except json.JSONDecodeError:
        pass
    # Fallback: key = value
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def parse_cargo_lock(text: str) -> dict[str, Any]:
    m = re.search(r"^version\s*=\s*(\d+)", text, re.MULTILINE)
    version = int(m.group(1)) if m else 3
    packages: list[dict[str, Any]] = []
    chunks = re.split(r"\n\[\[package\]\]\n", text)
    for chunk in chunks[1:]:
        pkg = _parse_lock_pkg_v2(chunk) if version >= 2 else _parse_lock_pkg_v1(chunk)
        if pkg:
            packages.append(pkg)
    return {"version": version, "packages": packages}


def _parse_lock_pkg_v2(chunk: str) -> dict[str, Any] | None:
    name = re.search(r'^name\s*=\s*"([^"]*)"', chunk, re.MULTILINE)
    version = re.search(r'^version\s*=\s*"([^"]*)"', chunk, re.MULTILINE)
    source = re.search(r'^source\s*=\s*"([^"]*)"', chunk, re.MULTILINE)
    if not name or not version:
        return None
    pkg: dict[str, Any] = {"name": name.group(1), "version": version.group(1)}
    if source:
        pkg["source"] = source.group(1)
    deps: list[str] = []
    in_deps = False
    for line in chunk.split("\n"):
        if line.strip().startswith("dependencies = ["):
            in_deps = True
            deps.extend(re.findall(r'"([^"]*)"', line))
            if "]" in line:
                in_deps = False
        elif in_deps:
            deps.extend(re.findall(r'"([^"]*)"', line))
            if "]" in line:
                in_deps = False
    if deps:
        pkg["dependencies"] = deps
    return pkg


def _parse_lock_pkg_v1(chunk: str) -> dict[str, Any] | None:
    name = re.search(r'^name\s*=\s*"([^"]*)"', chunk, re.MULTILINE)
    version = re.search(r'^version\s*=\s*"([^"]*)"', chunk, re.MULTILINE)
    if not name or not version:
        return None
    pkg: dict[str, Any] = {"name": name.group(1), "version": version.group(1)}
    deps: list[str] = []
    for line in chunk.split("\n"):
        m = re.match(r'^\s*"([^"]+)\s+([^"]+)"', line)
        if m:
            deps.append(f"{m.group(1)} {m.group(2)}")
    if deps:
        pkg["dependencies"] = deps
    return pkg


def render_cargo_toml(
    packages: list[dict[str, Any]], *, root_name: str | None = None, root_version: str = "0.1.0"
) -> str:
    out: list[str] = ["[package]"]
    if root_name:
        out.append(f'name = "{root_name}"')
    elif packages:
        out.append(f'name = "{packages[0]["name"]}"')
    else:
        out.append('name = "generated-project"')
    out.append(f'version = "{root_version}"')
    out.append('edition = "2021"')
    out.append("")

    if packages:
        out.append("[dependencies]")
        seen: set[str] = set()
        if "dependencies" in packages[0]:
            seen.update(packages[0]["dependencies"])
        if seen:
            for dep in sorted(seen):
                match = next((p for p in packages if p["name"] == dep), None)
                if match:
                    out.append(f'{match["name"]} = "{match["version"]}"')
                else:
                    out.append(f'{dep} = "*"  # Version not found in lock file')
        else:
            for pkg in packages[1:]:
                out.append(f'{pkg["name"]} = "{pkg["version"]}"')
    return "\n".join(out)


def cmd_cargo_toml(args: argparse.Namespace) -> int:
    src = Path(args.input)
    if not src.exists():
        die(f"{src} not found")
    info(f"Parsing {src}...")
    data = parse_cargo_lock(src.read_text(encoding="utf-8"))
    if not data["packages"]:
        die("no packages found in lock file")
    info(f"Found {len(data['packages'])} packages (lock file v{data['version']})")
    rendered = render_cargo_toml(data["packages"], root_name=args.root_name, root_version=args.root_version)
    dst = Path(args.output)
    dst.write_text(rendered, encoding="utf-8")
    info(f"Generated {dst}")
    if args.preview:
        info("\nPreview:\n" + "-" * 40)
        info(rendered)
    return 0


@dataclass
class Author:
    name: str | None = None
    email: str | None = None

    def to_string(self) -> str:
        if self.name and self.email:
            return f"{self.name} <{self.email}>"
        return self.name or self.email or ""


def _authors_from_pep621(raw: Iterable[Any]) -> list[Author]:
    out: list[Author] = []
    for item in raw:
        if isinstance(item, dict):
            out.append(Author(name=item.get("name"), email=item.get("email")))
        elif isinstance(item, str):
            m = re.match(r"^\s*(.*?)\s*<([^>]+)>\s*$", item)
            if m:
                out.append(Author(name=m.group(1), email=m.group(2)))
            else:
                out.append(Author(name=item))
    return out


def _read_optional_file(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8")
    except OSError:
        return ""


def _readme_content(readme: Any, root: Path) -> tuple[str, str]:
    if isinstance(readme, dict):
        content_type = readme.get("content-type", "text/markdown")
        if "file" in readme:
            return _read_optional_file(root / readme["file"]), content_type
        return readme.get("text", ""), content_type
    if isinstance(readme, str):
        suffix = Path(readme).suffix.lower()
        ctype = "text/markdown" if suffix in README_SUFFIXES else ("text/x-rst" if suffix == ".rst" else "text/plain")
        return _read_optional_file(root / readme), ctype
    return "", "text/plain"


@dataclass
class ProjectMeta:
    name: str = ""
    version: str = "0.0.0"
    description: str = ""
    readme_content: str = ""
    readme_content_type: str = "text/plain"
    readme_file: str | None = None
    requires_python: str = ""
    license_text: str = ""
    license_file: str | None = None
    authors: list[Author] = field(default_factory=list)
    maintainers: list[Author] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    classifiers: list[str] = field(default_factory=list)
    urls: dict[str, str] = field(default_factory=dict)
    scripts: dict[str, str] = field(default_factory=dict)
    gui_scripts: dict[str, str] = field(default_factory=dict)
    entry_points: dict[str, dict[str, str]] = field(default_factory=dict)
    dependencies: list[str] = field(default_factory=list)
    optional_dependencies: dict[str, list[str]] = field(default_factory=dict)
    build_backend: str = ""
    build_requires: list[str] = field(default_factory=list)
    tool: dict[str, Any] = field(default_factory=dict)


def extract_pep621_meta(pyproject: dict[str, Any], root: Path) -> ProjectMeta:
    v1 = pyproject.get("project", {})
    bs = pyproject.get("build-system", {})
    tool = pyproject.get("tool", {}) or {}
    if not isinstance(v1, dict):
        raise ValueError("[project] must be a table")
    readme_content, readme_ctype = _readme_content(v1.get("readme", ""), root)
    readme_file = (
        v1.get("readme", {}).get("file")
        if isinstance(v1.get("readme"), dict)
        else (v1.get("readme") if isinstance(v1.get("readme"), str) else None)
    )
    license_field = v1.get("license", "")
    license_text = ""
    license_file: str | None = None
    if isinstance(license_field, dict):
        if "text" in license_field:
            license_text = license_field["text"]
        if "file" in license_field:
            license_file = license_field["file"]
            if not license_text:
                license_text = _read_optional_file(root / license_field["file"])
    elif isinstance(license_field, str):
        license_text = license_field
    entry_points: dict[str, dict[str, str]] = {}
    for sec, val in (v1.get("entry-points") or {}).items():
        if isinstance(val, dict):
            entry_points[sec] = dict(val)
    return ProjectMeta(
        name=str(v1.get("name", "")),
        version=str(v1.get("version", "0.0.0")),
        description=str(v1.get("description", "")),
        readme_content=readme_content,
        readme_content_type=readme_ctype,
        readme_file=readme_file,
        requires_python=str(v1.get("requires-python", "")),
        license_text=license_text,
        license_file=license_file,
        authors=_authors_from_pep621(v1.get("authors", []) or []),
        maintainers=_authors_from_pep621(v1.get("maintainers", []) or []),
        keywords=list(v1.get("keywords", []) or []),
        classifiers=list(v1.get("classifiers", []) or []),
        urls=dict(v1.get("urls", {}) or {}),
        scripts=dict(v1.get("scripts", {}) or {}),
        gui_scripts=dict(v1.get("gui-scripts", {}) or {}),
        entry_points=entry_points,
        dependencies=list(v1.get("dependencies", []) or []),
        optional_dependencies={k: list(v) for k, v in (v1.get("optional-dependencies") or {}).items()},
        build_backend=str(bs.get("build-backend", "")),
        build_requires=list(bs.get("requires", []) or []),
        tool=tool,
    )


def extract_poetry_meta(pyproject: dict[str, Any], root: Path) -> ProjectMeta:
    poetry = pyproject.get("tool", {}).get("poetry", {})
    if not isinstance(poetry, dict):
        raise ValueError("[tool.poetry] missing or malformed")
    authors = _authors_from_pep621(poetry.get("authors", []) or [])
    deps_dict = poetry.get("dependencies", {}) or {}
    deps: list[str] = []
    for name, spec in deps_dict.items():
        if name == "python":
            continue
        if isinstance(spec, str):
            deps.append(name if spec == "*" else f"{name}{spec}")
        elif isinstance(spec, dict):
            version = spec.get("version", "")
            extras = spec.get("extras", [])
            token = name
            if extras:
                token += f"[{','.join(extras)}]"
            if version and version != "*":
                token += version
            deps.append(token)
    readme = poetry.get("readme", "")
    readme_content, readme_ctype = _readme_content(readme, root) if readme else ("", "text/plain")
    return ProjectMeta(
        name=str(poetry.get("name", "")),
        version=str(poetry.get("version", "0.0.0")),
        description=str(poetry.get("description", "")),
        readme_content=readme_content,
        readme_content_type=readme_ctype,
        readme_file=readme if isinstance(readme, str) else None,
        requires_python=str(poetry.get("dependencies", {}).get("python", "")),
        license_text=str(poetry.get("license", "")),
        authors=authors,
        keywords=list(poetry.get("keywords", []) or []),
        classifiers=list(poetry.get("classifiers", []) or []),
        urls={"Homepage": poetry["homepage"]} if poetry.get("homepage") else {},
        scripts=dict(poetry.get("scripts", {}) or {}),
        dependencies=deps,
        build_backend="poetry.core.masonry.api",
        build_requires=["poetry-core"],
        tool=pyproject.get("tool", {}) or {},
    )


def parse_setup_cfg(path: Path) -> configparser.ConfigParser:
    cfg = configparser.ConfigParser(interpolation=None, delimiters=("=",))
    if path.is_file():
        try:
            cfg.read(path, encoding="utf-8")
        except configparser.Error as exc:
            raise ValueError(f"invalid setup.cfg: {exc}") from exc
    return cfg


def render_package_finder(package_name: str | None) -> str:
    if package_name:
        return (
            "from pathlib import Path\n"
            "from setuptools import find_packages\n"
            "_project_root = Path(__file__).parent\n"
            f"_package_name = {package_name!r}\n"
            "if (_project_root / _package_name).is_dir():\n"
            "    packages = find_packages(\n"
            "        where=str(_project_root),\n"
            '        include=(_package_name, f"{_package_name}.*"),\n'
            "    )\n"
            "    package_dir = {}\n"
            'elif (_project_root / "src" / _package_name).is_dir():\n'
            "    packages = find_packages(\n"
            '        where=str(_project_root / "src"),\n'
            '        include=(_package_name, f"{_package_name}.*"),\n'
            "    )\n"
            '    package_dir = {"": "src"}\n'
            "else:\n"
            "    packages = []\n"
            "    package_dir = {}\n"
        )
    return (
        "from pathlib import Path\n"
        "from setuptools import find_packages\n"
        "_project_root = Path(__file__).parent\n"
        'if (_project_root / "src").is_dir():\n'
        '    packages = find_packages(where=str(_project_root / "src"))\n'
        '    package_dir = {"": "src"}\n'
        "else:\n"
        "    packages = find_packages(where=str(_project_root))\n"
        "    package_dir = {}\n"
    )


def _setup_kwargs_simple(meta: ProjectMeta, package_name: str | None, *, use_src: bool) -> str:
    lines: list[str] = []
    lines.append(f"    name={meta.name!r},")
    lines.append(f"    version={meta.version!r},")
    if meta.description:
        lines.append(f"    description={meta.description!r},")
    a_names = ", ".join(a.name for a in meta.authors if a.name)
    a_mails = ", ".join(a.email for a in meta.authors if a.email)
    if a_names:
        lines.append(f"    author={a_names!r},")
    if a_mails:
        lines.append(f"    author_email={a_mails!r},")
    if meta.readme_file:
        lines.append(f"    long_description=read_text({meta.readme_file!r}),")
        lines.append(f"    long_description_content_type={meta.readme_content_type!r},")
    elif meta.readme_content:
        lines.append(f"    long_description={meta.readme_content!r},")
        lines.append(f"    long_description_content_type={meta.readme_content_type!r},")
    if meta.license_text:
        lines.append(f"    license={meta.license_text!r},")
    if meta.requires_python:
        lines.append(f"    python_requires={meta.requires_python!r},")
    if meta.keywords:
        lines.append(f"    keywords={meta.keywords!r},")
    if meta.classifiers:
        lines.append(f"    classifiers={meta.classifiers!r},")
    if meta.urls:
        lines.append(f"    project_urls={meta.urls!r},")
    if meta.dependencies:
        lines.append(f"    install_requires={meta.dependencies!r},")
    if meta.optional_dependencies:
        lines.append(f"    extras_require={meta.optional_dependencies!r},")
    entry_points: dict[str, list[str]] = {}
    if meta.scripts:
        entry_points["console_scripts"] = [f"{k} = {v}" for k, v in meta.scripts.items()]
    if meta.gui_scripts:
        entry_points["gui_scripts"] = [f"{k} = {v}" for k, v in meta.gui_scripts.items()]
    for sec, items in meta.entry_points.items():
        entry_points[sec] = [f"{k} = {v}" for k, v in items.items()]
    if entry_points:
        lines.append(f"    entry_points={entry_points!r},")
    if not meta.scripts and not meta.gui_scripts and not meta.entry_points:
        pass
    lines.append("    packages=packages,")
    lines.append("    package_dir=package_dir,")
    return "\n".join(lines)


def render_setup_py_simple(meta: ProjectMeta, root: Path) -> str:
    finder = render_package_finder(meta.name)
    header = (
        '"""Generated setup.py.\n'
        f"Original build backend: {meta.build_backend}\n"
        "Generated by pydevkit.py.\n"
        '"""\n'
        "from setuptools import setup\n"
    )
    readme_helper = (
        "from pathlib import Path\n"
        "def read_text(p):\n"
        "    q = Path(__file__).parent / p\n"
        "    return q.read_text(encoding='utf-8') if q.is_file() else ''\n"
    )
    kwargs = _setup_kwargs_simple(meta, meta.name, use_src=True)
    return header + readme_helper + finder + "\nsetup(\n" + kwargs + "\n)\n"


def render_setup_py_detailed(
    meta: ProjectMeta, root: Path, *, cfg: configparser.ConfigParser | None = None, with_cfg: bool = False
) -> str:
    cfg = cfg or configparser.ConfigParser()

    backend = _detect_ext_backend(meta)
    author_names = ", ".join(a.name for a in meta.authors if a.name)
    author_mails = ", ".join(a.email for a in meta.authors if a.email)
    maint_names = ", ".join(a.name for a in meta.maintainers if a.name)
    maint_mails = ", ".join(a.email for a in meta.maintainers if a.email)
    url = next(iter(meta.urls.values()), "") if meta.urls else ""

    packages_lines: list[str] = []
    if with_cfg and cfg.has_section("options.packages.find"):
        where = cfg.get("options.packages.find", "where", fallback="").strip()
        if where:
            packages_lines.append(f"        packages=find_packages(where={where!r}),")
            packages_lines.append(f"        package_dir={{'': {where!r}}},")
        else:
            packages_lines.append("        packages=find_packages(),")
    else:
        packages_lines.append("        packages=find_packages(),")

    entry_points: dict[str, list[str]] = {}
    if meta.scripts:
        entry_points["console_scripts"] = [f"{k} = {v}" for k, v in meta.scripts.items()]
    if meta.gui_scripts:
        entry_points["gui_scripts"] = [f"{k} = {v}" for k, v in meta.gui_scripts.items()]
    for sec, items in meta.entry_points.items():
        entry_points[sec] = [f"{k} = {v}" for k, v in items.items()]

    lines: list[str] = []
    lines.append(f"        name={meta.name!r},")
    lines.append(f"        version={meta.version!r},")
    lines.append(f"        description={meta.description!r},")
    lines.append("        long_description=long_description,")
    lines.append(f"        long_description_content_type={meta.readme_content_type!r},")
    if author_names:
        lines.append(f"        author={author_names!r},")
    if author_mails:
        lines.append(f"        author_email={author_mails!r},")
    if maint_names:
        lines.append(f"        maintainer={maint_names!r},")
    if maint_mails:
        lines.append(f"        maintainer_email={maint_mails!r},")
    if meta.license_text:
        lines.append(f"        license={meta.license_text!r},")
    elif meta.license_file:
        lines.append(f"        license_files=[{meta.license_file!r}],")
    if url:
        lines.append(f"        url={url!r},")
    if meta.keywords:
        lines.append(f"        keywords={meta.keywords!r},")
    if meta.classifiers:
        lines.append(f"        classifiers={meta.classifiers!r},")
    if meta.requires_python:
        lines.append(f"        python_requires={meta.requires_python!r},")
    if meta.dependencies:
        lines.append(f"        install_requires={meta.dependencies!r},")
    if meta.optional_dependencies:
        lines.append(f"        extras_require={meta.optional_dependencies!r},")
    if entry_points:
        lines.append(f"        entry_points={entry_points!r},")
    lines.append("        include_package_data=True,")
    lines.extend(packages_lines)
    if backend == "setuptools" and meta.tool.get("setuptools", {}).get("ext-modules"):
        lines.append("        ext_modules=ext_modules,")

    header = textwrap.dedent(f'''\
        #!/usr/bin/env python3
        """
        Auto-generated from {root.name}/pyproject.toml.
        Detected extension backend: {backend}
        """
        from pathlib import Path
        from setuptools import Extension, find_packages, setup

        ROOT = Path(__file__).resolve().parent
        README_FILE = ROOT / {meta.readme_file!r}

        def read_text(relative_path):
            path = ROOT / relative_path
            return path.read_text(encoding="utf-8") if path.is_file() else ""

        long_description = read_text({meta.readme_file!r}) if {meta.readme_file!r} else {meta.readme_content!r}

        ''')
    ext_block = ""
    if backend == "setuptools" and meta.tool.get("setuptools", {}).get("ext-modules"):
        exts = []
        for ext in meta.tool["setuptools"]["ext-modules"]:
            exts.append(f"Extension({ext['name']!r}, sources={ext.get('sources', [])!r})")
        ext_block = f"ext_modules = [\n    " + ",\n    ".join(exts) + "\n]\n\n"
    return header + ext_block + "setup(\n" + "\n".join(lines) + "\n)\n"


def _detect_ext_backend(meta: ProjectMeta) -> str:
    if meta.tool.get("setuptools", {}).get("ext-modules"):
        return "setuptools"
    lowered = " ".join([meta.build_backend.lower(), *(str(r).lower() for r in meta.build_requires)])
    if "scikit-build" in lowered:
        return "scikit-build"
    if "meson" in lowered:
        return "meson"
    if "cmake" in lowered:
        return "cmake"
    return "none"


def render_setup_py_runtime(meta: ProjectMeta) -> str:
    return textwrap.dedent('''\
        #!/usr/bin/env python3
        """
        Runtime setup.py shim generated by pydevkit.py.

        Reads pyproject.toml and dispatches to the configured build backend
        so legacy tooling (`pip install -e .`, `python setup.py ...`) keeps
        working even when the project uses a PEP 517 backend such as
        flit_core or poetry-core.
        """
        from __future__ import annotations
        import importlib
        import subprocess
        import sys
        from pathlib import Path

        try:
            import tomllib
        except ModuleNotFoundError:
            import tomli as tomllib

        ROOT = Path(__file__).resolve().parent


        def _load_config():
            with (ROOT / "pyproject.toml").open("rb") as fh:
                return tomllib.load(fh)


        def _backend(name: str):
            return importlib.import_module(name)


        def _run_setuptools(cfg):
            from setuptools import setup
            setup()


        def _run_flit(cfg):
            flit = _backend("flit_core.buildapi")
            flit.build_wheel(str(ROOT / "dist"))


        def _run_poetry(cfg):
            poetry_core = _backend("poetry.core.masonry.api")
            poetry_core.build_wheel(str(ROOT / "dist"))


        def main():
            cfg = _load_config()
            backend = cfg["build-system"]["build-backend"]
            dispatch = {
                "setuptools.build_meta": _run_setuptools,
                "setuptools.build_meta:__legacy__": _run_setuptools,
                "flit_core.buildapi": _run_flit,
                "flit.buildapi": _run_flit,
                "poetry.core.masonry.api": _run_poetry,
                "poetry.masonry.api": _run_poetry,
            }
            handler = dispatch.get(backend)
            if handler is None:
                print(f"Unsupported build backend: {backend}", file=sys.stderr)
                return 1
            handler(cfg)
            return 0


        if __name__ == "__main__":
            raise SystemExit(main())
        ''')


def detect_entry_points(project_dir: Path, package_name: str) -> list[dict[str, str]]:
    entry: list[dict[str, str]] = []
    pkg_main = project_dir / package_name / "__main__.py"
    pkg_cli = project_dir / package_name / "cli.py"
    root_main = project_dir / "__main__.py"
    root_cli = project_dir / "cli.py"

    def guess_func(path: Path) -> str:
        text = read_text(path) or ""
        if re.search(r"def main\(", text) or "import click" in text:
            return "main"
        if re.search(r"def cli\(", text):
            return "cli"
        return "main"

    if pkg_main.exists():
        entry.append({"module": f"{package_name}.__main__", "function": "main", "script_name": package_name})
    if pkg_cli.exists():
        entry.append({
            "module": f"{package_name}.cli",
            "function": guess_func(pkg_cli),
            "script_name": package_name if not pkg_main.exists() else f"{package_name}-cli",
        })
    if not entry and root_main.exists():
        entry.append({"module": "__main__", "function": "main", "script_name": package_name})
    if not entry and root_cli.exists():
        entry.append({"module": "cli", "function": guess_func(root_cli), "script_name": package_name})
    return entry


def parse_requirements(project_dir: Path) -> list[str]:
    for name in ("requirements.txt", "requirements.in", "Pipfile"):
        p = project_dir / name
        if not p.exists():
            continue
        deps: list[str] = []
        for line in (read_text(p) or "").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or line.startswith("-"):
                continue
            if name == "Pipfile":
                if "=" in line and not line.startswith("["):
                    deps.append(line.split("=", 1)[0].strip())
            else:
                deps.append(line)
        return deps
    return []


def render_setup_py_for_dir(project_dir: Path, package_name: str) -> str:
    entry_points = detect_entry_points(project_dir, package_name)
    requirements = parse_requirements(project_dir)
    ep_block = ""
    if entry_points:
        ep_block = "    entry_points={\n        'console_scripts': [\n"
        for ep in entry_points:
            ep_block += f"            '{ep['script_name']}={ep['module']}:{ep['function']}',\n"
        ep_block += "        ],\n    },\n"
    req_block = "    install_requires=[],\n"
    if requirements:
        req_block = "    install_requires=[\n"
        for r in requirements:
            req_block += f"        {r!r},\n"
        req_block += "    ],\n"
    readme_block = ""
    if (project_dir / "README.md").exists():
        readme_block = (
            "    long_description=open('README.md').read(),\n    long_description_content_type='text/markdown',\n"
        )
    return (
        "from setuptools import setup, find_packages\n\n"
        "setup(\n"
        f"    name={package_name!r},\n"
        f"    version='0.1.0',\n"
        f"    description={package_name + ' - A Python project'!r},\n"
        "    author='Your Name',\n"
        "    author_email='your.email@example.com',\n"
        "    url='',\n"
        "    packages=find_packages(),\n"
        f"{req_block}{readme_block}{ep_block}"
        "    python_requires='>=3.6',\n"
        "    classifiers=[\n"
        "        'Development Status :: 3 - Alpha',\n"
        "        'Intended Audience :: Developers',\n"
        "        'Programming Language :: Python :: 3',\n"
        "    ],\n"
        ")\n"
    )


def _read_wheel_metadata(root: Path) -> dict[str, Any]:
    dist_info = next(root.glob("*.dist-info"), None)
    if dist_info is None:
        raise RuntimeError("no .dist-info directory found")
    meta = Parser().parsestr((dist_info / "METADATA").read_text(encoding="utf-8"))
    return {
        "name": meta["Name"],
        "version": meta["Version"],
        "summary": meta.get("Summary", ""),
        "install_requires": meta.get_all("Requires-Dist") or [],
    }


def _read_wheel_entry_points(root: Path) -> dict[str, list[str]]:
    dist_info = next(root.glob("*.dist-info"), None)
    if dist_info is None:
        return {}
    ep_file = dist_info / "entry_points.txt"
    if not ep_file.exists():
        return {}
    groups: dict[str, list[str]] = {}
    section: str | None = None
    for line in ep_file.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            groups[section] = []
        elif section:
            groups[section].append(line)
    return groups


def _find_extensions(root: Path) -> list[str]:
    out: list[str] = []
    for path in rglob(root, "*"):
        if path.suffix in BINARY_SUFFIXES:
            dotted = ".".join(path.relative_to(root).with_suffix("").parts)
            out.append(dotted)
    return out


def render_setup_py_from_wheel(meta: dict[str, Any], ext_modules: list[str], entry_points: dict[str, list[str]]) -> str:
    ext_block = ""
    if ext_modules:
        lines = ",\n".join(f"    Extension({m!r}, sources=[{m.replace('.', '/')!r} + '.*'])" for m in ext_modules)
        ext_block = f"from setuptools import Extension\n\next_modules = [\n{lines}\n]\n"
    else:
        ext_block = "ext_modules = []\n"
    ep_block = ""
    if entry_points:
        rendered = "{\n"
        for group, items in entry_points.items():
            rendered += f"        {group!r}: [\n"
            for item in items:
                rendered += f"            {item!r},\n"
            rendered += "        ],\n"
        rendered += "    }"
        ep_block = f"    entry_points={rendered},\n"
    return (
        "from setuptools import setup, find_packages\n"
        f"{ext_block}\n"
        "setup(\n"
        f"    name={meta['name']!r},\n"
        f"    version={meta['version']!r},\n"
        f"    description={meta['summary']!r},\n"
        "    packages=find_packages() or ['.'],\n"
        f"    install_requires={meta['install_requires']!r},\n"
        "    ext_modules=ext_modules,\n"
        f"{ep_block}"
        ")\n"
    )


GITIGNORE_DEFAULT = (
    "__pycache__/\n*.py[cod]\n*.egg-info/\ndist/\nbuild/\n.venv/\nvenv/\nenv/\n"
    ".mypy_cache/\n.ruff_cache/\n.pytest_cache/\n.coverage\n"
)

GITIGNORE_DEV = textwrap.dedent("""\
    # Byte-compiled / optimized / DLL files
    __pycache__/
    *.py[cod]
    *$py.class
    *.so
    .Python
    build/
    develop-eggs/
    dist/
    downloads/
    eggs/
    .eggs/
    lib/
    lib64/
    parts/
    sdist/
    var/
    wheels/
    *.egg-info/
    .installed.cfg
    *.egg
    *.manifest
    *.spec
    pip-log.txt
    pip-delete-this-directory.txt
    htmlcov/
    .tox/
    .nox/
    .coverage
    .coverage.*
    .cache
    nosetests.xml
    coverage.xml
    *.cover
    *.py,cover
    .hypothesis/
    .pytest_cache/
    *.mo
    *.pot
    .env
    .venv
    env/
    venv/
    ENV/
    env.bak/
    venv.bak/
    .idea/
    .vscode/
    *.swp
    *.swo
    *~
    .DS_Store
    Thumbs.db
    *.log
    logs/
    .env.local
    .env.*.local
    """)

PYPROJECT_SETUPTOOLS_SRC = """\
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "{name}"
version = "{version}"
{description_line}authors = [{{name = "{author}"{email_part}}}]
requires-python = "{requires_python}"
dependencies = []
{urls_block}
[tool.setuptools.packages.find]
where = ["src"]
{scripts_block}"""

PYPROJECT_HATCHLING_TYPER = """\
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "{name}"
dynamic = ["version"]
description = "A standard library and CLI tool built with Typer."
readme = "README.md"
requires-python = ">=3.10"
authors = [
    {{ name = "{author}", email = "{email}" }}
]
classifiers = [
    "Programming Language :: Python :: 3",
    "License :: OSI Approved :: MIT License",
    "Operating System :: OS Independent",
]
dependencies = [
    "typer>=0.12.0",
    "rich>=13.0.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0.0",
    "black>=24.0.0",
    "flake8>=7.0.0",
]

[project.scripts]
{name} = "{module}.cli:app"
{name}-admin = "{module}.admin:app"

[tool.hatch.version]
path = "src/{module}/__init__.py"

[tool.black]
line-length = 88
target-version = ['py310']
"""

PYPROJECT_SETUPTOOLS_CFG = """\
[build-system]
requires = ["setuptools>=69.0", "wheel"]
build-backend = "setuptools.build_meta"

[project.scripts]
{name} = "{name}:main"
"""

SETUP_CFG_TEMPLATE = """\
[metadata]
name = {name}
version = {version}
{author_lines}
[options]
py_modules = {name}
python_requires = >=3.11

[options.entry_points]
console_scripts =
    {name} = {name}:main
"""


def scaffold_setuptools_src(args: argparse.Namespace, target: Path) -> None:
    name = args.name
    module = module_from_name(name)
    version = args.version
    user = load_user_info()
    author = args.author or user.get("name", "Your Name")
    email = args.email or user.get("email", "")
    github = user.get("github_username", "")
    url = args.url or (f"https://github.com/{github}/{name}" if github else "")

    description_line = f'description = "{args.description}"\n' if args.description else ""
    email_part = f', email = "{email}"' if email else ""
    urls_block = f'\n[project.urls]\nHomepage = "{url}"\n' if url else ""
    scripts_block = f'\n[project.scripts]\n{name} = "{module}:main"\n' if args.simple_cli else ""

    (target / "pyproject.toml").write_text(
        PYPROJECT_SETUPTOOLS_SRC.format(
            name=name,
            version=version,
            description_line=description_line,
            author=author,
            email_part=email_part,
            requires_python=args.requires_python,
            urls_block=urls_block,
            scripts_block=scripts_block,
        ),
        encoding="utf-8",
    )
    (target / "README.md").write_text(f"# {name}\n", encoding="utf-8")
    (target / ".gitignore").write_text(GITIGNORE_DEFAULT, encoding="utf-8")
    (target / "LICENSE").write_text("", encoding="utf-8")
    pkg_dir = target / "src" / module
    pkg_dir.mkdir(parents=True, exist_ok=True)
    (pkg_dir / "__init__.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")
    if args.simple_cli:
        (pkg_dir / "__main__.py").write_text(
            f'"""CLI entry point for {name}."""\n'
            "import sys\n\n\n"
            "def main() -> int:\n"
            '    """Main entry point. Returns process exit code."""\n'
            f'    print("Hello from {name}!")\n'
            "    return 0\n\n\n"
            'if __name__ == "__main__":\n'
            "    raise SystemExit(main())\n",
            encoding="utf-8",
        )
    tests = target / "tests"
    tests.mkdir(exist_ok=True)
    (tests / "__init__.py").write_text("", encoding="utf-8")
    (tests / f"test_{module}.py").write_text(
        f'def test_version():\n    from {module} import __version__\n    assert __version__ == "{version}"\n',
        encoding="utf-8",
    )


def scaffold_hatchling_typer(args: argparse.Namespace, target: Path) -> None:
    name = args.name
    module = module_from_name(name)
    version = args.version
    user = load_user_info()
    author = args.author or user.get("name", "Your Name")
    email = args.email or user.get("email", "author@example.com")

    (target / "pyproject.toml").write_text(
        PYPROJECT_HATCHLING_TYPER.format(name=name, module=module, author=author, email=email), encoding="utf-8"
    )
    (target / "README.md").write_text(
        f"\nA cookiecutter-pypackage styled boilerplate library including "
        f"dual CLI entrypoints powered by Typer.\n"
        f"```bash\npip install .\n```\n"
        f'For development installations:\n```bash\npip install -e ".[dev]"\n```\n'
        f"```bash\n{name} hello --name Alice\n```\n"
        f"```bash\n{name}-admin setup\n```\n"
        f"- Run tests: `pytest`\n- Format code: `black .`\n",
        encoding="utf-8",
    )
    pkg_dir = target / "src" / module
    pkg_dir.mkdir(parents=True, exist_ok=True)
    (pkg_dir / "__init__.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")
    (pkg_dir / "cli.py").write_text(
        "import typer\n"
        "from rich import print\n\n"
        f'app = typer.Typer(help="Main CLI for {name}")\n\n'
        "@app.command()\n"
        'def hello(name: str = typer.Argument("World", help="The name to greet")):\n'
        '    """Greet someone politely."""\n'
        f'    print(f"[bold green]Hello[/bold green] [cyan]{{name}}[/cyan]! Welcome to {name}.")\n\n'
        "@app.command()\n"
        "def version():\n"
        '    """Show tool version."""\n'
        f"    from {module} import __version__\n"
        f'    print(f"{name} version: [yellow]{{__version__}}[/yellow]")\n\n'
        'if __name__ == "__main__":\n'
        "    app()\n",
        encoding="utf-8",
    )
    (pkg_dir / "admin.py").write_text(
        "import typer\n"
        "from rich import print\n\n"
        f'app = typer.Typer(help="Administrative commands for {name}")\n\n'
        "@app.command()\n"
        "def setup():\n"
        '    """Initialize application system configs."""\n'
        '    print("[bold yellow]Initializing secure admin layout... Done.[/bold yellow]")\n\n'
        'if __name__ == "__main__":\n'
        "    app()\n",
        encoding="utf-8",
    )
    tests = target / "tests"
    tests.mkdir(exist_ok=True)
    (tests / "__init__.py").write_text("", encoding="utf-8")
    (tests / "test_cli.py").write_text(
        "from typer.testing import CliRunner\n"
        f"from {module}.cli import app\n\n"
        "runner = CliRunner()\n\n\n"
        "def test_hello_endpoint():\n"
        '    result = runner.invoke(app, ["hello", "Tester"])\n'
        "    assert result.exit_code == 0\n"
        '    assert "Hello Tester!" in result.stdout\n',
        encoding="utf-8",
    )


def scaffold_setuptools_cfg(args: argparse.Namespace, target: Path) -> None:
    name = args.name
    user = load_user_info()
    author = args.author or user.get("name", "")
    email = args.email or user.get("email", "")
    github = user.get("github_username", "")
    url = args.url or (f"https://github.com/{github}/{name}" if github else "")
    author_lines = ""
    if author:
        author_lines += f"author = {author}\n"
    if email:
        author_lines += f"author_email = {email}\n"
    if url:
        author_lines += f"url = {url}\n"

    (target / "setup.py").write_text('__import__("setuptools").setup()\n', encoding="utf-8")
    (target / "setup.cfg").write_text(
        SETUP_CFG_TEMPLATE.format(name=name, version=args.version, author_lines=author_lines), encoding="utf-8"
    )
    (target / "pyproject.toml").write_text(PYPROJECT_SETUPTOOLS_CFG.format(name=name), encoding="utf-8")
    (target / "README.md").write_text(f"# {name}\n", encoding="utf-8")
    (target / f"{name}.py").write_text(
        f'"""Main module for {name}."""\n\n\n'
        "def main() -> None:\n"
        f'    print("Hello from {name}!")\n\n\n'
        'if __name__ == "__main__":\n'
        "    main()\n",
        encoding="utf-8",
    )


def cmd_init(args: argparse.Namespace) -> int:
    target = Path(args.name)
    if target.exists() and not args.force:
        die(f"directory '{target}' already exists (use --force)")
    target.mkdir(parents=True, exist_ok=True)

    if args.style == "setuptools-src":
        scaffold_setuptools_src(args, target)
    elif args.style == "hatchling-typer":
        scaffold_hatchling_typer(args, target)
    elif args.style == "setuptools-cfg":
        scaffold_setuptools_cfg(args, target)
    else:
        die(f"unknown style: {args.style}")

    info(f"Project '{args.name}' initialized in {target}")
    return 0


def cmd_make_setup(args: argparse.Namespace) -> int:
    import zipfile

    source = args.source
    target = Path(args.path).expanduser().resolve()

    if source == "pyproject":
        pyproject_path = target if target.is_file() else target / "pyproject.toml"
        if not pyproject_path.is_file():
            die(f"pyproject.toml not found at {pyproject_path}")
        root = pyproject_path.parent
        data = load_toml(pyproject_path)
        if "project" in data:
            meta = extract_pep621_meta(data, root)
        elif "tool" in data and "poetry" in data["tool"]:
            meta = extract_poetry_meta(data, root)
        else:
            die("pyproject.toml has neither [project] nor [tool.poetry]")

        if args.style == "runtime":
            content = render_setup_py_runtime(meta)
        elif args.style == "detailed":
            cfg = parse_setup_cfg(root / "setup.cfg") if args.with_cfg else None
            content = render_setup_py_detailed(meta, root, cfg=cfg, with_cfg=args.with_cfg)
        else:
            content = render_setup_py_simple(meta, root)
        out = root / "setup.py"
        if not write_text(out, content, force=args.force):
            return 1
        info(f"Created {out}")
        return 0

    if source == "dir":
        if not target.is_dir():
            die(f"{target} is not a directory")
        package = args.package or target.name.replace("-", "_")
        content = render_setup_py_for_dir(target, package)
        out = target / "setup.py"
        if not write_text(out, content, force=args.force):
            return 1
        info(f"Created {out}")
        if args.preview:
            info(content)
        return 0

    if source == "wheel":
        wheel = target
        if not wheel.is_file() or wheel.suffix != ".whl":
            die(f"{wheel} is not a .whl file")
        tmp = Path(tempfile.mkdtemp(prefix="pydevkit-wheel-"))
        with zipfile.ZipFile(wheel) as zf:
            zf.extractall(tmp)
        try:
            meta = _read_wheel_metadata(tmp)
        except RuntimeError as exc:
            die(str(exc))
        entry_points = _read_wheel_entry_points(tmp)
        extensions = _find_extensions(tmp)
        out_dir = Path(args.output_dir) if args.output_dir else Path("output") / meta["name"]
        if out_dir.exists() and not args.force:
            die(f"{out_dir} exists (use --force)")
        out_dir.mkdir(parents=True, exist_ok=True)
        shutil.copytree(tmp, out_dir, dirs_exist_ok=True)
        (out_dir / "setup.py").write_text(render_setup_py_from_wheel(meta, extensions, entry_points), encoding="utf-8")
        (out_dir / "pyproject.toml").write_text(
            '[build-system]\nrequires = ["setuptools>=61", "wheel"]\nbuild-backend = "setuptools.build_meta"\n',
            encoding="utf-8",
        )
        info(f"Generated setup.py for {meta['name']} in {out_dir}")
        info("binary extensions detected" if extensions else "pure Python package")
        return 0

    die(f"unknown --from value: {source}")
    return 1


PRE_COMMIT_CONFIG = textwrap.dedent("""\
    repos:
      - repo: https://github.com/pre-commit/pre-commit-hooks
        rev: v4.5.0
        hooks:
          - id: trailing-whitespace
          - id: end-of-file-fixer
          - id: check-yaml
          - id: check-added-large-files
          - id: check-merge-conflict
          - id: debug-statements
          - id: check-ast
      - repo: https://github.com/astral-sh/ruff-pre-commit
        rev: v0.3.7
        hooks:
          - id: ruff
            args: [--fix, --exit-non-zero-on-fix]
      - repo: https://github.com/psf/black-pre-commit
        rev: 24.2.0
        hooks:
          - id: black
      - repo: https://github.com/pycqa/isort
        rev: 5.13.2
        hooks:
          - id: isort
            args: ["--profile", "black"]
    """)

DEV_PACKAGES = ["ruff", "black", "isort", "mypy", "pytest", "pytest-cov", "pre-commit"]

DEV_PYPROJECT = """\
[build-system]
requires = ["setuptools>=61.0", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "{name}"
version = "0.1.0"
description = "Python project"
readme = "README.md"
requires-python = ">=3.11"
license = {{text = "MIT"}}
authors = [
    {{name = "Your Name", email = "your.email@example.com"}}
]

[project.optional-dependencies]
dev = [
    "pyright",
    "black",
    "isort",
    "mypy",
    "debugpy",
    "pytest",
    "pytest-cov",
    "pre-commit",
    "pynvim",
]

[tool.setuptools.packages.find]
where = ["src"]

[tool.ruff]
line-length = 120
target-version = "py312"
select = ["E", "F", "I", "N", "W", "UP"]
ignore = ["E501"]

[tool.ruff.isort]
profile = "black"

[tool.black]
line-length = 120
target-version = ["py312"]

[tool.isort]
profile = "black"
line_length = 120

[tool.mypy]
python_version = "3.12"
warn_return_any = true
warn_unused_configs = true
disallow_untyped_defs = true
ignore_missing_imports = true

[tool.pytest.ini_options]
testpaths = ["tests"]
python_files = ["test_*.py"]
python_functions = ["test_*"]
addopts = "-v --tb=short"
"""


def cmd_dev(args: argparse.Namespace) -> int:
    project = Path(args.path).expanduser().resolve()
    if not project.exists():
        project.mkdir(parents=True)
        info(f"Created project directory: {project}")

    info("=" * 40)
    info("  Python Development Environment Setup")
    info("=" * 40)

    layout = {
        "src": None,
        "tests": ["__init__.py", "conftest.py"],
        "docs": None,
        "scripts": None,
        ".github/workflows": ["ci.yml"],
    }
    for rel, files in layout.items():
        d = project / rel
        d.mkdir(parents=True, exist_ok=True)
        if files:
            for f in files:
                (d / f).touch(exist_ok=True)
        else:
            (d / "__init__.py").touch(exist_ok=True)

    # pyproject
    pyproject = project / "pyproject.toml"
    if pyproject.exists():
        info("  pyproject.toml already exists")
    else:
        pyproject.write_text(DEV_PYPROJECT.format(name=project.name), encoding="utf-8")
        info("  Created: pyproject.toml")

    # requirements
    (project / "requirements.txt").touch(exist_ok=True)
    (project / "requirements-dev.txt").write_text(
        "# Development dependencies\n" + "\n".join(DEV_PACKAGES) + "\n", encoding="utf-8"
    )

    gitignore = project / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text(GITIGNORE_DEV, encoding="utf-8")
        info("  Created: .gitignore")

    # Pre-commit
    if args.install_hooks:
        try:
            (project / ".pre-commit-config.yaml").write_text(PRE_COMMIT_CONFIG, encoding="utf-8")
            subprocess.run(["pre-commit", "install"], cwd=project, check=True)
            info("  Pre-commit hooks installed")
        except Exception as exc:  # noqa: BLE001
            info(f"  warning: pre-commit setup failed: {exc}")

    info("")
    info("Setup complete. Next steps:")
    info(f"  cd {project}")
    info("  python -m venv .venv && source .venv/bin/activate")
    info("  pip install -e '.[dev]'")
    return 0


NEW_SCRIPT_TEMPLATE = '''#!/usr/bin/env python3
"""Standalone script scaffold."""
from pathlib import Path
import sys


def process_file(path: Path) -> None:
    pass


def collect_files(args: list[str]) -> list[Path]:
    if not args:
        return list(Path.cwd().rglob("*.py"))
    out: list[Path] = []
    for arg in args:
        p = Path(arg)
        if p.is_file():
            out.append(p)
        elif p.is_dir():
            out.extend(p.rglob("*"))
    return out


def main() -> int:
    files = collect_files(sys.argv[1:])
    for f in files:
        process_file(f)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


def cmd_new_script(args: argparse.Namespace) -> int:
    target = Path(args.path)
    if target.exists() and not args.force:
        die(f"{target} exists (use --force)")
    target.write_text(NEW_SCRIPT_TEMPLATE, encoding="utf-8")
    target.chmod(target.stat().st_mode | 0o111)
    info(f"{target.name} created.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pydevkit",
        description="Unified Python/Rust project scaffolding & packaging toolkit.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
            Original script mapping:
              create_cargo_toml.py -> cargo-toml
              create_setuppy.py    -> make-setup --from pyproject --style simple
              generate_setuppy.py  -> make-setup --from pyproject --style detailed
              new2old.py           -> make-setup --from pyproject --style detailed --with-cfg
              mk_setup.py          -> make-setup --from dir <dir>
              mksetup.py           -> make-setup --from wheel <wheel.whl>
              mksetuppy.py         -> make-setup --from pyproject --style runtime
              init_project.py      -> init <name> --style setuptools-src
              initproj.py          -> init <name> --style hatchling-typer
              pyproj2.py           -> init <name> --style setuptools-cfg
              pnew.py              -> new-script <path>
              py_dev.py            -> dev [path]
            """),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # init
    p_init = sub.add_parser("init", help="Scaffold a new Python project.")
    p_init.add_argument("name", help="Project / package directory name.")
    p_init.add_argument(
        "--style", choices=["setuptools-src", "hatchling-typer", "setuptools-cfg"], default="setuptools-src"
    )
    p_init.add_argument("--version", default="0.1.0")
    p_init.add_argument("--description", default="")
    p_init.add_argument("--author", default=None)
    p_init.add_argument("--email", default=None)
    p_init.add_argument("--url", default=None)
    p_init.add_argument("--requires-python", default=">=3.11")
    p_init.add_argument("--simple-cli", action="store_true")
    p_init.add_argument("--force", action="store_true")
    p_init.set_defaults(func=cmd_init)

    # make-setup
    p_ms = sub.add_parser("make-setup", help="Generate setup.py from various sources.")
    p_ms.add_argument("--from", dest="source", choices=["pyproject", "dir", "wheel"], default="pyproject")
    p_ms.add_argument("path", nargs="?", default=".", help="Target path or wheel.")
    p_ms.add_argument("--style", choices=["simple", "detailed", "runtime"], default="detailed")
    p_ms.add_argument("--with-cfg", action="store_true", help="Read setup.cfg (detailed style only).")
    p_ms.add_argument("--package", default=None, help="Package name for --from dir.")
    p_ms.add_argument("--output-dir", default=None, help="Output dir for --from wheel.")
    p_ms.add_argument("--force", action="store_true")
    p_ms.add_argument("--preview", action="store_true")
    p_ms.set_defaults(func=cmd_make_setup)

    # cargo-toml
    p_ct = sub.add_parser("cargo-toml", help="Generate Cargo.toml from Cargo.lock.")
    p_ct.add_argument("-i", "--input", default="Cargo.lock")
    p_ct.add_argument("-o", "--output", default="Cargo.toml")
    p_ct.add_argument("--root-name", default=None)
    p_ct.add_argument("--root-version", default="0.1.0")
    p_ct.add_argument("--preview", action="store_true")
    p_ct.set_defaults(func=cmd_cargo_toml)

    # dev
    p_dev = sub.add_parser("dev", help="Bootstrap dev environment.")
    p_dev.add_argument("path", nargs="?", default=".")
    p_dev.add_argument("--install-hooks", action="store_true", help="Install pre-commit hooks (requires pre-commit).")
    p_dev.set_defaults(func=cmd_dev)

    # new-script
    p_ns = sub.add_parser("new-script", help="Emit a Python script template.")
    p_ns.add_argument("path")
    p_ns.add_argument("--force", action="store_true")
    p_ns.set_defaults(func=cmd_new_script)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except SystemExit:
        raise
    except (FileNotFoundError, FileExistsError, ValueError, KeyError, RuntimeError, OSError) as exc:
        die(str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
