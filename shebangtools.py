#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement shebang_tool, a Termux CLI that inspects, normalizes, adds, removes, and renames interpreter shebang lines across source trees, with nine subcommands that process files in a process pool.

## Goal
Keep Termux Python/shell scripts runnable: report files with more than one shebang, rewrite .sh shebangs to the Termux bash interpreter, add or fix Termux Python shebangs (with a cv2-aware variant), rename files so their extension matches their shebang, strip shebangs from .py files, and convert Termux-style python shebangs to portable "#!/usr/bin/env python(3)".

## Interface
Constants: TERMUX_PREFIX = "/data/data/com.termux/files/usr"; DEFAULT_SHEBANG_FIX = "#!/data/data/com.termux/usr"; DEFAULT_SHEBANG_ADD = "#!" + TERMUX_PREFIX + "/bin/env python"; DEFAULT_SHEBANG_SH = "#!" + TERMUX_PREFIX + "/bin/bash". _TERMUX_PY_SHEBANGS: exact-match set of Termux python first lines (bin/python, bin/python3, bin/python3.13, bin/python3.14, env python, env python3). _SHEBANG_TO_EXT: substring map interpreter name to extension (python, python3, python2 -> .py; bash, sh, zsh, ksh, dash -> .sh). _RENAME_PATTERNS: ordered (anchored first-line pattern, extension) pairs covering Termux-prefixed and generic shebangs for python (.py), sh/bash-style shells (.sh), node (.js), ruby (.rb), perl (.pl), lua (.lua), php (.php), Rscript (.r), fish (.fish), awk (.awk), sed (.sed); matched with re.match in list order, first hit wins. _PY_SKIP_EXT: compiled IGNORECASE patterns excluding docs, config, web, image, media, office, archive, binary/library, and compiled-python suffixes from Python detection. _PY_SPECIAL_STEMS: {"setup", "manage", "app", "wsgi", "asgi", "test", "conftest", "requirements", "main", "cli", "run"} — names probed for Python content. _PY_INDICATOR: compiled MULTILINE content heuristics — top-level import/from lines, def with name and open paren, class with colon or paren, a __name__ == "__main__" guard, or a python shebang line.

Functions: rglob(root, pattern="*", skip_dirs=None) — os.scandir-based recursive fnmatch walk that never follows symlinks, prunes _RGLIB_SKIP_DIRS (default), returns list[Path]; patterns containing a slash delegate to pathlib rglob. _gather(paths, exts=None) -> list[Path] — keep files directly, recurse into directories applying a normalized extension set (lowercased, leading dot ensured), print "Not found: X" to stderr for nonexistent paths, return a sorted deduplicated list. _count_shebang_lines(path) -> int (utf-8 ignore-errors read; 0 on OSError). _read_first_line(path) -> Optional[str]. _looks_like_python(path) -> bool — 512-byte head; True when the shebang first line mentions python, else when any _PY_INDICATOR matches. _iter_python_files(root) -> Iterator[Path] — yield .py files plus special-stem and extensionless files that look like Python; skip _PY_SKIP_EXT matches and symlinks. _unique_target(src, new_ext) -> Optional[Path] — stem+ext candidate deduped with _1, _2 suffixes; None when it equals the source. _do_rename(src, new_ext, verbose) -> Optional[Path] — os.rename with error print on OSError. _detect_ext_simple(path) -> Optional[str] — first line must be a shebang; interpreter token taken after "/env " or as the path basename, matched by substring against _SHEBANG_TO_EXT. _match_shebang_broad(line) -> Optional[str].

Workers (top-level, pool-picklable): _worker_fix_sh(path_str, shebang) -> str; _worker_fix_python(path_str, shebang, cv2_shebang) -> tuple[str, bool, Optional[str], str] (path, changed, reason, status in {"skipped","unchanged","added","updated","error"}); _worker_rm(path_str) -> str; _should_add_python(path) -> bool; _worker_add_python(path_str, shebang) -> str; _convert_to_cloud(path_str) -> tuple[str, bool, Optional[str]]. Handlers _cmd_check_double/_cmd_check/_cmd_fix_sh/_cmd_fix_ext/_cmd_fix/_cmd_rename/_cmd_rm/_cmd_add/_cmd_to_cloud(args) -> int; _build_parser() -> argparse.ArgumentParser; main(argv: Optional[Sequence[str]] = None) -> int.

CLI: prog "shebang_tool", subparsers dest "cmd" required. Every subcommand takes positional paths (nargs "*"; empty means the current directory). fix-sh: -s/--shebang default DEFAULT_SHEBANG_SH. fix-ext: -d/--dry-run and -v/--verbose store_true. fix: -S/--shebang and -c/--cv2-shebang, both default DEFAULT_SHEBANG_FIX. rename: -D/--dry-run. add: --shebang default DEFAULT_SHEBANG_ADD with a short alias that must not conflict with help (see Known Issues). Exit codes: 0 normally; 1 when fix or to-cloud gets a non-directory root; fix also 1 when any worker errored.

## Behavior and Invariants
dh usage: MAX_WORKERS is the process-pool size; atomic_write(path, data, encoding="utf-8") writes bytes or str via temp-file-plus-replace. fix-sh, fix, rm, add, to-cloud run their workers in a ProcessPoolExecutor(max_workers=MAX_WORKERS) and print each non-empty returned message in submission order.

check-double and check are read-only: gather .py files (check-double skips symlinks) and report files whose count of "#!" lines exceeds 1; check prints "path has 2 shebang" per hit and ends with "Done. Updated N files." (wording is historical; nothing is modified). fix-sh gathers .sh files ("No .sh files found." when empty), then per file rewrites in place via open-read-modify-truncate (not atomic): replace the first line when it is a shebang, else insert the shebang plus a blank line at the top; keep a blank line after the shebang when the next line is non-empty; chmod 0o755 when "bin" is a path component (errors suppressed). fix-ext gathers all files, detects the shebang-derived extension, skips unrecognized shebangs and already-correct extensions (counted skipped), prints "WOULD RENAME:old->new" under --dry-run else renames, and prints a Renamed/Would-rename plus Skipped summary. fix resolves the first path as root (must be a directory), collects Python files via _iter_python_files, and per file: symlinks skipped; files importing cv2 (import or from at line start) get the cv2 shebang, others the plain shebang; no shebang -> prepended via atomic_write ("added"); non-Python shebang -> skipped; identical first line -> "unchanged"; else line 0 replaced via atomic_write ("updated"); results tally into updated/added/symlink/non-python/unchanged/errors buckets, printed as lists plus a summary, exit 1 on errors. rename walks only direct non-hidden child files of its root, matches first lines against _RENAME_PATTERNS, prints unrecognized shebangs (truncated to 50 chars) as unknown, skips files whose suffix already matches, and renames (or dry-run reports) the rest with a summary. rm gathers .py files and per file drops the first line only when it starts with "#!/" (atomic rewrite; failures silent). add walks all non-symlink files under root: _should_add_python rejects empty files, __init__.py, and symlinks; .py files always qualify; others qualify when their first line is a python shebang or the first non-comment non-blank line starts with import/from/class/def; qualifying files without a shebang get the shebang plus blank line inserted only when the file contains code; files already having a shebang get line 0 replaced; writes are in-place with truncate, chmod 0o755 under a bin component; non-qualifying files yield no output. to-cloud validates its root, gathers "*.py" via rglob, and per file: files whose exact first line is in _TERMUX_PY_SHEBANGS are rewritten via atomic_write to "#!/usr/bin/env python3" when the old line contains python3 else "#!/usr/bin/env python"; others are skipped with reason "No shebang found" or "Not a Termux shebang"; prints per-file results and a success/skip/failure/total summary.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations". Stdlib: argparse, contextlib (suppress), fnmatch.fnmatchcase, os, pathlib, re, sys, typing; concurrent.futures.ProcessPoolExecutor imported inside the commands that need it. External: dh providing MAX_WORKERS (int) and atomic_write(path, data, encoding="utf-8") as an atomic temp-plus-replace write. No other third-party modules.

## Known Issues
- The add subcommand originally declared its --shebang option with the short flag -h, which collides with argparse's automatic help option, so building the parser raised a conflicting-option error for every invocation. Implement --shebang with a non-conflicting short alias (for example -s, matching fix-sh) and default DEFAULT_SHEBANG_ADD.
- _TERMUX_PY_SHEBANGS listed the python3.14 shebang twice; keep set semantics, the duplicate is harmless.
"""

from __future__ import annotations
import argparse
import contextlib
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Any, Iterator, Optional, Sequence

from dh import MAX_WORKERS, atomic_write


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


TERMUX_PREFIX: str = "/data/data/com.termux/files/usr"
DEFAULT_SHEBANG_FIX: str = "#!/data/data/com.termux/usr"
DEFAULT_SHEBANG_ADD: str = f"#!{TERMUX_PREFIX}/bin/env python"
DEFAULT_SHEBANG_SH: str = f"#!{TERMUX_PREFIX}/bin/bash"
_TERMUX_PY_SHEBANGS: set[str] = {
    f"#!{TERMUX_PREFIX}/bin/python",
    f"#!{TERMUX_PREFIX}/bin/python3.14",
    f"#!{TERMUX_PREFIX}/bin/python3.13",
    f"#!{TERMUX_PREFIX}/bin/python3.14",
    f"#!{TERMUX_PREFIX}/bin/python3",
    f"#!{TERMUX_PREFIX}/bin/env python",
    f"#!{TERMUX_PREFIX}/bin/env python3",
}
_SHEBANG_TO_EXT: dict[str, str] = {
    "python": ".py",
    "python3": ".py",
    "python2": ".py",
    "bash": ".sh",
    "sh": ".sh",
    "zsh": ".sh",
    "ksh": ".sh",
    "dash": ".sh",
}
_RENAME_PATTERNS: list[tuple[Any, ...]] = [
    (r"#!/data/data/com.termux/files/usr/bin/python3?", ".py"),
    (r"#!/data/data/com.termux/files/usr/bin/python3.14?", ".py"),
    (r"#!/data/data/com.termux/files/usr/bin/python3.14?", ".py"),
    (r"#!/data/data/com.termux/files/usr/bin/env python3?", ".py"),
    (r"#!/usr/bin/env python", ".py"),
    (r"#!/usr/bin/python", ".py"),
    (r"#!/data/data/com.termux/files/usr/bin/env sh", ".sh"),
    (r"#!/data/data/com.termux/files/usr/bin/bash", ".sh"),
    (r"#!/data/data/com.termux/files/usr/bin/sh", ".sh"),
    (r"#!/data/data/com.termux/files/usr/bin/env bash", ".sh"),
    (r"#!/usr/bin/env bash", ".sh"),
    (r"#!/bin/bash", ".sh"),
    (r"#!/bin/sh", ".sh"),
    (r"#!/data/data/com.termux/files/usr/bin/node", ".js"),
    (r"#!/data/data/com.termux/files/usr/bin/env node", ".js"),
    (r"#!/usr/bin/env node", ".js"),
    (r"#!/usr/bin/node", ".js"),
    (r"#!/data/data/com.termux/files/usr/bin/ruby", ".rb"),
    (r"#!/data/data/com.termux/files/usr/bin/env ruby", ".rb"),
    (r"#!/usr/bin/env ruby", ".rb"),
    (r"#!/usr/bin/ruby", ".rb"),
    (r"#!/data/data/com.termux/files/usr/bin/perl", ".pl"),
    (r"#!/data/data/com.termux/files/usr/bin/env perl", ".pl"),
    (r"#!/usr/bin/env perl", ".pl"),
    (r"#!/usr/bin/perl", ".pl"),
    (r"#!/data/data/com.termux/files/usr/bin/lua", ".lua"),
    (r"#!/data/data/com.termux/files/usr/bin/env lua", ".lua"),
    (r"#!/usr/bin/env lua", ".lua"),
    (r"#!/usr/bin/lua", ".lua"),
    (r"#!/data/data/com.termux/files/usr/bin/php", ".php"),
    (r"#!/data/data/com.termux/files/usr/bin/env php", ".php"),
    (r"#!/usr/bin/env php", ".php"),
    (r"#!/usr/bin/php", ".php"),
    (r"#!/data/data/com.termux/files/usr/bin/Rscript", ".r"),
    (r"#!/usr/bin/env Rscript", ".r"),
    (r"#!/usr/bin/Rscript", ".r"),
    (r"#!/data/data/com.termux/files/usr/bin/fish", ".fish"),
    (r"#!/data/data/com.termux/files/usr/bin/env fish", ".fish"),
    (r"#!/usr/bin/env fish", ".fish"),
    (r"#!/usr/bin/fish", ".fish"),
    (r"#!/usr/bin/awk", ".awk"),
    (r"#!/usr/bin/env awk", ".awk"),
    (r"#!/usr/bin/sed", ".sed"),
]
_PY_SKIP_EXT: list[re.Pattern[str]] = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\.(md|txt|rst|json|yaml|yml|toml|ini|cfg|conf|log|lock|gitignore|dockerignore)$",
        r"\.(css|html|js|ts|jsx|tsx|vue|svelte)$",
        r"\.(jpg|jpeg|png|gif|svg|ico|webp)$",
        r"\.(mp4|mp3|avi|mkv|mov)$",
        r"\.(pdf|doc|docx|xls|xlsx|ppt|pptx)$",
        r"\.(zip|tar|gz|rar|7z)$",
        r"\.(so|dll|dylib|exe|o|a|lib)$",
        r"\.(pyc|pyo|pyd)$",
    )
]
_PY_SPECIAL_STEMS: set[str] = {
    "setup",
    "manage",
    "app",
    "wsgi",
    "asgi",
    "test",
    "conftest",
    "requirements",
    "main",
    "cli",
    "run",
}
_PY_INDICATOR: list[re.Pattern[str]] = [
    re.compile(p, re.MULTILINE)
    for p in (
        r"^(from|import)\s+",
        r"^def\s+\w+\s*\(",
        r"^class\s+\w+[:\(]",
        r"^if\s+__name__\s*==\s*['\"]__main__['\"]",
        r"^#!.*python",
    )
]


def _gather(paths: Sequence[str], exts: Optional[Sequence[str]] = None) -> list[Path]:

    ext_set = None
    if exts:
        ext_set = {e.lower() if e.startswith(".") else "." + e.lower() for e in exts}
    found: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            found.append(p)
        elif p.is_dir():
            for f in rglob(p, "*"):
                if not f.is_file():
                    continue
                if ext_set is None or f.suffix.lower() in ext_set:
                    found.append(f)
        else:
            print(f"Not found: {p}", file=sys.stderr)
    return sorted(set(found))


def _count_shebang_lines(path: Path) -> int:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return 0
    return sum(1 for line in text.splitlines() if line.startswith("#!"))


def _read_first_line(path: Path) -> Optional[str]:
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            return f.readline().strip()
    except OSError:
        return None


def _looks_like_python(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            head = f.read(512)
    except OSError:
        return False
    if head.startswith(b"#!"):
        first = head.split(b"\n", 1)[0]
        if b"python" in first.lower():
            return True
    text = head.decode("utf-8", errors="ignore")
    return any(p.search(text) for p in _PY_INDICATOR)


def _iter_python_files(root: Path) -> Iterator[Path]:
    for path in rglob(root, "*"):
        if any(part.startswith(".") and part != "." for part in path.parts) and ".git" in path.parts:
            continue
        if path.is_symlink():
            continue
        if not path.is_file():
            continue
        if path.suffix == ".py":
            yield path
            continue
        if any(p.search(str(path)) for p in _PY_SKIP_EXT):
            continue
        if path.stem in _PY_SPECIAL_STEMS:
            if _looks_like_python(path):
                yield path
            continue
        if "." not in path.name and _looks_like_python(path):
            yield path


def _unique_target(src: Path, new_ext: str) -> Optional[Path]:
    parent = src.parent
    stem = src.stem if src.suffix else src.name
    candidate = parent / f"{stem}{new_ext}"
    i = 1
    while candidate.exists() and candidate != src:
        candidate = parent / f"{stem}_{i}{new_ext}"
        i += 1
    if candidate == src:
        return None
    return candidate


def _do_rename(src: Path, new_ext: str, verbose: bool) -> Optional[Path]:

    target = _unique_target(src, new_ext)
    if target is None:
        return None
    try:
        os.rename(src, target)
    except OSError as e:
        print(f"Error renaming {src} to {target}:{e}")
        return None
    if verbose:
        print(f"  RENAMED:{src.name}->{target.name}")
    return target


def _detect_ext_simple(path: Path) -> Optional[str]:

    first = _read_first_line(path)
    if first is None:
        return None
    if not first.startswith("#!"):
        return None
    cmd = first[2:].strip()
    if "/env " in cmd:
        cmd = cmd.split("/env ")[-1]
    else:
        cmd = Path(cmd).name
    lower = cmd.lower()
    for name, ext in _SHEBANG_TO_EXT.items():
        if name in lower:
            return ext
    return None


def _match_shebang_broad(line: str) -> Optional[str]:
    for pattern, ext in _RENAME_PATTERNS:
        if re.match(pattern, line):
            return ext
    return None


def _worker_fix_sh(path_str: str, shebang: str) -> str:

    path = Path(path_str)
    try:
        with path.open("r+", encoding="utf-8") as f:
            lines = f.readlines()
            if not lines:
                return f"Skipped: {path.name}"
            if lines[0].startswith("#!"):
                lines[0] = shebang + "\n"
                if len(lines) > 1 and lines[1].strip() != "":
                    lines.insert(1, "\n")
            else:
                lines.insert(0, shebang + "\n")
                if len(lines) > 1 and lines[1].strip() != "":
                    lines.insert(1, "\n")
            f.seek(0)
            f.writelines(lines)
            f.truncate()
    except OSError as e:
        return f"Error: {path.name}:{e}"
    if "bin" in path.parts:
        with contextlib.suppress(OSError):
            path.chmod(0o755)
    return f"{path.name} updated"


def _worker_fix_python(path_str: str, shebang: str, cv2_shebang: str) -> tuple[str, bool, Optional[str], str]:

    path = Path(path_str)
    if path.is_symlink():
        return (path_str, False, "Symlink skipped", "skipped")
    try:
        text = path.read_text(encoding="utf-8")
        if re.search(r"^\s*(?:import\s+cv2\b|from\s+cv2\b)", text, re.MULTILINE):
            target = cv2_shebang
        else:
            target = shebang
        has_shebang = text.startswith("#!")
        if not has_shebang:
            atomic_write(path, f"{target}\n{text}", encoding="utf-8")
            return (path_str, True, None, "added")
        first = text.split("\n", 1)[0]
        if "python" not in first.lower():
            return (path_str, False, "Not a Python shebang", "skipped")
        if first.strip() == target:
            return (path_str, False, "Already correct", "unchanged")
        lines = text.split("\n")
        lines[0] = target
        atomic_write(path, "\n".join(lines), encoding="utf-8")
        return (path_str, True, None, "updated")
    except Exception as e:
        return (path_str, False, str(e), "error")


def _worker_rm(path_str: str) -> str:

    path = Path(path_str)
    try:
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        if not lines or not lines[0].startswith("#!/"):
            return ""
        atomic_write(path, "\n".join(lines[1:]), encoding="utf-8")
        return f"{path.name} updated."
    except Exception:
        return ""


def _should_add_python(path: Path) -> bool:
    try:
        if path.stat().st_size == 0 or path.name == "__init__.py":
            return False
    except OSError:
        return False
    if path.suffix == ".py":
        return True
    try:
        with path.open(encoding="utf-8") as f:
            first = f.readline().strip()
            if first.startswith("#!") and "python" in first:
                return True
            f.seek(0)
            for raw in f:
                line = raw.strip()
                if line and not line.startswith("#"):
                    return line.startswith(("import ", "from ", "class ", "def "))
    except (OSError, UnicodeDecodeError):
        return False
    return False


def _worker_add_python(path_str: str, shebang: str) -> str:

    path = Path(path_str)
    if path.is_symlink():
        return ""
    if not _should_add_python(path):
        return ""
    try:
        with path.open("r+", encoding="utf-8") as f:
            lines = f.readlines()
            if not lines:
                return ""
            if lines[0].startswith("#!"):
                lines[0] = shebang + "\n"
                if len(lines) > 1 and lines[1].strip():
                    lines.insert(1, "\n")
            else:
                has_code = any(l.strip().startswith(("import ", "from ", "def ", "class ")) for l in lines)
                if has_code:
                    lines.insert(0, shebang + "\n")
                    lines.insert(1, "\n")
            f.seek(0)
            f.writelines(lines)
            f.truncate()
    except OSError:
        return ""
    if "bin" in path.parts:
        with contextlib.suppress(OSError):
            path.chmod(0o755)
    return f"{path.name} updated."


def _convert_to_cloud(path_str: str) -> tuple[str, bool, Optional[str]]:

    path = Path(path_str)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        return (path_str, False, str(e))
    if not text.startswith("#!"):
        return (path_str, False, "No shebang found")
    lines = text.split("\n")
    first = lines[0]
    if first not in _TERMUX_PY_SHEBANGS:
        return (path_str, False, "Not a Termux shebang")
    new_line = "#!/usr/bin/env python3" if "python3" in first else "#!/usr/bin/env python"
    lines[0] = new_line
    atomic_write(path, "\n".join(lines), encoding="utf-8")
    return (path_str, True, None)


def _cmd_check_double(args: argparse.Namespace) -> int:

    paths = args.paths or [os.getcwd()]
    files = _gather(paths, [".py"])
    for f in files:
        if f.is_symlink():
            continue
        if _count_shebang_lines(f) > 1:
            print(f.name)
    return 0


def _cmd_check(args: argparse.Namespace) -> int:

    paths = args.paths or [os.getcwd()]
    files = _gather(paths, [".py"])
    count = 0
    for f in files:
        if _count_shebang_lines(f) > 1:
            count += 1
            print(f"{f} has 2 shebang")
    print(f"Done. Updated {count} files.")
    return 0


def _cmd_fix_sh(args: argparse.Namespace) -> int:

    from concurrent.futures import ProcessPoolExecutor

    paths = args.paths or [os.getcwd()]
    files = _gather(paths, [".sh"])
    if not files:
        print("No .sh files found.")
        return 0
    with ProcessPoolExecutor(max_workers=MAX_WORKERS) as ex:
        for msg in ex.map(_worker_fix_sh, [str(f) for f in files], [args.shebang] * len(files)):
            if msg:
                print(msg)
    return 0


def _cmd_fix_ext(args: argparse.Namespace) -> int:

    paths = args.paths or [os.getcwd()]
    files = [f for f in _gather(paths) if f.is_file()]
    renamed = 0
    skipped = 0
    for f in files:
        ext = _detect_ext_simple(f)
        if ext is None:
            if args.verbose:
                print(f"  SKIP:{f.name} (no recognized shebang)")
            continue
        if f.suffix.lower() == ext:
            if args.verbose:
                print(f"  SKIP:{f.name} (already has correct extension)")
            skipped += 1
            continue
        if args.dry_run:
            target_name = (f.stem or f.name) + ext
            print(f"  WOULD RENAME:{f.name}->{target_name}")
            renamed += 1
        else:
            result = _do_rename(f, ext, verbose=True)
            if result is not None:
                renamed += 1
            else:
                skipped += 1
    print("\nSummary:")
    print(f"  {'Would rename' if args.dry_run else 'Renamed'}:{renamed} files")
    print(f"  Skipped:{skipped} files")
    return 0


def _cmd_fix(args: argparse.Namespace) -> int:

    from concurrent.futures import ProcessPoolExecutor

    root = Path(args.paths[0]) if args.paths else Path.cwd()
    if not root.is_dir():
        print(f"Error:{root} is not a valid directory", file=sys.stderr)
        return 1
    files = list(_iter_python_files(root))
    if not files:
        print("No Python files found.")
        return 0
    print(f"Found {len(files)} Python files to check.")
    updated: list[str] = []
    added: list[str] = []
    skipped_links = 0
    skipped_non_py = 0
    unchanged = 0
    errors: list[tuple[str, str]] = []
    with ProcessPoolExecutor(max_workers=MAX_WORKERS) as ex:
        futures = [ex.submit(_worker_fix_python, str(f), args.shebang, args.cv2_shebang) for f in files]
        for fut in futures:
            path_str, changed, reason, status = fut.result()
            if reason:
                if "Symlink" in reason:
                    skipped_links += 1
                elif "Not a Python shebang" in reason:
                    skipped_non_py += 1
                elif "Already correct" in reason:
                    unchanged += 1
                else:
                    errors.append((path_str, reason))
            elif changed and status == "updated":
                updated.append(path_str)
            elif changed and status == "added":
                added.append(path_str)
            else:
                skipped_links += 1
    if updated:
        print(f"\nUpdated existing shebangs in {len(updated)} files:")
        for p in updated:
            print(f"  {p}")
    if added:
        print(f"\nAdded new shebang to {len(added)} files:")
        for p in added:
            print(f"  {p}")
    if not updated and not added:
        print("\nNo files needed updating.")
    print("\n" + "=" * 40)
    print("Summary:")
    print(f"  Updated existing shebangs:{len(updated)} files")
    print(f"  Added new shebangs:{len(added)} files")
    print(f"  Skipped (symlinks):{skipped_links} files")
    print(f"  Not Python shebang:{skipped_non_py} files")
    print(f"  Already correct:{unchanged} files")
    print(f"  Total processed:{len(files)} files")
    if errors:
        print(f"  Errors:{len(errors)} files")
        for p, reason in errors:
            print(f"-{p}:{reason}")
        return 1
    return 0


def _cmd_rename(args: argparse.Namespace) -> int:

    root = Path(args.paths[0]) if args.paths else Path.cwd()
    files = [f for f in root.iterdir() if f.is_file() and not f.name.startswith(".")]
    if not files:
        print("No files found in directory.")
        return 0
    renamed = 0
    already_correct = 0
    unknown = 0
    for f in files:
        first = _read_first_line(f)
        if first is None or not first.startswith("#!"):
            continue
        ext = _match_shebang_broad(first)
        if ext is None:
            display = first if len(first) <= 50 else first[:50] + "..."
            print(f"Unknown shebang in:{f.name}")
            print(f"   Shebang:{display}")
            unknown += 1
            continue
        if f.suffix == ext:
            already_correct += 1
            continue
        if args.dry_run:
            print(f"  Would rename:{f.name}->{f.stem}{ext}")
            renamed += 1
        elif _do_rename(f, ext, verbose=True) is not None:
            renamed += 1
    print(f"\n{'=' * 40}")
    print("Summary:")
    print(f"   Renamed:{renamed} file(s)")
    print(f"   Skipped (already correct):{already_correct} file(s)")
    if unknown:
        print(f"   Unknown shebangs:{unknown} file(s)")
    print(f"{'=' * 40}")
    return 0


def _cmd_rm(args: argparse.Namespace) -> int:

    from concurrent.futures import ProcessPoolExecutor

    paths = args.paths or [os.getcwd()]
    files = _gather(paths, [".py"])
    if not files:
        print("No .py files found.")
        return 0
    with ProcessPoolExecutor(max_workers=MAX_WORKERS) as ex:
        for msg in ex.map(_worker_rm, [str(f) for f in files]):
            if msg:
                print(msg)
    return 0


def _cmd_add(args: argparse.Namespace) -> int:

    from concurrent.futures import ProcessPoolExecutor

    root = Path(args.paths[0]) if args.paths else Path.cwd()
    files = [f for f in rglob(root, "*") if f.is_file() and not f.is_symlink()]
    if not files:
        print("No files found.")
        return 0
    with ProcessPoolExecutor(max_workers=MAX_WORKERS) as ex:
        for msg in ex.map(_worker_add_python, [str(f) for f in files], [args.shebang] * len(files)):
            if msg:
                print(msg)
    return 0


def _cmd_to_cloud(args: argparse.Namespace) -> int:

    from concurrent.futures import ProcessPoolExecutor

    root = Path(args.paths[0]) if args.paths else Path()
    if not root.exists() or not root.is_dir():
        print(f"Error:{root} is not a valid directory", file=sys.stderr)
        return 1
    print(f"Searching for Python files in:{root.absolute()}")
    files = list(rglob(root, "*.py"))
    if not files:
        print("No Python files found.")
        return 0
    print(f"Found {len(files)} Python files")
    print("Converting Termux shebangs...")
    print("-" * 40)
    successes = 0
    skipped = 0
    failed = 0
    with ProcessPoolExecutor(max_workers=MAX_WORKERS) as ex:
        for path_str, ok, reason in ex.map(_convert_to_cloud, [str(f) for f in files]):
            if ok:
                successes += 1
                print(f"  {path_str}")
            elif reason in ("No shebang found", "Not a Termux shebang"):
                skipped += 1
                print(f"  {path_str} - {reason}")
            else:
                failed += 1
                print(f"  {path_str} - {reason}")
    print("-" * 40)
    print("\nSummary:")
    print(f"  Successfully converted:{successes}")
    print(f"  Skipped:{skipped}")
    print(f"  Failed:{failed}")
    print(f"  Total files processed:{len(files)}")
    return 0


def _build_parser() -> argparse.ArgumentParser:

    p = argparse.ArgumentParser(prog="shebang_tool", description="Unified shebang inspection and editing tool.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("check-double", help="print files with >1 shebang")
    sp.add_argument("paths", nargs="*")
    sp.set_defaults(func=_cmd_check_double)
    sp = sub.add_parser("check", help="count and report files with >1 shebang")
    sp.add_argument("paths", nargs="*")
    sp.set_defaults(func=_cmd_check)
    sp = sub.add_parser("fix-sh", help="rewrite .sh shebangs")
    sp.add_argument("paths", nargs="*")
    sp.add_argument("-s", "--shebang", default=DEFAULT_SHEBANG_SH)
    sp.set_defaults(func=_cmd_fix_sh)
    sp = sub.add_parser("fix-ext", help="rename files to match shebang extension")
    sp.add_argument("paths", nargs="*")
    sp.add_argument("-d", "--dry-run", action="store_true")
    sp.add_argument("-v", "--verbose", action="store_true")
    sp.set_defaults(func=_cmd_fix_ext)
    sp = sub.add_parser("fix", help="add/update Termux python shebangs")
    sp.add_argument("paths", nargs="*")
    sp.add_argument("-S", "--shebang", default=DEFAULT_SHEBANG_FIX)
    sp.add_argument("-c", "--cv2-shebang", default=DEFAULT_SHEBANG_FIX)
    sp.set_defaults(func=_cmd_fix)
    sp = sub.add_parser("rename", help="rename by broad shebang map")
    sp.add_argument("paths", nargs="*")
    sp.add_argument("-D", "--dry-run", action="store_true")
    sp.set_defaults(func=_cmd_rename)
    sp = sub.add_parser("rm", help="remove shebang from .py files")
    sp.add_argument("paths", nargs="*")
    sp.set_defaults(func=_cmd_rm)
    sp = sub.add_parser("add", help="add Termux python shebang")
    sp.add_argument("paths", nargs="*")
    sp.add_argument("-h", "--shebang", default=DEFAULT_SHEBANG_ADD)
    sp.set_defaults(func=_cmd_add)
    sp = sub.add_parser("to-cloud", help="convert Termux shebang -> env")
    sp.add_argument("paths", nargs="*")
    sp.set_defaults(func=_cmd_to_cloud)
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
