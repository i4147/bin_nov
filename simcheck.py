#!/data/data/com.termux/files/usr/bin/env python
# debug & optimize this code for speed in termux env
# Add any functionality,feature & flag that you recommend, by preserving script's orig behaviour & functionality, and return the full refactored code


"""PROMPT: Implement simcheck.py, a Termux CLI that scans a directory of Python scripts, analyzes them with parallel workers, and writes an HTML, JSON, or Markdown similarity and dependency report highlighting duplicate code and third-party imports.

## Goal

Single-file Termux CLI (shebang runs the Termux python) auditing standalone Python scripts in a directory: it classifies imports as stdlib, local, or third-party; detects duplicate function names, duplicate class names, identical function bodies via AST dumps, and identical files via sha256; computes pairwise similarity with difflib text ratio plus ssdeep, simhash, minhash and sdhash where available; writes a requirements.txt of third-party imports with heuristic PyPI name mapping. Outputs: an HTML report (default sim_report.html inside the scanned dir), optional JSON and Markdown reports, requirements.txt, stderr progress. All optional backends degrade gracefully when absent, which matters on Termux.

## Interface

Module-level:
- __version__ = "1.1.0".
- _RGLIB_SKIP_DIRS skip set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle) and rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive fnmatch walk; symlinked entries and skip-list dirs skipped; slashed patterns delegate to Path.rglob; OSError per directory swallowed.
- Backends detected at import under broad try/except so import never fails: ppdeep preferred, ssdeep fallback (same hash/compare API) driving HAVE_SSDEEP; simhash.Simhash driving HAVE_SIMHASH; datasketch.MinHash driving HAVE_MINHASH; shutil.which("sdhash") driving SDHASH_BIN and HAVE_SDHASH.
- STDLIB: sys.stdlib_module_names on Python 3.10+, else builtins plus sysconfig stdlib-dir entries (.py files without suffix, package dirs except site-packages, dist-packages, __pycache__), unioned with {"__future__", "builtins"}.
- PIP_HINTS mapping and pip_name(mod): PIL to Pillow, cv2 to opencv-python, bs4 to beautifulsoup4, sklearn to scikit-learn, yaml to PyYAML, dotenv to python-dotenv, dateutil to python-dateutil, Crypto to pycryptodome, Cryptodome to pycryptodomex, serial to pyserial, OpenSSL to pyOpenSSL, MySQLdb to mysqlclient, psycopg2 to psycopg2-binary, jwt to PyJWT, git to GitPython, fitz to PyMuPDF, pkg_resources to setuptools, attr to attrs, wx to wxPython, gi to PyGObject, snappy to python-snappy; unmapped names pass through unchanged.
- class Log(quiet=False, verbose=False): info prints to stderr unless quiet; debug only when verbose and not quiet; error always prints "error: {msg}" to stderr.
- tokenize(text) -> list[str] (identifier regex: letters or underscore then alphanumerics or underscores). _sdhash_timeout() -> int from env SIMCHECK_SDHASH_TIMEOUT, default 120, invalid values falling back to 120.
- sdhash_get(path) -> str | None: run the binary with -q then without, captured output and configured timeout; the first stripped stdout line of the first successful non-empty run, else None. sdhash_compare(h1, h2) -> int | None: run with -c, collect integers 0 to 100 from stdout, return the max, else None.
- find_py_files(root, *, recursive, include, exclude, follow_symlinks, min_size, max_size) -> list[Path]: rglob(root, "*") when recursive else direct children; symlinks skipped unless follow_symlinks; files only; basename must fnmatch include; each exclude pattern matches the relative POSIX path or the basename; size rejected when sz < min_size or sz > max_size; returns sorted(set(results)).
- analyze_file(path) -> dict with keys path, name, text (UTF-8 with replacement characters), size (byte length of text), loc (non-blank lines), imports (set of top-level modules from ast Import and level-0 ImportFrom), functions ({name, lineno, body_hash}), classes ({name, lineno}), parse_error (None or "{msg} (line {lineno})"), hashes {}. body_hash is the sha1 of ast.dump of a synthetic module holding the function body (None on failure); SyntaxError short-circuits into parse_error with the other fields still populated.
- compute_hashes(info, minhash_perm=128) -> None: sha256 always; ssdeep hash of encoded text; simhash value over tokens; MinHash(num_perm) updated per token with the object stored; sdhash via sdhash_get; each best-effort, None on failure, present only when the backend exists.
- _analyze_worker(path, minhash_perm, compute_hashes_flag) -> dict (hashes disabled stores only sha256); _analyze_worker_safe catches everything and returns a stub dict with parse_error "analysis error: {e}".
- analyze_all(paths, workers, minhash_perm, compute_hashes_flag, log) -> list[dict]: sequential when workers <= 1 or one path; else ThreadPoolExecutor(max_workers=workers) with as_completed, debug progress every 25 completions, failed futures logged and skipped, pool failure falling back to sequential; results sorted by str(path).
- pair_similarity(a, b) -> dict: text is difflib.SequenceMatcher(None, a_text, b_text, autojunk=False).ratio() times 100, computed only when neither file exceeds 2,000,000 bytes, else None; ssdeep int compare; simhash_dist as the popcount of the XOR of the two 64-bit values; minhash Jaccard; sdhash score; metric keys appear only when the backend exists and both hashes are usable.
- _pair_init(files) installs a module-global file list for process workers; _pair_worker(pair) returns (i, j, empty dict) on any failure; _pair_worker_threaded(args) takes (files, i, j) for the thread fallback.
- score_for(v, key) -> float: None to 0.0; simhash_dist mapped to (64 minus v) over 64 times 100; minhash to v times 100; else float(v). compute_best_score(sim) is the max over text, ssdeep, simhash_dist, minhash, sdhash, default 0.0.
- compute_pairs(files, workers, threshold, log) -> (results, elapsed): none when fewer than 2 files; all i<j pairs; sequential when workers <= 1 or at most 2 pairs; else ProcessPoolExecutor(max_workers=workers, initializer=_pair_init, initargs=(files,)) running ex.map(_pair_worker, pairs, chunksize=max(1, len(pairs) // (workers * 8))); pool failure falls back to threads, then sequential. Results annotated with a and b file names and best; only best >= threshold kept; sorted by (-best, a, b).
- esc(x) (html-escape, None as empty), fmt_pct(x, digits=1) (em-dash for None else a percentage), fmt_float(x, digits=3), fmt_bytes(n) (integer bytes, one-decimal KB/MB/GB at 1024 steps, TB fallback), badge(ok, yes="yes", no="no") (span with class ok or no).
- CSS: a stylesheet constant (max-width near 1500px body with a system font stack, heading rules, bordered tables with sticky headers and zebra rows, inline code chips, badge.ok green and badge.no red, muted text, summary box, pre blocks, section notes, bold stats first column).
- render_report(files, pair_results, local_modules, scanned_dir, req_lines, *, title, stats, top_n) -> str: an HTML document with a meta line (directory, generation timestamp, file count, version) and a tool-availability summary ("available" versus "not installed — skipped"), then sections: 0 stats table; 1 files overview (name, human size, LOC, stdlib-only and no-third-party badges, sorted third-party and local imports, function and class counts, parse-error notes); 2 stdlib-only scripts with sorted imports, plus a sub-list of local-importers (local imports but no third-party); 3 the requirements.txt block with a heuristic caveat; 4 imports shared by multiple files (module, files, kind) sorted by user count then name; 5 functions defined in multiple files with file:line locations; 6 classes likewise; 7 duplicate function bodies grouped by body hash (12-character prefix), sorted by group size; 8 exact duplicate files grouped by sha256 (16-character prefix plus ellipsis); 9 the pairwise table (File A, File B, Best, Text %, plus ssdeep, SimHash dist, MinHash Jaccard and sdhash columns only when available), truncated to top_n when top_n > 0 with a truncation note. All dynamic text is html-escaped.
- render_markdown(same signature): identical sections as GitHub-flavored Markdown.
- _serialize_files(files): JSON-safe dicts (path as string, sets sorted, the minhash object replaced by "present").
- render_json(files, pair_results, *, title, stats, top_n) -> str: payload title, version, generated (ISO seconds), a tools map, stats, files, pairwise sliced by top_n; indent 2, default=str.
- main() -> int. Entrypoint sys.exit(main()) under the __main__ guard.

CLI contract (prog derived from argv[0]; RawDescriptionHelpFormatter; epilog bound to the module docstring, which may be absent):
- directory positional nargs "?" default "."
- -o/--output default None (default sim_report.html inside DIR)
- -n/--no-requirements store_true
- -t/--threshold float default 0.0 (show only pairs with best >= N, 0 to 100)
- -j/--workers int default 0 (0 means CPU count)
- -m/--minhash-perm int default 128
- -N/--no-hashes store_true (sha256 still computed)
- -s/--sdhash-timeout int default 120 (per-call sdhash timeout in seconds)
- -r/--recursive store_true
- -i/--include default "*.py"
- -e/--exclude action append, default empty (repeatable; matches filename or path relative to DIR)
- -M/--min-size int default 0
- -a/--max-size int default 10485760 (10 MiB)
- -f/--follow-symlinks store_true
- -T/--top int default 0 (limit pairwise table to top N pairs, 0 keeps all)
- -I/--title default "Python Script Similarity Report"
- -J/--json dest json_out metavar PATH (also write a JSON report)
- -A/--markdown dest markdown_out metavar PATH (also write a Markdown report)
- -O/--open dest open_after store_true (open the HTML report in a browser)
- -F/--fail-on-duplicates store_true (exit 2 when any duplicate exists)
- -q/--quiet store_true; -v/--verbose store_true; -V/--version version action printing "simcheck {__version__}"
Exit codes: 0 normal, including the no-files case; 1 when the target is not a directory; 2 when -F is set and duplicates exist; argparse usage errors exit 2.

## Behavior & Invariants

- The directory argument is resolved; not a directory logs "not a directory: {root}" and exits 1. A positive -s timeout is exported as env SIMCHECK_SDHASH_TIMEOUT before any sdhash call. workers is the -j value when positive, else os.cpu_count() or 1.
- Empty scan: log "no files matching {include!r} found in {root}" and exit 0 without writing reports.
- local_modules is the stems of the matched files. Classification runs in the parent process after analysis: stdlib when in STDLIB, local when in local_modules, else third-party; stdlib_only means no local and no third-party; no_third_party means no third-party.
- requirements.txt is written into the scanned dir unless -n: one line per sorted unique third-party module, "{pkg}  # imported as '{mod}'" when a hint remapped the name, else the bare package name; an empty set yields an empty file; write failures are logged, not fatal.
- Duplicate counters (for stats and -F): function or class names defined in more than one file; body hashes with more than one occurrence; sha256 values with more than one file. any_dupes is the disjunction of the four counters.
- stats keys exactly: Total files analyzed; Stdlib-only files; Files with no 3rd-party imports; Duplicate function names; Duplicate class names; Duplicate function bodies; Exact duplicate file groups; Pairs evaluated (above threshold); Analysis time (s); Pairwise time (s); Total elapsed (s) (times as two-decimal strings); Workers; Hashes computed (yes or no).
- Reports: HTML to the -o path or root/sim_report.html; JSON via -J; Markdown via -A; -O opens the file URI via webbrowser, failures logged not fatal. Progress lines go to stderr prefixed [*] or [!], including the analysis and pairwise timings.
- Robustness: unreadable or undecodable files still produce records (replacement decoding); syntax errors become parse_error notes; worker exceptions degrade to stub records; with every backend absent the reports omit those columns and keys but stay complete and valid.

## Constraints

- Shebang and from __future__ import annotations required. Stdlib: argparse, ast, collections (defaultdict), datetime, difflib, fnmatch, hashlib, html, itertools, json, os, pathlib, re, shutil, subprocess, sys, sysconfig, time, webbrowser; concurrent.futures imported lazily inside analyze_all and compute_pairs.
- Optional third-party (guarded imports, never required): ppdeep or ssdeep (fuzzy hash of encoded text; compare returning 0 to 100), simhash (Simhash over tokens yielding a 64-bit value), datasketch (MinHash with num_perm, update per token, jaccard). sdhash is an external binary invoked via subprocess with captured output and a timeout; absence, non-zero exits and timeouts yield None, never errors.
- Concurrency: ThreadPoolExecutor for per-file analysis; ProcessPoolExecutor preferred for pairwise work (the file list shipped to workers via an initializer) with thread and sequential fallbacks; keep the 2 MB text-diff guard, the chunksize formula, and progress every 25 files.
- Keep the scandir walk with the skip table, sorted(set()) file selection, and best-effort hashing so one bad file never aborts the run.

## Spec Gaps

- Exact CSS text and HTML/Markdown boilerplate follow the structure above; byte-identical markup is not required as long as sections, ordering, table columns, escaping, and truncation behavior match.
- Exact wording of progress lines beyond those quoted is implementation detail; keep stderr output, quiet/verbose gating, and the bracketed-prefix style.
"""

from __future__ import annotations
import argparse
import ast
from collections import defaultdict
import datetime
import difflib
import fnmatch
import hashlib
import html
import itertools
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import sysconfig
import time
import webbrowser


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
            if fnmatch.fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


__version__ = "1.1.0"


_ppdeep = None
try:
    import ppdeep as _ppdeep
except Exception:
    try:
        import ssdeep as _ppdeep  # same hash()/compare() API
    except Exception:
        _ppdeep = None
HAVE_SSDEEP = _ppdeep is not None

try:
    from simhash import Simhash as _Simhash
except Exception:
    _Simhash = None
HAVE_SIMHASH = _Simhash is not None

try:
    from datasketch import MinHash as _MinHash
except Exception:
    _MinHash = None
HAVE_MINHASH = _MinHash is not None

SDHASH_BIN = shutil.which("sdhash")
HAVE_SDHASH = SDHASH_BIN is not None


def _stdlib_names() -> set[str]:
    if hasattr(sys, "stdlib_module_names"):  # py>=3.10
        return set(sys.stdlib_module_names)

    names = set(sys.builtin_module_names)
    stdlib_dir = sysconfig.get_paths().get("stdlib")
    if stdlib_dir and os.path.isdir(stdlib_dir):
        for entry in os.listdir(stdlib_dir):
            full = os.path.join(stdlib_dir, entry)
            if entry.endswith(".py"):
                names.add(entry[:-3])
            elif os.path.isdir(full) and entry not in ("site-packages", "dist-packages", "__pycache__"):
                names.add(entry)
    return names


STDLIB = _stdlib_names() | {"__future__", "builtins"}

PIP_HINTS = {
    "PIL": "Pillow",
    "cv2": "opencv-python",
    "bs4": "beautifulsoup4",
    "sklearn": "scikit-learn",
    "yaml": "PyYAML",
    "dotenv": "python-dotenv",
    "dateutil": "python-dateutil",
    "Crypto": "pycryptodome",
    "Cryptodome": "pycryptodomex",
    "serial": "pyserial",
    "OpenSSL": "pyOpenSSL",
    "MySQLdb": "mysqlclient",
    "psycopg2": "psycopg2-binary",
    "jwt": "PyJWT",
    "git": "GitPython",
    "fitz": "PyMuPDF",
    "pkg_resources": "setuptools",
    "attr": "attrs",
    "wx": "wxPython",
    "gi": "PyGObject",
    "snappy": "python-snappy",
}


def pip_name(mod: str) -> str:
    return PIP_HINTS.get(mod, mod)


class Log:
    def __init__(self, quiet: bool = False, verbose: bool = False):
        self.quiet = quiet
        self.verbose = verbose

    def info(self, msg: str) -> None:
        if not self.quiet:
            print(msg, file=sys.stderr)

    def debug(self, msg: str) -> None:
        if self.verbose and not self.quiet:
            print(msg, file=sys.stderr)

    def error(self, msg: str) -> None:
        print(f"error: {msg}", file=sys.stderr)


_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text)


def _sdhash_timeout() -> int:
    try:
        return int(os.environ.get("SIMCHECK_SDHASH_TIMEOUT", "120"))
    except ValueError:
        return 120


def sdhash_get(path: Path) -> str | None:
    if not HAVE_SDHASH:
        return None
    timeout = _sdhash_timeout()
    for cmd in ([SDHASH_BIN, "-q", str(path)], [SDHASH_BIN, str(path)]):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.strip().splitlines()[0].strip()
        except Exception:
            continue
    return None


_INT_RE = re.compile(r"\d+")


def sdhash_compare(h1: str, h2: str) -> int | None:
    if not HAVE_SDHASH or not h1 or not h2:
        return None
    try:
        r = subprocess.run([SDHASH_BIN, "-c", h1, h2], capture_output=True, text=True, timeout=_sdhash_timeout())
        if r.returncode != 0:
            return None
        nums = [int(n) for n in _INT_RE.findall(r.stdout)]
        nums = [n for n in nums if 0 <= n <= 100]
        return max(nums) if nums else None
    except Exception:
        return None


def find_py_files(
    root: Path,
    *,
    recursive: bool,
    include: str,
    exclude: list[str],
    follow_symlinks: bool,
    min_size: int,
    max_size: int,
) -> list[Path]:
    it = rglob(root, "*") if recursive else root.iterdir()
    results: list[Path] = []
    for p in it:
        try:
            if not follow_symlinks and p.is_symlink():
                continue
            if not p.is_file():
                continue
        except OSError:
            continue
        if not fnmatch.fnmatch(p.name, include):
            continue
        try:
            rel = p.relative_to(root).as_posix()
        except ValueError:
            rel = p.name
        if any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(p.name, pat) for pat in exclude):
            continue
        try:
            sz = p.stat().st_size
        except OSError:
            continue
        if sz < min_size or sz > max_size:
            continue
        results.append(p)
    return sorted(set(results))


def analyze_file(path: Path) -> dict:
    text = path.read_text(encoding="utf-8", errors="replace")
    info = {
        "path": path,
        "name": path.name,
        "text": text,
        "size": len(text.encode("utf-8", errors="replace")),
        "loc": sum(1 for ln in text.splitlines() if ln.strip()),
        "imports": set(),
        "functions": [],
        "classes": [],
        "parse_error": None,
        "hashes": {},
    }
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError as e:
        info["parse_error"] = f"{e.msg} (line {e.lineno})"
        return info

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                info["imports"].add(a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                info["imports"].add(node.module.split(".")[0])
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            try:
                body_repr = ast.dump(
                    ast.Module(body=node.body, type_ignores=[]), annotate_fields=True, include_attributes=False
                )
                body_hash = hashlib.sha1(body_repr.encode()).hexdigest()
            except Exception:
                body_hash = None
            info["functions"].append({"name": node.name, "lineno": node.lineno, "body_hash": body_hash})
        elif isinstance(node, ast.ClassDef):
            info["classes"].append({"name": node.name, "lineno": node.lineno})
    return info


def compute_hashes(info: dict, minhash_perm: int = 128) -> None:
    text = info["text"]
    toks = tokenize(text)
    h: dict = {}

    h["sha256"] = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()

    if HAVE_SSDEEP:
        try:
            h["ssdeep"] = _ppdeep.hash(text.encode("utf-8", errors="replace"))
        except Exception:
            h["ssdeep"] = None

    if HAVE_SIMHASH:
        try:
            h["simhash"] = _Simhash(toks).value
        except Exception:
            h["simhash"] = None

    if HAVE_MINHASH:
        try:
            m = _MinHash(num_perm=minhash_perm)
            for t in toks:
                m.update(t.encode("utf-8"))
            h["minhash"] = m
        except Exception:
            h["minhash"] = None

    if HAVE_SDHASH:
        h["sdhash"] = sdhash_get(info["path"])

    info["hashes"] = h


def _analyze_worker(path: Path, minhash_perm: int, compute_hashes_flag: bool) -> dict:
    info = analyze_file(path)
    if compute_hashes_flag:
        compute_hashes(info, minhash_perm=minhash_perm)
    else:
        info["hashes"] = {"sha256": hashlib.sha256(info["text"].encode("utf-8", errors="replace")).hexdigest()}
    return info


def _analyze_worker_safe(path: Path, minhash_perm: int, compute_hashes_flag: bool) -> dict:
    try:
        return _analyze_worker(path, minhash_perm, compute_hashes_flag)
    except Exception as e:
        return {
            "path": path,
            "name": path.name,
            "text": "",
            "size": 0,
            "loc": 0,
            "imports": set(),
            "functions": [],
            "classes": [],
            "parse_error": f"analysis error: {e}",
            "hashes": {},
            "stdlib_imports": set(),
            "local_imports": set(),
            "third_imports": set(),
            "stdlib_only": True,
            "no_third_party": True,
        }


def analyze_all(paths: list[Path], workers: int, minhash_perm: int, compute_hashes_flag: bool, log: Log) -> list[dict]:
    import concurrent.futures as cf

    if workers <= 1 or len(paths) <= 1:
        results = [_analyze_worker_safe(p, minhash_perm, compute_hashes_flag) for p in paths]
    else:
        log.info(f"[*] Analyzing {len(paths)} file(s) with {workers} worker(s) …")
        results = []
        try:
            with cf.ThreadPoolExecutor(max_workers=workers) as ex:
                futures = [ex.submit(_analyze_worker_safe, p, minhash_perm, compute_hashes_flag) for p in paths]
                done = 0
                for fut in cf.as_completed(futures):
                    try:
                        results.append(fut.result())
                    except Exception as e:
                        log.error(f"analysis failed: {e}")
                    done += 1
                    if done % 25 == 0 or done == len(paths):
                        log.debug(f"    analyzed {done}/{len(paths)}")
        except Exception as e:
            log.info(f"[!] thread pool failed: {e}; falling back to sequential")
            results = [_analyze_worker_safe(p, minhash_perm, compute_hashes_flag) for p in paths]
    results.sort(key=lambda r: str(r["path"]))
    return results


def pair_similarity(a: dict, b: dict) -> dict:
    res: dict = {}

    if max(a["size"], b["size"]) <= 2_000_000:
        try:
            res["text"] = difflib.SequenceMatcher(None, a["text"], b["text"], autojunk=False).ratio() * 100.0
        except Exception:
            res["text"] = None
    else:
        res["text"] = None

    ha, hb = a["hashes"].get("ssdeep"), b["hashes"].get("ssdeep")
    if HAVE_SSDEEP and ha and hb:
        try:
            res["ssdeep"] = int(_ppdeep.compare(ha, hb))
        except Exception:
            res["ssdeep"] = None

    va, vb = a["hashes"].get("simhash"), b["hashes"].get("simhash")
    if HAVE_SIMHASH and va is not None and vb is not None:
        try:
            res["simhash_dist"] = bin(va ^ vb).count("1")
        except Exception:
            res["simhash_dist"] = None

    ma, mb = a["hashes"].get("minhash"), b["hashes"].get("minhash")
    if HAVE_MINHASH and ma and mb:
        try:
            res["minhash"] = ma.jaccard(mb)
        except Exception:
            res["minhash"] = None

    sa, sb = a["hashes"].get("sdhash"), b["hashes"].get("sdhash")
    if HAVE_SDHASH and sa and sb:
        res["sdhash"] = sdhash_compare(sa, sb)

    return res


_FILES_GLOBAL: list[dict] | None = None


def _pair_init(files: list[dict]) -> None:
    global _FILES_GLOBAL
    _FILES_GLOBAL = files


def _pair_worker(pair: tuple[int, int]) -> tuple[int, int, dict]:
    i, j = pair
    try:
        assert _FILES_GLOBAL is not None
        return i, j, pair_similarity(_FILES_GLOBAL[i], _FILES_GLOBAL[j])
    except Exception:
        return i, j, {}


def _pair_worker_threaded(args: tuple[list[dict], int, int]) -> tuple[int, int, dict]:
    files, i, j = args
    try:
        return i, j, pair_similarity(files[i], files[j])
    except Exception:
        return i, j, {}


def score_for(v, key: str) -> float:
    if v is None:
        return 0.0
    if key == "simhash_dist":
        return (64 - v) / 64 * 100
    if key == "minhash":
        return v * 100
    return float(v)


def compute_best_score(sim: dict) -> float:
    return max((score_for(sim.get(k), k) for k in ("text", "ssdeep", "simhash_dist", "minhash", "sdhash")), default=0.0)


def compute_pairs(files: list[dict], workers: int, threshold: float, log: Log) -> tuple[list[dict], float]:
    import concurrent.futures as cf

    n = len(files)
    if n < 2:
        return [], 0.0

    pairs = [(i, j) for i in range(n) for j in range(i + 1, n)]
    log.info(f"[*] Computing {len(pairs)} pair(s) of similarities …")
    t0 = time.time()
    raw: list[tuple[int, int, dict]] = []

    if workers <= 1 or len(pairs) <= 2:
        for i, j in pairs:
            raw.append((i, j, pair_similarity(files[i], files[j])))
    else:
        try:
            chunksize = max(1, len(pairs) // (workers * 8))
            with cf.ProcessPoolExecutor(max_workers=workers, initializer=_pair_init, initargs=(files,)) as ex:
                raw = list(ex.map(_pair_worker, pairs, chunksize=chunksize))
        except Exception as e:
            log.info(f"[!] process pool failed: {e}; falling back to threads")
            try:
                with cf.ThreadPoolExecutor(max_workers=workers) as ex:
                    raw = list(ex.map(_pair_worker_threaded, [(files, i, j) for i, j in pairs]))
            except Exception as e2:
                log.info(f"[!] thread pool failed: {e2}; falling back to sequential")
                raw = [(i, j, pair_similarity(files[i], files[j])) for i, j in pairs]

    elapsed = time.time() - t0
    log.info(f"[*] Pairwise similarity done in {elapsed:.2f}s")

    results: list[dict] = []
    for i, j, sim in raw:
        if not sim:
            continue
        sim["a"] = files[i]["name"]
        sim["b"] = files[j]["name"]
        sim["best"] = compute_best_score(sim)
        if sim["best"] >= threshold:
            results.append(sim)

    results.sort(key=lambda r: (-r["best"], r.get("a") or "", r.get("b") or ""))
    return results, elapsed


def esc(x) -> str:
    return html.escape("" if x is None else str(x))


def fmt_pct(x, digits=1):
    return "—" if x is None else f"{x:.{digits}f}%"


def fmt_float(x, digits=3):
    return "—" if x is None else f"{x:.{digits}f}"


def fmt_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024.0
    return f"{n:.1f} TB"


def badge(ok: bool, yes: str = "yes", no: str = "no") -> str:
    return f'<span class="badge {"ok" if ok else "no"}">{esc(yes if ok else no)}</span>'


CSS = """
body{font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;
     margin:2em auto;max-width:1500px;padding:0 1em;color:#222;background:#fafbfc}
h1{border-bottom:3px solid #333;padding-bottom:.3em}
h2{margin-top:2em;border-bottom:1px solid #ccc;padding-bottom:.2em}
h3{margin-top:1.4em;color:#444}
table{border-collapse:collapse;width:100%;margin:.8em 0;background:#fff;
      box-shadow:0 1px 3px rgba(0,0,0,.05);font-size:13px}
th,td{border:1px solid #e2e4e8;padding:6px 9px;text-align:left;vertical-align:top}
th{background:#f2f4f7;font-weight:600;position:sticky;top:0}
tr:nth-child(even) td{background:#fafbfc}
code{background:#f2f4f7;padding:1px 4px;border-radius:3px;font-size:12px}
.badge{display:inline-block;padding:1px 7px;border-radius:9px;
       font-size:11px;font-weight:600;color:#fff}
.badge.ok{background:#2e8b57}
.badge.no{background:#b0413e}
.muted{color:#888;font-size:12px}
.summary{background:#fff;border:1px solid #e2e4e8;border-radius:6px;
         padding:1em 1.2em;margin:1em 0}
.summary ul{margin:.3em 0;padding-left:1.4em}
pre{background:#f2f4f7;padding:1em;border-radius:6px;overflow-x:auto;font-size:12px}
.section-note{color:#666;font-size:12px;margin-top:-.3em}
.stats td:first-child{font-weight:600;width:220px}
"""


def render_report(
    files: list[dict],
    pair_results: list[dict],
    local_modules: set[str],
    scanned_dir: Path,
    req_lines: list[str],
    *,
    title: str,
    stats: dict,
    top_n: int,
) -> str:
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    parts: list[str] = []
    parts.append("<!DOCTYPE html><html><head><meta charset='utf-8'>")
    parts.append(f"<title>{esc(title)}</title>")
    parts.append(f"<style>{CSS}</style></head><body>")
    parts.append(f"<h1>{esc(title)}</h1>")
    parts.append(
        f"<p class='muted'>Directory: <code>{esc(scanned_dir)}</code> "
        f"&middot; Generated: {esc(now)} &middot; Files: {len(files)} "
        f"&middot; simcheck v{esc(__version__)}</p>"
    )

    tool_state = [
        ("ssdeep (ppdeep/ssdeep)", HAVE_SSDEEP),
        ("simhash", HAVE_SIMHASH),
        ("minhash (datasketch)", HAVE_MINHASH),
        ("sdhash (binary)", HAVE_SDHASH),
    ]
    parts.append("<div class='summary'><strong>Available similarity tools</strong><ul>")
    for name, ok in tool_state:
        status = "available" if ok else "not installed — skipped"
        parts.append(f"<li>{esc(name)}: <b>{esc(status)}</b></li>")
    parts.append("</ul></div>")

    parts.append("<h2>0. Processing Statistics</h2>")
    parts.append("<table class='stats'><tbody>")
    for k, v in stats.items():
        parts.append(f"<tr><td>{esc(k)}</td><td>{esc(v)}</td></tr>")
    parts.append("</tbody></table>")

    parts.append("<h2>1. Files Overview</h2>")
    parts.append(
        "<table><thead><tr>"
        "<th>File</th><th>Size</th><th>LOC</th>"
        "<th>Stdlib-only</th><th>No 3rd-party</th>"
        "<th>3rd-party imports</th><th>Local imports</th>"
        "<th>#Functions</th><th>#Classes</th><th>Notes</th>"
        "</tr></thead><tbody>"
    )
    for info in files:
        third = ", ".join(sorted(info["third_imports"])) or "—"
        local = ", ".join(sorted(info["local_imports"])) or "—"
        notes = ""
        if info["parse_error"]:
            notes = f"<span style='color:#b0413e'>parse error: {esc(info['parse_error'])}</span>"
        parts.append(
            "<tr>"
            f"<td><code>{esc(info['name'])}</code></td>"
            f"<td>{esc(fmt_bytes(info['size']))}</td>"
            f"<td>{info['loc']}</td>"
            f"<td>{badge(info['stdlib_only'])}</td>"
            f"<td>{badge(info['no_third_party'])}</td>"
            f"<td>{esc(third)}</td>"
            f"<td>{esc(local)}</td>"
            f"<td>{len(info['functions'])}</td>"
            f"<td>{len(info['classes'])}</td>"
            f"<td>{notes}</td>"
            "</tr>"
        )
    parts.append("</tbody></table>")

    stdlib_only = [i for i in files if i["stdlib_only"]]
    no_third = [i for i in files if i["no_third_party"] and not i["stdlib_only"]]

    parts.append("<h2>2. Stdlib-only Scripts</h2>")
    parts.append(
        "<p class='section-note'>Scripts whose imports resolve entirely to the "
        "Python standard library (no third-party and no local imports).</p>"
    )
    if stdlib_only:
        parts.append("<ul>")
        for i in stdlib_only:
            mods = ", ".join(sorted(i["stdlib_imports"])) or "no imports"
            parts.append(f"<li><code>{esc(i['name'])}</code> <span class='muted'>({esc(mods)})</span></li>")
        parts.append("</ul>")
    else:
        parts.append("<p class='muted'>None.</p>")

    if no_third:
        parts.append("<p class='section-note'>Scripts with local-module imports but no third-party imports:</p><ul>")
        for i in no_third:
            parts.append(
                f"<li><code>{esc(i['name'])}</code> &rarr; local: {esc(', '.join(sorted(i['local_imports'])))}</li>"
            )
        parts.append("</ul>")

    parts.append("<h2>3. Third-party Dependencies (requirements.txt)</h2>")
    if req_lines:
        parts.append("<pre>" + esc("\n".join(req_lines)) + "</pre>")
        parts.append(
            "<p class='section-note'>Verify package names before "
            "installing — mappings from import names to PyPI "
            "distributions are heuristic.</p>"
        )
    else:
        parts.append("<p class='muted'>No third-party imports found.</p>")

    import_users: dict[str, set[str]] = defaultdict(set)
    for info in files:
        for m in info["imports"]:
            import_users[m].add(info["name"])
    common = sorted(
        [(m, sorted(v)) for m, v in import_users.items() if len(v) > 1], key=lambda kv: (-len(kv[1]), kv[0])
    )
    parts.append("<h2>4. Imports Shared by Multiple Files</h2>")
    if common:
        parts.append("<table><thead><tr><th>Module</th><th>Files</th><th>Kind</th></tr></thead><tbody>")
        for m, users in common:
            if m in STDLIB:
                kind = "stdlib"
            elif m in local_modules:
                kind = "local"
            else:
                kind = "3rd-party"
            parts.append(f"<tr><td><code>{esc(m)}</code></td><td>{esc(', '.join(users))}</td><td>{esc(kind)}</td></tr>")
        parts.append("</tbody></table>")
    else:
        parts.append("<p class='muted'>No import is used by more than one file.</p>")

    fn_files: dict[str, set[str]] = defaultdict(set)
    fn_locs: dict[str, list[str]] = defaultdict(list)
    for info in files:
        for f in info["functions"]:
            fn_files[f["name"]].add(info["name"])
            fn_locs[f["name"]].append(f"{info['name']}:{f['lineno']}")

    cl_files: dict[str, set[str]] = defaultdict(set)
    cl_locs: dict[str, list[str]] = defaultdict(list)
    for info in files:
        for c in info["classes"]:
            cl_files[c["name"]].add(info["name"])
            cl_locs[c["name"]].append(f"{info['name']}:{c['lineno']}")

    dup_fn = sorted((n, fn_files[n], fn_locs[n]) for n in fn_files if len(fn_files[n]) > 1)
    dup_cl = sorted((n, cl_files[n], cl_locs[n]) for n in cl_files if len(cl_files[n]) > 1)

    parts.append("<h2>5. Functions Defined in More Than One File</h2>")
    if dup_fn:
        parts.append("<table><thead><tr><th>Function</th><th>Files</th><th>Locations</th></tr></thead><tbody>")
        for name, fs, locs in dup_fn:
            parts.append(
                f"<tr><td><code>{esc(name)}</code></td>"
                f"<td>{esc(', '.join(sorted(fs)))}</td>"
                f"<td class='muted'>{esc(', '.join(locs))}</td></tr>"
            )
        parts.append("</tbody></table>")
    else:
        parts.append("<p class='muted'>None.</p>")

    parts.append("<h2>6. Classes Defined in More Than One File</h2>")
    if dup_cl:
        parts.append("<table><thead><tr><th>Class</th><th>Files</th><th>Locations</th></tr></thead><tbody>")
        for name, fs, locs in dup_cl:
            parts.append(
                f"<tr><td><code>{esc(name)}</code></td>"
                f"<td>{esc(', '.join(sorted(fs)))}</td>"
                f"<td class='muted'>{esc(', '.join(locs))}</td></tr>"
            )
        parts.append("</tbody></table>")
    else:
        parts.append("<p class='muted'>None.</p>")

    body_groups: dict[str, list[tuple[str, str, int]]] = defaultdict(list)
    for info in files:
        for f in info["functions"]:
            if f["body_hash"]:
                body_groups[f["body_hash"]].append((info["name"], f["name"], f["lineno"]))
    dup_bodies = {h: v for h, v in body_groups.items() if len(v) > 1}

    parts.append("<h2>7. Duplicate Function Bodies (same logic, any name)</h2>")
    if dup_bodies:
        parts.append("<table><thead><tr><th>Hash</th><th>Occurrences</th></tr></thead><tbody>")
        for h, occ in sorted(dup_bodies.items(), key=lambda kv: -len(kv[1])):
            occ_str = ", ".join(f"{fname}:{ln}(<code>{esc(nm)}</code>)" for fname, nm, ln in occ)
            parts.append(f"<tr><td><code>{esc(h[:12])}</code></td><td>{occ_str}</td></tr>")
        parts.append("</tbody></table>")
    else:
        parts.append("<p class='muted'>None.</p>")

    file_by_hash: dict[str, list[str]] = defaultdict(list)
    for info in files:
        sh = info["hashes"].get("sha256")
        if sh:
            file_by_hash[sh].append(info["name"])
    exact_dups = {h: v for h, v in file_by_hash.items() if len(v) > 1}

    parts.append("<h2>8. Exact Duplicate Files (identical sha256)</h2>")
    if exact_dups:
        parts.append("<table><thead><tr><th>sha256</th><th>Files</th></tr></thead><tbody>")
        for h, names in sorted(exact_dups.items(), key=lambda kv: -len(kv[1])):
            parts.append(f"<tr><td><code>{esc(h[:16])}…</code></td><td>{esc(', '.join(names))}</td></tr>")
        parts.append("</tbody></table>")
    else:
        parts.append("<p class='muted'>None.</p>")

    parts.append("<h2>9. Pairwise File Similarity</h2>")
    parts.append(
        "<p class='section-note'>Text % = difflib ratio &middot; "
        "ssdeep 0–100 (higher = more similar) &middot; "
        "SimHash distance 0–64 (lower = more similar) &middot; "
        "MinHash Jaccard 0–1 (higher = more similar) &middot; "
        "sdhash 0–100 (higher = more similar) &middot; "
        "Best = normalised best score 0–100.</p>"
    )

    cols = [("best", "Best")]
    cols.append(("text", "Text %"))
    if HAVE_SSDEEP:
        cols.append(("ssdeep", "ssdeep"))
    if HAVE_SIMHASH:
        cols.append(("simhash_dist", "SimHash dist"))
    if HAVE_MINHASH:
        cols.append(("minhash", "MinHash Jaccard"))
    if HAVE_SDHASH:
        cols.append(("sdhash", "sdhash"))

    shown = pair_results[:top_n] if top_n > 0 else pair_results
    if shown:
        if top_n > 0 and len(pair_results) > top_n:
            parts.append(f"<p class='section-note'>Showing top {top_n} of {len(pair_results)} pair(s).</p>")
        parts.append("<table><thead><tr><th>File A</th><th>File B</th>")
        for _, label in cols:
            parts.append(f"<th>{esc(label)}</th>")
        parts.append("</tr></thead><tbody>")
        for r in shown:
            parts.append(f"<tr><td><code>{esc(r['a'])}</code></td><td><code>{esc(r['b'])}</code></td>")
            for key, _ in cols:
                v = r.get(key)
                if key == "best":
                    cell = fmt_pct(v)
                elif key == "text":
                    cell = fmt_pct(v)
                elif key == "minhash":
                    cell = fmt_float(v)
                elif v is None:
                    cell = "—"
                else:
                    cell = str(v)
                parts.append(f"<td>{esc(cell)}</td>")
            parts.append("</tr>")
        parts.append("</tbody></table>")
    else:
        parts.append("<p class='muted'>No pairs to display.</p>")

    parts.append("</body></html>")
    return "".join(parts)


def render_markdown(
    files: list[dict],
    pair_results: list[dict],
    local_modules: set[str],
    scanned_dir: Path,
    req_lines: list[str],
    *,
    title: str,
    stats: dict,
    top_n: int,
) -> str:
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    L: list[str] = []
    L.append(f"# {title}")
    L.append("")
    L.append(f"**Directory:** `{scanned_dir}`  ")
    L.append(f"**Generated:** {now}  ")
    L.append(f"**Files:** {len(files)}  ")
    L.append(f"**simcheck:** v{__version__}")
    L.append("")

    L.append("## Available similarity tools")
    L.append("")
    for name, ok in [
        ("ssdeep (ppdeep/ssdeep)", HAVE_SSDEEP),
        ("simhash", HAVE_SIMHASH),
        ("minhash (datasketch)", HAVE_MINHASH),
        ("sdhash (binary)", HAVE_SDHASH),
    ]:
        L.append(f"- {name}: **{'available' if ok else 'not installed — skipped'}**")
    L.append("")

    L.append("## 0. Processing Statistics")
    L.append("")
    L.append("| Key | Value |")
    L.append("| --- | ----- |")
    for k, v in stats.items():
        L.append(f"| {k} | {v} |")
    L.append("")

    L.append("## 1. Files Overview")
    L.append("")
    L.append(
        "| File | Size | LOC | Stdlib-only | No 3rd-party | 3rd-party imports | Local imports | #Funcs | #Classes | Notes |"
    )
    L.append(
        "| ---- | ---- | --- | ----------- | ------------ | ----------------- | ------------- | ------ | -------- | ----- |"
    )
    for info in files:
        third = ", ".join(sorted(info["third_imports"])) or "—"
        local = ", ".join(sorted(info["local_imports"])) or "—"
        notes = ""
        if info["parse_error"]:
            notes = f"parse error: {info['parse_error']}"
        L.append(
            f"| `{info['name']}` | {fmt_bytes(info['size'])} | {info['loc']} "
            f"| {'yes' if info['stdlib_only'] else 'no'} "
            f"| {'yes' if info['no_third_party'] else 'no'} "
            f"| {third} | {local} "
            f"| {len(info['functions'])} | {len(info['classes'])} | {notes} |"
        )
    L.append("")

    stdlib_only = [i for i in files if i["stdlib_only"]]
    L.append("## 2. Stdlib-only Scripts")
    L.append("")
    if stdlib_only:
        for i in stdlib_only:
            mods = ", ".join(sorted(i["stdlib_imports"])) or "no imports"
            L.append(f"- `{i['name']}` ({mods})")
    else:
        L.append("_None._")
    L.append("")

    L.append("## 3. Third-party Dependencies (requirements.txt)")
    L.append("")
    if req_lines:
        L.append("```")
        L.extend(req_lines)
        L.append("```")
    else:
        L.append("_No third-party imports found._")
    L.append("")

    # shared imports
    import_users: dict[str, set[str]] = defaultdict(set)
    for info in files:
        for m in info["imports"]:
            import_users[m].add(info["name"])
    common = sorted(
        [(m, sorted(v)) for m, v in import_users.items() if len(v) > 1], key=lambda kv: (-len(kv[1]), kv[0])
    )
    L.append("## 4. Imports Shared by Multiple Files")
    L.append("")
    if common:
        L.append("| Module | Files | Kind |")
        L.append("| ------ | ----- | ---- |")
        for m, users in common:
            if m in STDLIB:
                kind = "stdlib"
            elif m in local_modules:
                kind = "local"
            else:
                kind = "3rd-party"
            L.append(f"| `{m}` | {', '.join(users)} | {kind} |")
    else:
        L.append("_None._")
    L.append("")

    # dup functions / classes
    fn_files: dict[str, set[str]] = defaultdict(set)
    fn_locs: dict[str, list[str]] = defaultdict(list)
    for info in files:
        for f in info["functions"]:
            fn_files[f["name"]].add(info["name"])
            fn_locs[f["name"]].append(f"{info['name']}:{f['lineno']}")

    cl_files: dict[str, set[str]] = defaultdict(set)
    cl_locs: dict[str, list[str]] = defaultdict(list)
    for info in files:
        for c in info["classes"]:
            cl_files[c["name"]].add(info["name"])
            cl_locs[c["name"]].append(f"{info['name']}:{c['lineno']}")

    dup_fn = sorted((n, fn_files[n], fn_locs[n]) for n in fn_files if len(fn_files[n]) > 1)
    dup_cl = sorted((n, cl_files[n], cl_locs[n]) for n in cl_files if len(cl_files[n]) > 1)

    L.append("## 5. Functions Defined in More Than One File")
    L.append("")
    if dup_fn:
        L.append("| Function | Files | Locations |")
        L.append("| -------- | ----- | --------- |")
        for name, fs, locs in dup_fn:
            L.append(f"| `{name}` | {', '.join(sorted(fs))} | {', '.join(locs)} |")
    else:
        L.append("_None._")
    L.append("")

    L.append("## 6. Classes Defined in More Than One File")
    L.append("")
    if dup_cl:
        L.append("| Class | Files | Locations |")
        L.append("| ----- | ----- | --------- |")
        for name, fs, locs in dup_cl:
            L.append(f"| `{name}` | {', '.join(sorted(fs))} | {', '.join(locs)} |")
    else:
        L.append("_None._")
    L.append("")

    # dup bodies
    body_groups: dict[str, list[tuple[str, str, int]]] = defaultdict(list)
    for info in files:
        for f in info["functions"]:
            if f["body_hash"]:
                body_groups[f["body_hash"]].append((info["name"], f["name"], f["lineno"]))
    dup_bodies = {h: v for h, v in body_groups.items() if len(v) > 1}

    L.append("## 7. Duplicate Function Bodies")
    L.append("")
    if dup_bodies:
        L.append("| Hash | Occurrences |")
        L.append("| ---- | ----------- |")
        for h, occ in sorted(dup_bodies.items(), key=lambda kv: -len(kv[1])):
            occ_str = ", ".join(f"{fname}:{ln}(`{nm}`)" for fname, nm, ln in occ)
            L.append(f"| `{h[:12]}` | {occ_str} |")
    else:
        L.append("_None._")
    L.append("")

    # exact dup files
    file_by_hash: dict[str, list[str]] = defaultdict(list)
    for info in files:
        sh = info["hashes"].get("sha256")
        if sh:
            file_by_hash[sh].append(info["name"])
    exact_dups = {h: v for h, v in file_by_hash.items() if len(v) > 1}

    L.append("## 8. Exact Duplicate Files")
    L.append("")
    if exact_dups:
        L.append("| sha256 | Files |")
        L.append("| ------ | ----- |")
        for h, names in sorted(exact_dups.items(), key=lambda kv: -len(kv[1])):
            L.append(f"| `{h[:16]}…` | {', '.join(names)} |")
    else:
        L.append("_None._")
    L.append("")

    # pairwise
    L.append("## 9. Pairwise File Similarity")
    L.append("")
    shown = pair_results[:top_n] if top_n > 0 else pair_results
    if shown:
        header = ["File A", "File B", "Best", "Text %"]
        if HAVE_SSDEEP:
            header.append("ssdeep")
        if HAVE_SIMHASH:
            header.append("SimHash dist")
        if HAVE_MINHASH:
            header.append("MinHash Jaccard")
        if HAVE_SDHASH:
            header.append("sdhash")
        L.append("| " + " | ".join(header) + " |")
        L.append("| " + " | ".join(["---"] * len(header)) + " |")
        for r in shown:
            row = [f"`{r['a']}`", f"`{r['b']}`", fmt_pct(r.get("best")), fmt_pct(r.get("text"))]
            if HAVE_SSDEEP:
                row.append("—" if r.get("ssdeep") is None else str(r["ssdeep"]))
            if HAVE_SIMHASH:
                row.append("—" if r.get("simhash_dist") is None else str(r["simhash_dist"]))
            if HAVE_MINHASH:
                row.append(fmt_float(r.get("minhash")))
            if HAVE_SDHASH:
                row.append("—" if r.get("sdhash") is None else str(r["sdhash"]))
            L.append("| " + " | ".join(row) + " |")
    else:
        L.append("_No pairs to display._")
    L.append("")
    return "\n".join(L)


def _serialize_files(files: list[dict]) -> list[dict]:
    out = []
    for info in files:
        d = {
            "path": str(info["path"]),
            "name": info["name"],
            "size": info["size"],
            "loc": info["loc"],
            "imports": sorted(info["imports"]),
            "stdlib_imports": sorted(info["stdlib_imports"]),
            "local_imports": sorted(info["local_imports"]),
            "third_imports": sorted(info["third_imports"]),
            "stdlib_only": info["stdlib_only"],
            "no_third_party": info["no_third_party"],
            "functions": info["functions"],
            "classes": info["classes"],
            "parse_error": info["parse_error"],
        }
        h = dict(info.get("hashes", {}))
        if h.get("minhash") is not None:
            h["minhash"] = "present"
        d["hashes"] = h
        out.append(d)
    return out


def render_json(files: list[dict], pair_results: list[dict], *, title: str, stats: dict, top_n: int) -> str:
    shown = pair_results[:top_n] if top_n > 0 else pair_results
    payload = {
        "title": title,
        "version": __version__,
        "generated": datetime.datetime.now().isoformat(timespec="seconds"),
        "tools": {"ssdeep": HAVE_SSDEEP, "simhash": HAVE_SIMHASH, "minhash": HAVE_MINHASH, "sdhash": HAVE_SDHASH},
        "stats": stats,
        "files": _serialize_files(files),
        "pairwise": shown,
    }
    return json.dumps(payload, indent=2, default=str)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Similarity & dependency report for standalone Python scripts.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    ap.add_argument("directory", nargs="?", default=".", help="directory to scan (default: .)")
    ap.add_argument("-o", "--output", default=None, help="output HTML file (default: sim_report.html inside DIR)")
    ap.add_argument("-n", "--no-requirements", action="store_true", help="do not write requirements.txt")
    ap.add_argument(
        "-t", "--threshold", type=float, default=0.0, help="only show pairs whose best similarity score >= N (0-100)"
    )

    # parallel / performance
    ap.add_argument("-j", "--workers", type=int, default=0, help="number of parallel workers (0 = auto = CPU count)")
    ap.add_argument(
        "-m", "--minhash-perm", type=int, default=128, help="number of permutations for MinHash (default: 128)"
    )
    ap.add_argument(
        "-N",
        "--no-hashes",
        action="store_true",
        help="skip expensive hash computations (ssdeep/simhash/minhash/sdhash); sha256 is still computed",
    )
    ap.add_argument(
        "-s", "--sdhash-timeout", type=int, default=120, help="per-call timeout for sdhash in seconds (default: 120)"
    )

    # file selection
    ap.add_argument("-r", "--recursive", action="store_true", help="scan subdirectories recursively")
    ap.add_argument("-i", "--include", default="*.py", help="glob pattern for files to include (default: *.py)")
    ap.add_argument(
        "-e",
        "--exclude",
        action="append",
        default=[],
        help="glob pattern to exclude (repeatable); matches filename or path relative to DIR",
    )
    ap.add_argument("-M", "--min-size", type=int, default=0, help="minimum file size in bytes")
    ap.add_argument(
        "-a", "--max-size", type=int, default=10 * 1024 * 1024, help="maximum file size in bytes (default: 10 MiB)"
    )
    ap.add_argument("-f", "--follow-symlinks", action="store_true", help="follow symlinks while scanning")

    # reporting extras
    ap.add_argument("-T", "--top", type=int, default=0, help="limit pairwise table to top N pairs (0 = all)")
    ap.add_argument("-I", "--title", default="Python Script Similarity Report", help="report title")
    ap.add_argument(
        "-J", "--json", dest="json_out", default=None, metavar="PATH", help="also write a JSON report to PATH"
    )
    ap.add_argument(
        "-A",
        "--markdown",
        dest="markdown_out",
        default=None,
        metavar="PATH",
        help="also write a Markdown report to PATH",
    )
    ap.add_argument(
        "-O", "--open", dest="open_after", action="store_true", help="open the HTML report in a browser when done"
    )

    # CI / behaviour
    ap.add_argument(
        "-F",
        "--fail-on-duplicates",
        action="store_true",
        help="exit with code 2 if any duplicate (functions, classes, bodies or identical files) is found",
    )

    # verbosity
    ap.add_argument("-q", "--quiet", action="store_true", help="suppress progress output")
    ap.add_argument("-v", "--verbose", action="store_true", help="extra progress output")
    ap.add_argument("-V", "--version", action="version", version=f"simcheck {__version__}")

    args = ap.parse_args()
    log = Log(quiet=args.quiet, verbose=args.verbose)

    root = Path(args.directory).resolve()
    if not root.is_dir():
        log.error(f"not a directory: {root}")
        return 1

    if args.sdhash_timeout and args.sdhash_timeout > 0:
        os.environ["SIMCHECK_SDHASH_TIMEOUT"] = str(args.sdhash_timeout)

    workers = args.workers if args.workers > 0 else (os.cpu_count() or 1)

    t_start = time.time()

    py_files = find_py_files(
        root,
        recursive=args.recursive,
        include=args.include,
        exclude=args.exclude,
        follow_symlinks=args.follow_symlinks,
        min_size=args.min_size,
        max_size=args.max_size,
    )
    if not py_files:
        log.error(f"no files matching {args.include!r} found in {root}")
        return 0

    local_modules = {p.stem for p in py_files}
    log.info(f"[*] Found {len(py_files)} file(s) in {root}")

    t_an = time.time()
    files = analyze_all(
        py_files, workers=workers, minhash_perm=args.minhash_perm, compute_hashes_flag=not args.no_hashes, log=log
    )
    elapsed_analysis = time.time() - t_an

    # classify imports + flags
    for info in files:
        stdlib_imports, local_imports, third_imports = set(), set(), set()
        for m in info["imports"]:
            if m in STDLIB:
                stdlib_imports.add(m)
            elif m in local_modules:
                local_imports.add(m)
            else:
                third_imports.add(m)
        info["stdlib_imports"] = stdlib_imports
        info["local_imports"] = local_imports
        info["third_imports"] = third_imports
        info["stdlib_only"] = not (local_imports or third_imports)
        info["no_third_party"] = not third_imports
        log.debug(
            f"    - {info['name']}: "
            f"{len(info['functions'])} fn / {len(info['classes'])} cls / "
            f"3rd-party={sorted(third_imports) or 'none'}"
        )

    req_lines: list[str] = []
    for mod in sorted({m for i in files for m in i["third_imports"]}):
        pkg = pip_name(mod)
        req_lines.append(f"{pkg}  # imported as '{mod}'" if pkg != mod else pkg)
    if not args.no_requirements:
        req_path = root / "requirements.txt"
        try:
            req_path.write_text("\n".join(req_lines) + ("\n" if req_lines else ""), encoding="utf-8")
            log.info(f"[*] Wrote {req_path} ({len(req_lines)} entries)")
        except OSError as e:
            log.error(f"could not write requirements.txt: {e}")

    pair_results, elapsed_pairs = compute_pairs(files, workers=workers, threshold=args.threshold, log=log)

    fn_files: dict[str, set[str]] = defaultdict(set)
    cl_files: dict[str, set[str]] = defaultdict(set)
    for info in files:
        for f in info["functions"]:
            fn_files[f["name"]].add(info["name"])
        for c in info["classes"]:
            cl_files[c["name"]].add(info["name"])
    dup_fn_n = sum(1 for v in fn_files.values() if len(v) > 1)
    dup_cl_n = sum(1 for v in cl_files.values() if len(v) > 1)

    body_groups: dict[str, list] = defaultdict(list)
    for info in files:
        for f in info["functions"]:
            if f["body_hash"]:
                body_groups[f["body_hash"]].append(f)
    dup_bodies_n = sum(1 for v in body_groups.values() if len(v) > 1)

    file_by_hash: dict[str, list[str]] = defaultdict(list)
    for info in files:
        sh = info["hashes"].get("sha256")
        if sh:
            file_by_hash[sh].append(info["name"])
    exact_dup_n = sum(1 for v in file_by_hash.values() if len(v) > 1)

    any_dupes = bool(dup_fn_n or dup_cl_n or dup_bodies_n or exact_dup_n)

    stats = {
        "Total files analyzed": len(files),
        "Stdlib-only files": sum(1 for i in files if i["stdlib_only"]),
        "Files with no 3rd-party imports": sum(1 for i in files if i["no_third_party"]),
        "Duplicate function names": dup_fn_n,
        "Duplicate class names": dup_cl_n,
        "Duplicate function bodies": dup_bodies_n,
        "Exact duplicate file groups": exact_dup_n,
        "Pairs evaluated (above threshold)": len(pair_results),
        "Analysis time (s)": f"{elapsed_analysis:.2f}",
        "Pairwise time (s)": f"{elapsed_pairs:.2f}",
        "Total elapsed (s)": f"{time.time() - t_start:.2f}",
        "Workers": workers,
        "Hashes computed": "no" if args.no_hashes else "yes",
    }

    out_path = Path(args.output) if args.output else (root / "sim_report.html")
    html_doc = render_report(
        files, pair_results, local_modules, root, req_lines, title=args.title, stats=stats, top_n=args.top
    )
    out_path.write_text(html_doc, encoding="utf-8")
    log.info(f"[*] Wrote HTML report: {out_path}")

    if args.json_out:
        jp = Path(args.json_out)
        jp.write_text(render_json(files, pair_results, title=args.title, stats=stats, top_n=args.top), encoding="utf-8")
        log.info(f"[*] Wrote JSON report: {jp}")

    if args.markdown_out:
        mp = Path(args.markdown_out)
        mp.write_text(
            render_markdown(
                files, pair_results, local_modules, root, req_lines, title=args.title, stats=stats, top_n=args.top
            ),
            encoding="utf-8",
        )
        log.info(f"[*] Wrote Markdown report: {mp}")

    if args.open_after:
        try:
            webbrowser.open(out_path.resolve().as_uri())
        except Exception as e:
            log.error(f"could not open browser: {e}")

    if args.fail_on_duplicates and any_dupes:
        log.info("[!] Duplicates detected → exiting with code 2")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
