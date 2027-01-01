#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement merge_reqs.py, a Termux requirements.txt generator that scans a directory tree (Python files, notebooks, extensionless scripts, and zip/whl/tar archives) for imports, filters them against stdlib/local/installed/pip-list knowledge, and writes requirements.txt, plus a metadata subcommand that harvests Requires-Dist lines from METADATA files.

## Goal

`scan` walks a root (default .), extracts import names via an AST or regex extractor, classifies them (imports, star-modules, dynamic __import__/importlib.import_module calls, relative imports), and writes either a filtered pip-package list ("requirements" format) or every non-relative import ("flat" format). `metadata` collects dependencies from distribution METADATA files and appends them (default) to an output file. Designed for offline Termux use with an optional pip package list on the sdcard.

## Interface

argparse: prog "merge_reqs.py", RawDescriptionHelpFormatter, epilog equal to the module docstring, global `-v/--verbose` (store_true), required subparsers (dest "command") `scan` and `metadata`. `main(argv: Optional[Sequence[str]] = None) -> int` runs args.func(args) and converts KeyboardInterrupt into "[!] interrupted" on stderr with exit 130. Expose `build_parser()`, `_dispatch_scan(args) -> int`, `run_scan(args) -> int`, `run_metadata(args) -> int`, `norm(name) -> str` (strip, lower, underscore to hyphen), `is_valid_module_name(name) -> bool` (identifier regex, no dunder names, not in the blocklist of pip/setuptools/wheel/distribute/easy_install/apt/apt_pkg/gi/dbus/__future__/__main__/__init__), `load_pip_packages(path) -> set[str]` (per line: strip comments, take the head before any of = ! < > ; [ space @ characters, normalize; missing file warns to stderr and yields empty), `load_mapping(path) -> dict[str, str]` (mod=pkg lines, comments ignored), `load_stdlib(source, extra_file) -> set[str]` (embedded fallback set plus sys.builtin_module_names and sys.stdlib_module_names per source choice, plus extra-file entries cut at the first dot), `looks_like_python_script(path) -> bool` (first 4 KiB: python shebang or an import/from token), `iter_candidate_files(root, ignore, include_archives=True, include_notebooks=True) -> Iterator[Path]`, `detect_local_modules(root, ignore) -> set[str]` (package dir names plus .py/.pyw stems except __init__.py), `extract_ast(source)`, `extract_regex(source)`, `extract_imports(source, extractor="ast")`, `process_path(path, extractor="ast")`, `_file_cache_key(path) -> (mtime, hash)` (xxhash xxh64 of the first 64 KiB plus the size, sha256 fallback), `load_cache`/`save_cache` (JSON, indent 2, sorted keys, OSError-safe), `filter_packages(imports, stdlib, local, pip_pkgs, mapping, installed, include_unknown) -> set[str]`.

scan flags: -d/--directory (default "."), -o/--output (default "requirements.txt"), -p/--pip-file (default "/sdcard/data/pip.txt"), -m/--mapping, --stdlib-file, --stdlib-source embedded/python/both (default both), --extractor ast/regex (default ast), --include-archives default on / --no-archives, --include-notebooks default on / --no-notebooks, --include-unknown, --check-installed, --pip-cmd (default "pip"), -j/--workers int default 1, --cache, --no-cache, --clear-cache, --format requirements/flat (default requirements), --dry-run, --ignore nargs="*" (default: common VCS/build/cache dirs including .git, __pycache__, .venv, venv, env, node_modules, build, dist, site-packages). metadata flags: -d (default "."), -o (default "/sdcard/requirements.txt"), --metadata-name (default "METADATA"), --append default on / --no-append, --ignore.

Result dictionaries always have the four keys imports, star_modules, dynamic, relative mapping to string sets.

## Behavior and Invariants

- Candidate selection: os.walk pruning ignored dir names and any *.egg-info dir; symlinks skipped; yields .py/.pyw, .ipynb when notebooks are included, archive suffixes (.zip .whl .tar .tar.gz .tgz .tar.xz .tar.bz2 .tar.zst) when archives are included, and extensionless files that look like Python scripts.
- Extraction (AST): Import and ImportFrom top-level segments; relative imports (level > 0) recorded as relative, never as packages; "from m import *" records m in star_modules; __import__("x") and importlib.import_module("x") calls with a constant string record dynamic imports. When parsing fails, only the dynamic-import regex pass runs. The regex extractor works line-by-line, cutting at the first "#", handling multi-name import lines and "from m import" lines, skipping __future__.
- Containers: notebooks are JSON with per-code-cell extraction; zip/whl members ending .py/.pyw are extracted (archive errors swallowed to an empty result); tar archives (including .tar.zst decompressed through zstandard's stream reader) contribute their .py/.pyw members. All archive/notebook failures degrade to empty results, never crash.
- Parallelism: with workers > 1 and multiple files, a multiprocessing Pool initialized per worker with the extractor and cache file processes paths via imap_unordered under a tqdm progress bar (tqdm missing degrades to plain iteration); otherwise serial in-process.
- Cache entries are keyed by resolved path storing mtime, content hash, and the JSON-ified result; a matching mtime and hash short-circuits re-extraction; the merged cache is saved after the scan when enabled. --clear-cache deletes the cache file and exits 0 before scanning.
- Filtering (requirements format): drop invalid names, stdlib matches, local modules, and (with --check-installed) installed packages from pip freeze output (name before ==, @, or [; comments and -e lines ignored; missing pip command warns and disables the check). A mapping entry replaces the reported name with the package name. With a pip list, only known packages are kept unless --include-unknown; without a pip list everything surviving the earlier filters is kept.
- Output: requirements format writes sorted (case-insensitive) package names one per line unless --dry-run prints them; flat format writes all imports minus relative ones sorted case-insensitively. Missing root directory exits 2 for both subcommands. metadata walks pruning only the ignore names, matches the metadata filename exactly, parses "Requires-Dist: " header lines for the requirement token, prints a count message, and appends (default) or overwrites the output.

## Constraints

- Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`.
- Stdlib: argparse, ast, collections (defaultdict), hashlib, json, os, pathlib, re, subprocess, sys, typing; lazily zipfile, tarfile, multiprocessing, xxhash, zstandard (only for .tar.zst).
- Third parties as used, all optional: tqdm (progress; identity fallback wrapper when missing), xxhash (cache hashing; hashlib.sha256 fallback on any failure), zstandard (ZstdDecompressor().stream_reader feeding tarfile.open(mode stream) for .tar.zst; when absent the archive is skipped with a warning). No other third-party deps.

## Known Issues

Two source defects with corrected behavior: (1) in _extract_from_tar the zstandard import happens before a try/except ImportError guard whose body is empty, so scanning a .tar.zst without zstandard installed raises instead of skipping; the fix guards the import itself and prints "[!] skipping {path}: zstandard not installed" to stderr, returning an empty result. (2) the global -v/--verbose flag is accepted but never consulted; it is part of the CLI contract but has no observable effect.
"""

from __future__ import annotations
import argparse
import ast
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Set, Tuple


try:
    from tqdm import tqdm as _tqdm
except Exception:  # pragma: no cover

    def _tqdm(iterable=None, **kwargs):  # type: ignore
        return iterable if iterable is not None else []


def _hash_bytes(data: bytes) -> str:
    import xxhash

    try:
        return xxhash.xxh64(data).hexdigest()
    except Exception:
        return hashlib.sha256(data).hexdigest()


DEFAULT_PIP_FILE = "/sdcard/data/pip.txt"
DEFAULT_CACHE_FILE = ".reqcache.json"
DEFAULT_IGNORE = [
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".ipynb_checkpoints",
    ".tox",
    ".eggs",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "build",
    "dist",
    "site-packages",
]

ARCHIVE_SUFFIXES = (".zip", ".whl", ".tar", ".tar.gz", ".tgz", ".tar.xz", ".tar.bz2", ".tar.zst")

_STDLIB_FALLBACK: set[str] = {
    "abc",
    "aifc",
    "argparse",
    "array",
    "ast",
    "asynchat",
    "asyncio",
    "asyncore",
    "atexit",
    "audioop",
    "base64",
    "bdb",
    "binascii",
    "binhex",
    "bisect",
    "builtins",
    "bz2",
    "cProfile",
    "calendar",
    "cgi",
    "cgitb",
    "chunk",
    "cmath",
    "cmd",
    "code",
    "codecs",
    "codeop",
    "collections",
    "colorsys",
    "compileall",
    "concurrent",
    "configparser",
    "contextlib",
    "contextvars",
    "copy",
    "copyreg",
    "crypt",
    "csv",
    "ctypes",
    "curses",
    "dataclasses",
    "datetime",
    "dbm",
    "decimal",
    "difflib",
    "dis",
    "distutils",
    "doctest",
    "dummy_thread",
    "dummy_threading",
    "email",
    "encodings",
    "ensurepip",
    "enum",
    "errno",
    "faulthandler",
    "fcntl",
    "filecmp",
    "fileinput",
    "fnmatch",
    "formatter",
    "fractions",
    "ftplib",
    "functools",
    "gc",
    "getopt",
    "getpass",
    "gettext",
    "glob",
    "graphlib",
    "grp",
    "gzip",
    "hashlib",
    "heapq",
    "hmac",
    "html",
    "http",
    "idlelib",
    "imaplib",
    "imghdr",
    "imp",
    "importlib",
    "inspect",
    "io",
    "ipaddress",
    "itertools",
    "json",
    "keyword",
    "lib2to3",
    "linecache",
    "locale",
    "logging",
    "lzma",
    "mailbox",
    "mailcap",
    "marshal",
    "math",
    "mimetypes",
    "mmap",
    "modulefinder",
    "msilib",
    "msvcrt",
    "multiprocessing",
    "netrc",
    "nis",
    "nntplib",
    "numbers",
    "operator",
    "optparse",
    "os",
    "ossaudiodev",
    "parser",
    "pathlib",
    "pdb",
    "pickle",
    "pickletools",
    "pipes",
    "pkgutil",
    "platform",
    "plistlib",
    "poplib",
    "posix",
    "posixpath",
    "pprint",
    "profile",
    "pstats",
    "pty",
    "pwd",
    "py_compile",
    "pyclbr",
    "pydoc",
    "queue",
    "quopri",
    "random",
    "re",
    "readline",
    "reprlib",
    "resource",
    "rlcompleter",
    "runpy",
    "sched",
    "secrets",
    "select",
    "selectors",
    "shelve",
    "shlex",
    "shutil",
    "signal",
    "site",
    "smtpd",
    "smtplib",
    "sndhdr",
    "socket",
    "socketserver",
    "spwd",
    "sqlite3",
    "ssl",
    "stat",
    "statistics",
    "string",
    "stringprep",
    "struct",
    "subprocess",
    "sunau",
    "symbol",
    "symtable",
    "sys",
    "sysconfig",
    "syslog",
    "tabnanny",
    "tarfile",
    "telnetlib",
    "tempfile",
    "termios",
    "test",
    "textwrap",
    "threading",
    "time",
    "timeit",
    "tkinter",
    "token",
    "tokenize",
    "tomllib",
    "trace",
    "traceback",
    "tracemalloc",
    "tty",
    "turtle",
    "turtledemo",
    "types",
    "typing",
    "unicodedata",
    "unittest",
    "urllib",
    "uu",
    "uuid",
    "venv",
    "warnings",
    "wave",
    "weakref",
    "webbrowser",
    "winreg",
    "winsound",
    "wsgiref",
    "xdrlib",
    "xml",
    "xmlrpc",
    "zipapp",
    "zipfile",
    "zipimport",
    "zlib",
    "zoneinfo",
    "__future__",
    "__main__",
}

_BLOCKLIST: set[str] = {
    "pip",
    "setuptools",
    "wheel",
    "distribute",
    "easy_install",
    "apt",
    "apt_pkg",
    "gi",
    "dbus",
    "__future__",
    "__main__",
    "__init__",
}


def norm(name: str) -> str:
    return name.strip().lower().replace("_", "-")


def is_valid_module_name(name: str) -> bool:
    if not name or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
        return False
    if name.startswith("__") and name.endswith("__"):
        return False
    return norm(name) not in {norm(b) for b in _BLOCKLIST}


def load_pip_packages(path: str | os.PathLike | None) -> set[str]:
    out: set[str] = set()
    if not path:
        return out
    p = Path(path)
    if not p.exists():
        print(f"[!] pip list not found: {p}", file=sys.stderr)
        return out
    with p.open(encoding="utf-8", errors="ignore") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue

            head = re.split(r"[=!<>;\[\s@]", line, maxsplit=1)[0].strip()
            if head:
                out.add(norm(head))
    print(f"[i] Loaded {len(out)} packages from {p}")
    return out


def load_mapping(path: str | os.PathLike | None) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path:
        return out
    p = Path(path)
    if not p.exists():
        print(f"[!] mapping file not found: {p}", file=sys.stderr)
        return out
    with p.open(encoding="utf-8", errors="ignore") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            mod, pkg = line.split("=", 1)
            out[norm(mod)] = pkg.strip()
    print(f"[i] Loaded {len(out)} module->package mappings")
    return out


def load_stdlib(source: str, extra_file: str | os.PathLike | None) -> set[str]:
    mods: set[str] = set()
    if source in ("embedded", "both"):
        mods |= _STDLIB_FALLBACK
    if source in ("python", "both"):
        mods |= set(sys.builtin_module_names)
        mods |= set(getattr(sys, "stdlib_module_names", ()))
    if extra_file:
        p = Path(extra_file)
        if p.exists():
            with p.open(encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#"):
                        mods.add(line.split(".", 1)[0])
    return mods


_SHEBANG_RE = re.compile(r"^#!.*python", re.IGNORECASE)


def looks_like_python_script(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            head = f.read(4096)
    except OSError:
        return False
    first = head.split(b"\n", 1)[0].decode("utf-8", "ignore")
    if _SHEBANG_RE.match(first):
        return True
    return bool(re.search(rb"\b(import|from)\b", head))


def iter_candidate_files(
    root: str | os.PathLike, ignore: Iterable[str], include_archives: bool = True, include_notebooks: bool = True
) -> Iterator[Path]:
    ignore_set = set(ignore)
    root_path = Path(root)
    for dirpath, dirnames, filenames in os.walk(root_path):
        dirnames[:] = [d for d in dirnames if d not in ignore_set and not d.endswith(".egg-info")]
        for name in filenames:
            p = Path(dirpath) / name
            if p.is_symlink():
                continue
            low = name.lower()
            if low.endswith((".py", ".pyw")):
                yield p
            elif include_notebooks and low.endswith(".ipynb"):
                yield p
            elif include_archives and low.endswith(ARCHIVE_SUFFIXES):
                yield p
            elif p.suffix == "" and looks_like_python_script(p):
                yield p


def detect_local_modules(root: str | os.PathLike, ignore: Iterable[str]) -> set[str]:
    local: set[str] = set()
    ignore_set = set(ignore)
    for dirpath, dirnames, filenames in os.walk(Path(root)):
        dirnames[:] = [d for d in dirnames if d not in ignore_set and not d.endswith(".egg-info")]
        if "__init__.py" in filenames:
            local.add(Path(dirpath).name)
        for name in filenames:
            if name.endswith((".py", ".pyw")) and name != "__init__.py":
                local.add(Path(name).stem)
    return {n for n in local if n}


# noqa: E731
_EMPTY_RESULT = lambda: {"imports": set(), "star_modules": set(), "dynamic": set(), "relative": set()}

_IMP_RE = re.compile(r"^\s*import\s+([A-Za-z0-9_.*\s,]+)")
_FROM_RE = re.compile(r"^\s*from\s+([A-Za-z0-9_.]+)\s+import")
_DYN_RE = re.compile(r'(?:import_module|__import__)\(\s*[\'"]([\w.]+)[\'"]\s*\)')


def extract_ast(source: str) -> dict[str, set[str]]:
    res = _EMPTY_RESULT()
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        for m in _DYN_RE.finditer(source):
            res["dynamic"].add(m.group(1).split(".", 1)[0])
        return res

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                res["imports"].add(alias.name.split(".", 1)[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                res["relative"].add(node.module.split(".", 1)[0] if node.module else ".")
                continue
            if node.module:
                if any(a.name == "*" for a in node.names):
                    res["star_modules"].add(node.module)
                else:
                    res["imports"].add(node.module.split(".", 1)[0])
        elif isinstance(node, ast.Call):
            fn = node.func
            # __import__("x")  /  importlib.import_module("x")
            if (
                isinstance(fn, ast.Name)
                and fn.id == "__import__"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                res["dynamic"].add(node.args[0].value.split(".", 1)[0])
            elif (
                isinstance(fn, ast.Attribute)
                and fn.attr == "import_module"
                and isinstance(fn.value, ast.Name)
                and fn.value.id == "importlib"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                res["dynamic"].add(node.args[0].value.split(".", 1)[0])
    return res


def extract_regex(source: str) -> dict[str, set[str]]:
    res = _EMPTY_RESULT()
    for line in source.splitlines():
        line = line.split("#", 1)[0].strip()
        m = _IMP_RE.match(line)
        if m:
            for part in m.group(1).split(","):
                part = part.strip().split()[0] if part.strip() else ""
                if part and part != "*":
                    res["imports"].add(part.split(".", 1)[0])
        m = _FROM_RE.match(line)
        if m:
            mod = m.group(1).strip()
            if mod and mod != "__future__":
                res["imports"].add(mod.split(".", 1)[0])
    return res


def extract_imports(source: str, extractor: str = "ast") -> dict[str, set[str]]:
    if extractor == "regex":
        return extract_regex(source)
    return extract_ast(source)


def _merge_into(dst: dict[str, set[str]], src: dict[str, set[str]]) -> None:
    for k in dst:
        dst[k] |= src.get(k, set())


def _extract_from_notebook(text: str, extractor: str) -> dict[str, set[str]]:
    res = _EMPTY_RESULT()
    try:
        nb = json.loads(text)
    except json.JSONDecodeError:
        return res
    for cell in nb.get("cells", []):
        if cell.get("cell_type") != "code":
            continue
        src = "".join(cell.get("source", []))
        _merge_into(res, extract_imports(src, extractor))
    return res


def _extract_from_zip(path: Path, extractor: str) -> dict[str, set[str]]:
    import zipfile

    res = _EMPTY_RESULT()
    try:
        with zipfile.ZipFile(path) as zf:
            for info in zf.namelist():
                if not info.endswith((".py", ".pyw")):
                    continue
                try:
                    text = zf.read(info).decode("utf-8", "ignore")
                except Exception:
                    continue
                _merge_into(res, extract_imports(text, extractor))
    except Exception:
        pass
    return res


def _extract_from_tar(path: Path, extractor: str) -> dict[str, set[str]]:
    import tarfile
    import zstandard

    res = _EMPTY_RESULT()
    low = path.name.lower()
    if low.endswith(".tar.zst"):
        try:
            pass
        except ImportError:
            print(f"[!] skipping {path}: zstandard not installed", file=sys.stderr)
            return res
        try:
            with path.open("rb") as fh:
                dctx = zstandard.ZstdDecompressor()
                with dctx.stream_reader(fh) as reader:
                    with tarfile.open(fileobj=reader, mode="r|") as tf:
                        for m in tf:
                            if m.isfile() and m.name.endswith((".py", ".pyw")):
                                f = tf.extractfile(m)
                                if not f:
                                    continue
                                _merge_into(res, extract_imports(f.read().decode("utf-8", "ignore"), extractor))
        except Exception:
            pass
        return res

    try:
        with tarfile.open(path, "r:*") as tf:
            for m in tf:
                if m.isfile() and m.name.endswith((".py", ".pyw")):
                    f = tf.extractfile(m)
                    if not f:
                        continue
                    _merge_into(res, extract_imports(f.read().decode("utf-8", "ignore"), extractor))
    except Exception:
        pass
    return res


def process_path(path: str | os.PathLike, extractor: str = "ast") -> dict[str, set[str]]:
    p = Path(path)
    low = p.name.lower()
    if p.suffix in (".py", ".pyw") or (p.suffix == "" and p.is_file()):
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return _EMPTY_RESULT()
        return extract_imports(text, extractor)
    if low.endswith(".ipynb"):
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return _EMPTY_RESULT()
        return _extract_from_notebook(text, extractor)
    if low.endswith((".zip", ".whl")):
        return _extract_from_zip(p, extractor)
    if low.endswith(ARCHIVE_SUFFIXES):
        return _extract_from_tar(p, extractor)
    return _EMPTY_RESULT()


def _file_cache_key(path: Path) -> tuple[float, str]:
    try:
        st = path.stat()
        with path.open("rb") as f:
            head = f.read(65536)
        return st.st_mtime, _hash_bytes(head + str(st.st_size).encode())
    except OSError:
        return 0.0, "0"


def load_cache(path: Path) -> dict[str, Any]:
    try:
        with path.open(encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_cache(path: Path, data: dict[str, Any]) -> None:
    try:
        with path.open("w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)
    except OSError:
        pass


def _result_to_json(res: dict[str, set[str]]) -> dict[str, list[str]]:
    return {k: sorted(v) for k, v in res.items()}


def _result_from_json(obj: dict[str, list[str]]) -> dict[str, set[str]]:
    return {k: set(v) for k, v in obj.items()}


_WORKER_STATE: dict[str, Any] = {}


def _init_worker(extractor: str, cache_file: Optional[str]) -> None:
    _WORKER_STATE["extractor"] = extractor
    _WORKER_STATE["cache_file"] = cache_file
    if cache_file and Path(cache_file).exists():
        _WORKER_STATE["cache"] = load_cache(Path(cache_file))
    else:
        _WORKER_STATE["cache"] = {}


def _worker_one(path_str: str) -> tuple[str, dict[str, set[str]]]:
    extractor = _WORKER_STATE.get("extractor", "ast")
    cache = _WORKER_STATE.get("cache") or {}
    p = Path(path_str)
    key = str(p.resolve())
    if cache:
        entry = cache.get(key)
        if entry:
            try:
                mtime, h = _file_cache_key(p)
                if entry.get("mtime") == mtime and entry.get("hash") == h:
                    return path_str, _result_from_json(entry.get("result", {}))
            except Exception:
                pass
    return path_str, process_path(p, extractor)


def filter_packages(
    imports: set[str],
    stdlib: set[str],
    local: set[str],
    pip_pkgs: set[str],
    mapping: dict[str, str],
    installed: Optional[set[str]],
    include_unknown: bool,
) -> set[str]:
    out: set[str] = set()
    stdlib_n = {norm(s) for s in stdlib}
    local_n = {norm(l) for l in local}
    pip_n = {norm(p) for p in pip_pkgs}
    installed_n = {norm(p) for p in installed} if installed else None

    for imp in imports:
        if not imp or not is_valid_module_name(imp):
            continue
        n = norm(imp)
        if n in stdlib_n or imp in stdlib:
            continue
        if n in local_n or imp in local:
            continue
        if installed_n and n in installed_n:
            continue

        target = mapping.get(n) or mapping.get(imp)
        cand_n = norm(target) if target else n

        if pip_n:
            if cand_n in pip_n or n in pip_n:
                out.add(target if target else imp)
            elif include_unknown:
                out.add(target if target else imp)
        else:
            out.add(target if target else imp)
    return out


def run_scan(args: argparse.Namespace) -> int:
    import multiprocessing as mp

    root = Path(args.directory).resolve()
    if not root.exists():
        print(f"[!] directory not found: {root}", file=sys.stderr)
        return 2

    print("[i] Loading resources...")
    pip_pkgs = load_pip_packages(args.pip_file)
    mapping = load_mapping(args.mapping)
    stdlib = load_stdlib(args.stdlib_source, args.stdlib_file)

    print(f"[i] Scanning {root} (stdlib={len(stdlib)} modules)")
    files = list(
        iter_candidate_files(
            root, ignore=args.ignore, include_archives=args.include_archives, include_notebooks=args.include_notebooks
        )
    )
    print(f"[i] Found {len(files)} candidate files")
    if not files:
        print("[!] nothing to scan")
        return 0

    local = detect_local_modules(root, args.ignore)
    print(f"[i] Detected {len(local)} local modules")

    installed: Optional[set[str]] = None
    if args.check_installed:
        installed = _pip_freeze(args.pip_cmd)
        if installed is not None:
            print(f"[i] {len(installed)} packages installed via `{args.pip_cmd} freeze`")

    cache: dict[str, Any] = {}
    cache_path = Path(args.cache) if args.cache else None
    if cache_path and not args.no_cache and cache_path.exists():
        cache = load_cache(cache_path)
        print(f"[i] Loaded cache ({len(cache)} entries)")

    results: list[tuple[str, dict[str, set[str]]]] = []
    workers = max(1, args.workers)
    if workers > 1 and len(files) > 1:
        with mp.Pool(
            workers,
            initializer=_init_worker,
            initargs=(args.extractor, str(cache_path) if cache_path and not args.no_cache else None),
        ) as pool:
            it = pool.imap_unordered(_worker_one, [str(f) for f in files])
            for item in _tqdm(it, total=len(files), desc="Processing"):
                results.append(item)
    else:
        _init_worker(args.extractor, str(cache_path) if cache_path else None)
        for f in _tqdm(files, desc="Processing"):
            results.append(_worker_one(str(f)))

    all_imports: set[str] = set()
    all_relative: set[str] = set()
    for _, res in results:
        all_imports |= res.get("imports", set())
        all_imports |= {d.split(".", 1)[0] for d in res.get("dynamic", set())}
        all_relative |= res.get("relative", set())

    print(f"[i] {len(all_imports)} unique imports found")

    filtered = filter_packages(
        imports=all_imports - all_relative,
        stdlib=stdlib,
        local=local,
        pip_pkgs=pip_pkgs,
        mapping=mapping,
        installed=installed,
        include_unknown=args.include_unknown,
    )

    if args.format == "flat":
        flat = sorted(all_imports - all_relative, key=str.lower)
        _write_lines(args.output, flat)
        print(f"[✓] Wrote {len(flat)} imports to {args.output} (flat)")
    else:
        pkgs = sorted(filtered, key=str.lower)
        if args.dry_run:
            print(f"[dry-run] Would write {len(pkgs)} packages:")
            for p in pkgs:
                print("   ", p)
        else:
            _write_lines(args.output, pkgs)
            print(f"[✓] Wrote {len(pkgs)} packages to {args.output}")

    if cache_path and not args.no_cache:
        for path_str, res in results:
            p = Path(path_str)
            try:
                mtime, h = _file_cache_key(p)
            except Exception:
                mtime, h = 0.0, "0"
            cache[str(p.resolve())] = {"mtime": mtime, "hash": h, "result": _result_to_json(res)}
        save_cache(cache_path, cache)
    return 0


def _write_lines(path: str | os.PathLike, lines: Sequence[str]) -> None:
    with Path(path).open("w", encoding="utf-8") as f:
        for line in lines:
            f.write(f"{line}\n")


def _pip_freeze(pip_cmd: str) -> Optional[set[str]]:
    try:
        proc = subprocess.run([pip_cmd, "freeze"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    except FileNotFoundError:
        print(f"[!] `{pip_cmd}` not found; skipping installed check", file=sys.stderr)
        return None
    out: set[str] = set()
    for raw in proc.stdout.splitlines():
        line = raw.decode("utf-8", "ignore").strip()
        if not line or line.startswith(("#", "-e")):
            continue
        name = line.split("==")[0].split("@")[0].split("[")[0].strip()
        if name:
            out.add(norm(name))
    return out


_METADATA_RE = re.compile(r"^Requires-Dist:\s*([^\s;]+)")


def _parse_metadata(path: Path) -> list[str]:
    reqs: list[str] = []
    try:
        with path.open(encoding="utf-8", errors="ignore") as f:
            for line in f:
                m = _METADATA_RE.match(line)
                if m:
                    reqs.append(m.group(1))
    except OSError:
        pass
    return reqs


def run_metadata(args: argparse.Namespace) -> int:
    root = Path(args.directory).resolve()
    if not root.exists():
        print(f"[!] directory not found: {root}", file=sys.stderr)
        return 2

    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in set(args.ignore)]
        for name in filenames:
            if name == args.metadata_name:
                found.extend(_parse_metadata(Path(dirpath) / name))

    if not found:
        print("No dependencies found in METADATA files.")
        return 0

    out = Path(args.output)
    mode = "a" if args.append else "w"
    with out.open(mode, encoding="utf-8") as f:
        for r in found:
            f.write(r + "\n")
    print(f"[✓] {len(found)} requirements {'appended to' if args.append else 'written to'} {out}")
    return 0


def _add_common_ignore(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--ignore",
        nargs="*",
        default=list(DEFAULT_IGNORE),
        help="Directories to skip (default: common VCS/build/cache dirs)",
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="merge_reqs.py",
        description="Unified requirements.txt generator (merges 10 scripts).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("-v", "--verbose", action="store_true", help="Verbose logging")

    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("scan", help="Scan a tree for imports and write requirements.")
    s.add_argument("-d", "--directory", default=".", help="Root directory (default: .)")
    s.add_argument("-o", "--output", default="requirements.txt", help="Output file (default: requirements.txt)")
    s.add_argument(
        "-p", "--pip-file", default=DEFAULT_PIP_FILE, help=f"Offline pip package list (default: {DEFAULT_PIP_FILE})"
    )
    s.add_argument("-m", "--mapping", default=None, help="module=package mapping file (optional)")
    s.add_argument("--stdlib-file", default=None, help="Extra stdlib names file (optional)")
    s.add_argument(
        "--stdlib-source",
        choices=["embedded", "python", "both"],
        default="both",
        help="Where to get stdlib list (default: both)",
    )
    s.add_argument(
        "--extractor", choices=["ast", "regex"], default="ast", help="Import extraction strategy (default: ast)"
    )
    s.add_argument(
        "--include-archives",
        dest="include_archives",
        action="store_true",
        default=True,
        help="Scan .zip/.whl/.tar.* archives (default: on)",
    )
    s.add_argument("--no-archives", dest="include_archives", action="store_false", help="Do not scan archives")
    s.add_argument(
        "--include-notebooks",
        dest="include_notebooks",
        action="store_true",
        default=True,
        help="Scan .ipynb notebooks (default: on)",
    )
    s.add_argument("--no-notebooks", dest="include_notebooks", action="store_false", help="Do not scan notebooks")
    s.add_argument("--include-unknown", action="store_true", help="Include packages not in the pip list")
    s.add_argument("--check-installed", action="store_true", help="Skip packages already installed (pip freeze)")
    s.add_argument("--pip-cmd", default="pip", help="Command used for the installed-check (default: pip)")
    s.add_argument("-j", "--workers", type=int, default=1, help="Parallel workers (default: 1)")
    s.add_argument("--cache", default=None, help=f"Enable cache file (e.g. {DEFAULT_CACHE_FILE})")
    s.add_argument("--no-cache", action="store_true", help="Disable cache even if --cache is set")
    s.add_argument("--clear-cache", action="store_true", help="Delete the cache file and exit")
    s.add_argument(
        "--format",
        choices=["requirements", "flat"],
        default="requirements",
        help="Output format: 'requirements' (filtered) or 'flat' (every non-stdlib import; imz3.py style)",
    )
    s.add_argument("--dry-run", action="store_true", help="Print the result but do not write anything")
    _add_common_ignore(s)
    s.set_defaults(func=_dispatch_scan)

    md = sub.add_parser("metadata", help="Extract Requires-Dist lines from METADATA files.")
    md.add_argument("-d", "--directory", default=".", help="Root directory")
    md.add_argument(
        "-o", "--output", default="/sdcard/requirements.txt", help="Output file (default: /sdcard/requirements.txt)"
    )
    md.add_argument("--metadata-name", default="METADATA", help="Filename to search for (default: METADATA)")
    md.add_argument(
        "--append",
        dest="append",
        action="store_true",
        default=True,
        help="Append to the output file (default: on, matches reqr.py)",
    )
    md.add_argument("--no-append", dest="append", action="store_false", help="Overwrite the output file")
    _add_common_ignore(md)
    md.set_defaults(func=run_metadata)

    return p


def _dispatch_scan(args: argparse.Namespace) -> int:
    if args.clear_cache:
        if args.cache and Path(args.cache).exists():
            Path(args.cache).unlink()
            print(f"[i] Cache cleared: {args.cache}")
        return 0
    return run_scan(args)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\n[!] interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
