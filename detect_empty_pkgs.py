#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI tool that recursively scans .tar.gz, .whl and .zip Python package archives under the current directory, flags useless/empty ones by a battery of heuristics, and prints a dry-run report or (with -w) moves them into ./empty/.

## Goal
Find broken or content-free package archives sitting in a downloads/workspace directory on Android/Termux. Default mode is a DRY RUN: it reports what would move. With -w/--write it actually moves flagged archives into ./empty/ (creating it), using collision-free destination names. Analysis happens in a process pool; archives are never extracted to disk (member content is read in memory only).

## Interface
Constants (part of the contract): WORKERS = 4 (pool size); MIN_ARCHIVE_BYTES = 300 (total uncompressed size threshold); TARGET_GLOBS = ("*.tar.gz", "*.whl", "*.zip"); METADATA_NAMES (set of metadata filenames such as PKG-INFO, METADATA, setup.cfg, pyproject.toml, setup.py, MANIFEST.in, requirements.txt, LICENSE variants, README variants, CHANGELOG/CHANGES variants, AUTHORS, NOTICE, TODO, RECORD, WHEEL, .gitignore, .gitattributes); NON_CODE_PREFIXES (tuple: docs/, doc/, examples/, example/, tests/, test/, testing/, benchmarks/, benchmark/).

Functions and classes:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walker; skips symlinks and a heavy-dir set (.git, caches, venvs, node_modules, site-packages, dist, build, target, IDE dirs, .gradle); slash-containing patterns delegate to Path.rglob; unreadable dirs are skipped.
- class _Member: archive member facade with attributes name (str, always "/"-separated) and size (int, uncompressed) and method read() -> bytes (a None from the underlying reader becomes empty bytes).
- class Archive(path: Path): context manager; kind is "tar" for names ending .tar.gz (opened r:gz) and "zip" for .zip/.whl (ZipFile); any other suffix raises ValueError. files() yields _Member objects for regular-file tar members and non-directory zip entries only, so directory and symlink entries never reach the checks.
- Check functions, each taking the member list and returning a reason string or None: no files at all ("no files in archive"); no .py members ("no .py files"); exactly one .py and it is setup.py ("only setup.py"); non-setup .py files all whitespace-only ("all non-setup .py files are empty"); only metadata files or empty .py files ("only metadata files"); no .py but everything is .pyc/.pyo/inside __pycache__ ("only compiled Python files"); everything under a docs/tests prefix or a top-level metadata name ("only docs/tests/examples"); all non-empty non-setup .py files trivial ("all .py files contain only imports/docstrings"); total size under threshold ("archive content too small ({total} bytes)").
- _py_is_trivial(src: str) -> bool: AST-parse the source; True when every top-level statement is an import, a pass, or a string-literal expression (docstring); a SyntaxError makes it False (non-trivial).
- analyze(path: Path) -> tuple[Path, str | None]: run checks in the fixed order above; the first non-None reason wins; an archive that cannot be opened/read (tar errors, bad zip, OSError, EOFError, ValueError) yields the reason "invalid archive ({exception type name})". analyze must be importable/picklable for multiprocessing (top-level function; tarfile/zipfile imported lazily inside).
- _split_archive_name(name: str) -> (stem, suffix): treats ".tar.gz" as one compound suffix, else uses Path.stem/suffix.
- _unique_dest(directory: Path, name: str) -> Path: directory/name if free, else stem.1suffix, stem.2suffix, ... incrementing until free.
- parse_args(), main().

CLI: argparse, prog default, single flag -w/--write (action store_true) meaning "actually move the archives (default is dry-run)". No positionals; scan root is always the current directory. Entry raises SystemExit(main()).

## Behavior and Invariants
- Target selection: union of the three target globs over rglob(cwd), deduplicated via a set, sorted, keeping only regular files, and excluding any path under ./empty/ (so re-runs do not re-scan moved archives).
- If write mode, ./empty/ is created up front (exist_ok). Startup banner: "[APPLY]" or "[DRY-RUN]" plus "scanning {n} archive(s) with 4 workers" and a blank line.
- Analysis runs in a multiprocessing Pool of WORKERS with imap_unordered and chunksize 1; results are processed in completion order, so output ordering is nondeterministic.
- For each flagged archive: dry-run prints "WOULD MOVE  [{reason}]  {relative path}" and touches nothing. Write mode computes a unique destination in ./empty/, moves with shutil.move; on OSError prints "! failed to move {rel}: {e}" and continues; success prints "MOVED  [{reason}]  {rel}  ->  empty/{dest.name}". Unflagged archives print nothing.
- Final summary after a blank line: write mode "Moved {moved} of {total} archives into {empty_dir}"; dry run "Dry run: {matched} of {total} archives would be moved. Re-run with -w / --write to do it."
- Edge cases: no archives -> banner with 0 and just the summary; zero-byte or truncated archives are reported as invalid, not moved into a crash; corrupt tar inside a .zip-named file is caught by the archive-type dispatch; member reads use lazy single reads so checks that short-circuit skip work; checks that inspect content tolerate empty members by skipping them.
- Empty archives (dirs/symlinks only) surface as "no files in archive" because non-regular members are filtered before the checks.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python. No from __future__ import annotations (this module does not use it).
- Stdlib only: argparse, ast, fnmatch, os, pathlib, shutil, tarfile, zipfile, multiprocessing. tarfile/zipfile are imported lazily inside the Archive context manager and analyze; multiprocessing is imported lazily inside main. Keep this lazy-import layout (keeps worker startup cheap and avoids importing archive machinery when scanning nothing).
- Keep the member-facade design (name/size/read closure) rather than passing raw archive handles to checks; keep checks as a fixed ordered tuple so reason priority is stable.
- Move with shutil.move and collision-free unique destinations; never overwrite an existing file in ./empty/.

## Known Issues
- The module docstring and the dry-run summary text originally referred to a flag "-a/--apply" that does not exist; the real flag is "-w/--write". Implement -w/--write and make the dry-run summary tell users to re-run with -w / --write.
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
