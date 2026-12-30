#!/data/data/com.termux/files/usr/bin/env python
"""
Scan .tar.gz / .whl / .zip archives under the current directory
(recursively) and report (or, with -a/--apply, move) "empty" /
"useless" ones into ./empty/ .

By default this is a DRY RUN: it prints what would be moved but
changes nothing.
Pass -a / --apply to actually move the archives.

Heuristics that flag an archive as useless: * invalid archive – cannot
be opened / truncated / not a tarball/zip * no files – archive
contains only dirs / symlinks * no .py files – nothing that could be a
real package * only setup.py – a lone setup.py with no code next to it
* all non-setup .py empty – every real .py file is 0 bytes /
whitespace * only metadata – README/LICENSE/PKG-INFO/pyproject.toml …
only * only compiled files – .pyc / __pycache__, no source * only
docs/tests/examples – no production code shipped * imports-only – .py
files parse but contain just imports, docstrings or `pass` * too small
– total uncompressed size below a threshold

"""

import argparse
import ast
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil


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


WORKERS = 4
MIN_ARCHIVE_BYTES = 300

TARGET_GLOBS = ("*.tar.gz", "*.whl", "*.zip")

METADATA_NAMES = {
    "PKG-INFO",
    "METADATA",
    "setup.cfg",
    "pyproject.toml",
    "setup.py",
    "MANIFEST.in",
    "requirements.txt",
    ".gitignore",
    ".gitattributes",
    "LICENSE",
    "LICENSE.txt",
    "LICENSE.md",
    "LICENSE.rst",
    "COPYING",
    "README",
    "README.md",
    "README.rst",
    "README.txt",
    "CHANGELOG",
    "CHANGELOG.md",
    "CHANGELOG.rst",
    "CHANGES",
    "CHANGES.md",
    "AUTHORS",
    "AUTHORS.md",
    "NOTICE",
    "TODO",
    "RECORD",
    "WHEEL",
}

NON_CODE_PREFIXES = (
    "docs/",
    "doc/",
    "examples/",
    "example/",
    "tests/",
    "test/",
    "testing/",
    "benchmarks/",
    "benchmark/",
)


class _Member:
    __slots__ = ("name", "size", "_read")

    def __init__(self, name, size, read):
        self.name = name
        self.size = size
        self._read = read

    def read(self) -> bytes:
        data = self._read()
        return data if data is not None else b""


class Archive:
    def __init__(self, path: Path):
        self.path = path
        lower = path.name.lower()
        if lower.endswith(".tar.gz"):
            self.kind = "tar"
        elif lower.endswith((".zip", ".whl")):
            self.kind = "zip"
        else:
            raise ValueError(f"unsupported archive: {path}")
        self._fh = None

    def __enter__(self):
        import tarfile
        import zipfile

        if self.kind == "tar":
            self._fh = tarfile.open(self.path, "r:gz")
        else:
            self._fh = zipfile.ZipFile(self.path, "r")
        return self

    def __exit__(self, *exc):
        if self._fh is not None:
            self._fh.close()
            self._fh = None

    def files(self):
        fh = self._fh
        if self.kind == "tar":
            for m in fh.getmembers():
                if not m.isfile():
                    continue

                yield _Member(m.name, m.size, lambda m=m, fh=fh: fh.extractfile(m).read())
        else:  # zip / whl
            for info in fh.infolist():
                if info.is_dir():
                    continue
                yield _Member(info.filename, info.file_size, lambda n=info.filename, fh=fh: fh.read(n))


def _is_py(member: _Member) -> bool:
    return member.name.endswith(".py")


def _basename(member: _Member) -> str:
    return member.name.replace("\\", "/").rsplit("/", 1)[-1]


def _check_no_files(members):
    if not members:
        return "no files in archive"
    return None


def _check_no_py(members):
    if not any(_is_py(m) for m in members):
        return "no .py files"
    return None


def _check_only_setup_py(members):
    py = [m for m in members if _is_py(m)]
    if len(py) == 1 and _basename(py[0]) == "setup.py":
        return "only setup.py"
    return None


def _check_all_non_setup_empty(members):
    py = [m for m in members if _is_py(m)]
    non_setup = [m for m in py if _basename(m) != "setup.py"]
    if not non_setup:
        return None
    for m in non_setup:
        if m.read().strip():
            return None
    return "all non-setup .py files are empty"


def _check_only_metadata(members):
    if not members:
        return None
    for m in members:
        base = _basename(m)
        if base in METADATA_NAMES:
            continue
        if _is_py(m) and not m.read().strip():
            continue
        return None
    return "only metadata files"


def _check_only_pyc(members):
    if any(_is_py(m) for m in members):
        return None
    has_compiled = any(m.name.endswith((".pyc", ".pyo")) or "__pycache__" in m.name for m in members)
    if has_compiled and all(m.name.endswith((".pyc", ".pyo")) or "__pycache__" in m.name for m in members):
        return "only compiled Python files"
    return None


def _check_only_docs_tests(members):
    if not members:
        return None
    for m in members:
        parts = m.name.split("/", 1)
        rel = parts[1] if len(parts) > 1 else parts[0]
        if rel.startswith(NON_CODE_PREFIXES):
            continue
        if "/" not in rel and rel in METADATA_NAMES:
            continue
        return None
    return "only docs/tests/examples"


def _py_is_trivial(src: str) -> bool:
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return False
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.Pass)):
            continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            continue
        return False
    return True


def _check_imports_only(members):
    py = [m for m in members if _is_py(m)]
    if not py:
        return None
    saw_non_empty = False
    for m in py:
        if _basename(m) == "setup.py":
            continue
        src = m.read().decode("utf-8", "replace")
        if not src.strip():
            continue
        if not _py_is_trivial(src):
            return None
        saw_non_empty = True
    if saw_non_empty:
        return "all .py files contain only imports/docstrings"
    return None


def _check_tiny(members):
    total = sum(m.size for m in members)
    if total < MIN_ARCHIVE_BYTES:
        return f"archive content too small ({total} bytes)"
    return None


_CHECKS = (
    _check_no_files,
    _check_no_py,
    _check_only_setup_py,
    _check_all_non_setup_empty,
    _check_only_metadata,
    _check_only_pyc,
    _check_only_docs_tests,
    _check_imports_only,
    _check_tiny,
)


def analyze(path: Path):
    import tarfile
    import zipfile

    try:
        with Archive(path) as ar:
            members = list(ar.files())
            for check in _CHECKS:
                reason = check(members)
                if reason:
                    return path, reason
            return path, None
    except (tarfile.TarError, zipfile.BadZipFile, OSError, EOFError, ValueError) as e:
        return path, f"invalid archive ({type(e).__name__})"


def _split_archive_name(name: str):
    lower = name.lower()
    for compound in (".tar.gz",):
        if lower.endswith(compound):
            return name[: -len(compound)], name[-len(compound) :]
    p = Path(name)
    return p.stem, p.suffix


def _unique_dest(directory: Path, name: str) -> Path:
    dest = directory / name
    if not dest.exists():
        return dest
    stem, suffix = _split_archive_name(name)
    i = 1
    while True:
        dest = directory / f"{stem}.{i}{suffix}"
        if not dest.exists():
            return dest
        i += 1


def parse_args():
    ap = argparse.ArgumentParser(
        description=(
            "Find empty/useless .tar.gz / .whl / .zip Python packages and (optionally) move them into ./empty/ ."
        )
    )
    ap.add_argument("-w", "--write", action="store_true", help="actually move the archives (default is dry-run)")
    return ap.parse_args()


def main():
    import multiprocessing as mp

    args = parse_args()

    cwd = Path.cwd()
    empty_dir = cwd / "empty"

    if args.write:
        empty_dir.mkdir(exist_ok=True)

    targets = sorted({
        p for pattern in TARGET_GLOBS for p in rglob(cwd, pattern) if p.is_file() and empty_dir not in p.parents
    })

    mode = "APPLY" if args.write else "DRY-RUN"
    print(f"[{mode}] scanning {len(targets)} archive(s) with {WORKERS} workers\n")

    matched = 0
    moved = 0

    with mp.Pool(WORKERS) as pool:
        for path, reason in pool.imap_unordered(analyze, targets, chunksize=1):
            if reason is None:
                continue
            matched += 1

            rel = path.relative_to(cwd)
            if not args.write:
                print(f"WOULD MOVE  [{reason}]  {rel}")
                continue

            dest = _unique_dest(empty_dir, path.name)
            try:
                shutil.move(str(path), str(dest))
            except OSError as e:
                print(f"! failed to move {rel}: {e}")
                continue
            moved += 1
            print(f"MOVED  [{reason}]  {rel}  ->  empty/{dest.name}")

    print()
    if args.write:
        print(f"Moved {moved} of {len(targets)} archives into {empty_dir}")
    else:
        print(f"Dry run: {matched} of {len(targets)} archives would be moved. Re-run with -a / --apply to do it.")


if __name__ == "__main__":
    raise SystemExit(main())
