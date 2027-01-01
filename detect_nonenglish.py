#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a multi-backend CLI that finds non-English content in text files, reporting per-file and optionally per-line findings in a text or JSON report.

## Goal
Given one or more files or directories, the tool discovers candidate text files by extension, scans them with a pluggable language-detection backend in worker processes, and writes a report (default noneng.txt or noneng.json). --list-backends prints backend availability. Exit codes: 0 on success (including when nothing is found and after --list-backends), 2 when the selected backend cannot be initialized; missing --backend, empty paths and an out-of-range --min-confidence are argparse errors (exit 2 via parser.error).

## Detection backends
Base class Backend: class attribute name: str; method detect(self, text: str) -> tuple[str, float, bool] returning (ISO-ish code, confidence 0.0-1.0, reliable flag); the base implementation raises NotImplementedError. Each concrete backend imports its library lazily in __init__ and never raises on odd input: blank, too-short or undetectable text and any internal exception yield the backend's unknown tuple ("und" for most, "un" for pycld2) with 0.0 and False:
- Gcld3Backend (name "gcld3"): gcld3.NNetLanguageIdentifier(min_num_bytes=0, max_num_bytes=10000); detect trims input to 10000 characters and returns (language or "und", probability, is_reliable).
- Pycld2Backend (name "pycld2"): pycld2.detect(text) gives (reliable, indexes, details); use details[0] = (name, code, language name, percent confidence); return (code.lower() or "un", percent / 100.0, reliable).
- LangdetectBackend (name "langdetect"): set langdetect.DetectorFactory.seed = 0 for determinism; use detect_langs(text); return the top (lang, prob) with reliable True; requires at least 3 stripped characters.
- LinguaBackend (name "lingua"): LanguageDetectorBuilder.from_all_languages().build(); use compute_language_confidence_values(text); return the top value's language iso_code_639_1 name lowercased; requires at least 3 stripped characters.
- FastLangdetectBackend (name "fast_langdetect"): fast_langdetect.detect(text) accepting either a dict or a list of dicts with "lang"/"score" keys; return the first result with the language lowercased and reliable True.
BACKEND_REGISTRY maps the five names to the classes; _BACKEND_CACHE memoizes instances; _get_backend(name: str) -> Backend constructs on first use; _backend_status(name: str) -> str instantiates a fresh instance and returns "available", "not installed" (ImportError) or "error: <exc>".

## Data model
@dataclass LineFinding: line_num: int; text: str; lang: str; confidence: float.
@dataclass FileResult: path: str; language: Optional[str] = None; confidence: float = 0.0; non_english_lines: list[LineFinding] (default empty); error: Optional[str] = None.

## Core functions
- _is_finding(lang: str, confidence: float, min_confidence: float) -> bool: false for an empty language; the base code is the part before the first hyphen; false for en, und, un and unknown; otherwise confidence >= min_confidence.
- _read_text(path: Path) -> Optional[str]: try utf-8, latin-1, cp1252 via read_text; OSError returns None immediately; undecodable in all three returns None.
- _process_file(task: tuple[str, str, bool, float, int]) -> FileResult, task = (path_str, backend_name, detailed, min_confidence, max_bytes): stat size above max_bytes sets error "file too large (> <MB> MB)"; stat failure sets "cannot access file: <exc>"; undecodable sets "cannot decode file"; otherwise detect on the first SAMPLE_CHARS = 10000 characters when the stripped sample has at least MIN_LINE_LEN = 3 characters. Non-detailed mode records (language, confidence) only when the file-level detection is a finding. Detailed mode additionally runs detect per stripped line of length >= 3; each finding line becomes a LineFinding with text truncated to 240 characters (an ellipsis character appended when truncated); when findings exist the file's language is the most common finding language (Counter.most_common) and its confidence the maximum; with no findings the file-level result stands as in simple mode. Backend instances are cached per worker process via _get_backend.
- _discover_files(paths: Sequence[str], extensions: set[str], exclude_dirs: set[str]) -> list[Path]: explicit files kept when their lowercased suffix is in extensions; directories walked with the scandir rglob helper (which already skips symlinks and the _RGLIB_SKIP_DIRS set); candidates must be files (OSError tolerated), suffix-matching, and have no path part in exclude_dirs; nonexistent paths print a stderr warning; results are deduplicated by resolved path and returned sorted.
- _build_report(backend_name, paths, files_scanned, results, errors, min_confidence, detailed) -> dict with keys backend, generated (local "%Y-%m-%d %H:%M:%S"), paths, files_scanned, files_with_findings (results having a language), min_confidence, detailed, results (asdict of each FileResult), errors (path/error dicts).
- _write_text_report(output_path, report): "=" * 60 banner, header fields (backend, generated, comma-joined paths, counts, min confidence, detailed flag); one "File: <path>" block per result with Language/Confidence lines and per-finding "L<n> [<lang>] (<conf>)" plus an indented text line; "No non-English content detected." when there are no results; then an errors section when any.
- _write_json_report(output_path, report): json.dump with indent=2 and ensure_ascii=False.

## CLI
prog "detect_nonenglish.py", RawDescriptionHelpFormatter with an examples epilog. --backend/-b: choices = sorted registry names. Positional paths (nargs="*"). -e/--extensions (nargs="+", default []): extra extensions merged lowercased into DEFAULT_EXTENSIONS (a fixed ~45-entry source/doc/config set including .txt .md .rst .py .js .ts .json .yaml .xml .html .css .csv .log .sh .java .cpp .c .go .rs .rb .php .sql .tex). --exclude-dirs (nargs="+", default []): extra skipped directory names merged into DEFAULT_EXCLUDE_DIRS (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, node_modules, .venv, venv, .tox, .nox, build, dist, target, .idea, .vscode). -o/--output default None. -f/--format choices text/json default None, overriding the extension-inferred format. -l/--detailed store_true. --min-confidence float default 0.5 (DEFAULT_MIN_CONFIDENCE). -j/--workers int default 8 (DEFAULT_WORKERS). --max-size-mb int default 10 (DEFAULT_MAX_BYTES = 10485760). --list-backends store_true.

## Behavior and invariants
- Validation order in main: --list-backends prints "Available backends:" then one "  <name padded to 16> <status>" line per sorted name and returns 0; then --backend is required (parser.error with a hint to --list-backends), at least one path is required, and 0.0 <= min-confidence <= 1.0 is enforced; backend instantiation failure prints "error: cannot initialize backend '<name>': <exc>" to stderr and returns 2.
- stderr progress: "Scanning with backend: <name>" and "Found <n> candidate files.". Execution uses concurrent.futures.ProcessPoolExecutor with max_workers = max(1, min(workers, len(tasks))); progress prints to stderr every 25 completions and at the end using a carriage-return refresh; a crashed worker becomes a FileResult with error "worker crashed: <exc>". Results and errors are sorted by path before report building.
- Output resolution: format = --format when given, else "json" when the output path ends case-insensitively with ".json", else "text"; the output path defaults to noneng.json or noneng.txt accordingly. A final stdout block prints backend, files scanned, files with hits, error count and the resolved report path. Returns 0 past validation.

## Constraints
; from __future__ import annotations. Stdlib plus the five backend libraries gcld3, pycld2, langdetect, lingua-language-detector and fast-langdetect, each required only when its backend is selected; concurrent.futures for the pool. Keep the scandir-based rglob walker, the per-process backend cache, and the deterministic langdetect seed.
"""

from __future__ import annotations
import argparse
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import sys
from typing import Optional, Sequence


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


DEFAULT_EXTENSIONS: frozenset[str] = frozenset({
    ".txt",
    ".csv",
    ".tsv",
    ".log",
    ".md",
    ".rst",
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".vue",
    ".html",
    ".css",
    ".json",
    ".xml",
    ".yaml",
    ".yml",
    ".ini",
    ".cfg",
    ".conf",
    ".toml",
    ".env",
    ".properties",
    ".sh",
    ".bash",
    ".bat",
    ".ps1",
    ".java",
    ".cpp",
    ".c",
    ".h",
    ".hpp",
    ".cs",
    ".go",
    ".rs",
    ".rb",
    ".php",
    ".pl",
    ".r",
    ".sql",
    ".swift",
    ".kt",
    ".scala",
    ".lua",
    ".tex",
    ".bib",
    ".gitignore",
    ".dockerfile",
})

DEFAULT_EXCLUDE_DIRS: frozenset[str] = frozenset({
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "node_modules",
    ".venv",
    "venv",
    ".tox",
    ".nox",
    "build",
    "dist",
    "target",
    ".idea",
    ".vscode",
})

DEFAULT_MAX_BYTES = 10 * 1024 * 1024
DEFAULT_WORKERS = 8
DEFAULT_MIN_CONFIDENCE = 0.5
SAMPLE_CHARS = 10_000
MIN_LINE_LEN = 3


@dataclass
class LineFinding:
    line_num: int
    text: str
    lang: str
    confidence: float


@dataclass
class FileResult:
    path: str
    language: Optional[str] = None
    confidence: float = 0.0
    non_english_lines: list[LineFinding] = field(default_factory=list)
    error: Optional[str] = None


class Backend:
    name: str = "base"

    def detect(self, text: str) -> tuple[str, float, bool]:  # pragma: no cover
        raise NotImplementedError


class Gcld3Backend(Backend):
    name = "gcld3"

    def __init__(self) -> None:

        import gcld3

        self._det = gcld3.NNetLanguageIdentifier(min_num_bytes=0, max_num_bytes=10_000)

    def detect(self, text: str) -> tuple[str, float, bool]:
        if not text or not text.strip():
            return "und", 0.0, False
        try:
            r = self._det.FindLanguage(text=text[:10_000])
        except Exception:
            return "und", 0.0, False
        return ((r.language or "und"), float(r.probability or 0.0), bool(r.is_reliable))


class Pycld2Backend(Backend):
    name = "pycld2"

    def __init__(self) -> None:

        import pycld2 as cld2

        self._cld2 = cld2

    def detect(self, text: str) -> tuple[str, float, bool]:
        if not text or not text.strip():
            return "un", 0.0, False
        try:
            reliable, _, details = self._cld2.detect(text)
        except Exception:
            return "un", 0.0, False
        if not details:
            return "un", 0.0, False
        _name, code, _lang, conf = details[0]
        return (code or "un").lower(), float(conf or 0.0) / 100.0, bool(reliable)


class LangdetectBackend(Backend):
    name = "langdetect"

    def __init__(self) -> None:

        from langdetect import DetectorFactory, detect_langs

        DetectorFactory.seed = 0
        self._detect_langs = detect_langs

    def detect(self, text: str) -> tuple[str, float, bool]:
        if not text or len(text.strip()) < 3:
            return "und", 0.0, False
        try:
            langs = self._detect_langs(text)
        except Exception:
            return "und", 0.0, False
        if not langs:
            return "und", 0.0, False
        top = langs[0]
        return top.lang, float(top.prob), True


class LinguaBackend(Backend):
    name = "lingua"

    def __init__(self) -> None:

        from lingua import LanguageDetectorBuilder

        self._det = LanguageDetectorBuilder.from_all_languages().build()

    def detect(self, text: str) -> tuple[str, float, bool]:
        if not text or len(text.strip()) < 3:
            return "und", 0.0, False
        try:
            values = self._det.compute_language_confidence_values(text)
        except Exception:
            return "und", 0.0, False
        if not values:
            return "und", 0.0, False
        top = values[0]
        iso = getattr(top.language, "iso_code_639_1", None)
        code = iso.name.lower() if iso is not None else "und"
        return code, float(top.value), True


class FastLangdetectBackend(Backend):
    name = "fast_langdetect"

    def __init__(self) -> None:

        from fast_langdetect import detect

        self._detect = detect

    def detect(self, text: str) -> tuple[str, float, bool]:
        if not text or not text.strip():
            return "und", 0.0, False
        try:
            r = self._detect(text)
        except Exception:
            return "und", 0.0, False
        if isinstance(r, list):
            if not r:
                return "und", 0.0, False
            r = r[0]
        if not isinstance(r, dict):
            return "und", 0.0, False
        return (str(r.get("lang", "und")).lower(), float(r.get("score", 0.0)), True)


BACKEND_REGISTRY: dict[str, type[Backend]] = {
    Gcld3Backend.name: Gcld3Backend,
    Pycld2Backend.name: Pycld2Backend,
    LangdetectBackend.name: LangdetectBackend,
    LinguaBackend.name: LinguaBackend,
    FastLangdetectBackend.name: FastLangdetectBackend,
}

_BACKEND_CACHE: dict[str, Backend] = {}


def _get_backend(name: str) -> Backend:
    backend = _BACKEND_CACHE.get(name)
    if backend is None:
        backend = BACKEND_REGISTRY[name]()
        _BACKEND_CACHE[name] = backend
    return backend


def _backend_status(name: str) -> str:
    try:
        BACKEND_REGISTRY[name]()
        return "available"
    except ImportError:
        return "not installed"
    except Exception as exc:  # pragma: no cover
        return f"error: {exc}"


def _is_finding(lang: str, confidence: float, min_confidence: float) -> bool:
    if not lang:
        return False
    base = lang.lower().split("-", 1)[0]
    if base in ("en", "und", "un", "unknown"):
        return False
    return confidence >= min_confidence


def _read_text(path: Path) -> Optional[str]:
    for enc in ("utf-8", "latin-1", "cp1252"):
        try:
            return path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
        except OSError:
            return None
    return None


def _process_file(task: tuple[str, str, bool, float, int]) -> FileResult:
    path_str, backend_name, detailed, min_conf, max_bytes = task
    path = Path(path_str)
    result = FileResult(path=path_str)

    try:
        if path.stat().st_size > max_bytes:
            result.error = f"file too large (> {max_bytes // (1024 * 1024)} MB)"
            return result
    except OSError as exc:
        result.error = f"cannot access file: {exc}"
        return result

    text = _read_text(path)
    if text is None:
        result.error = "cannot decode file"
        return result

    backend = _get_backend(backend_name)

    sample = text[:SAMPLE_CHARS]
    if len(sample.strip()) < MIN_LINE_LEN:
        return result

    lang, conf, _reliable = backend.detect(sample)
    file_is_non_english = _is_finding(lang, conf, min_conf)

    if not detailed:
        if file_is_non_english:
            result.language = lang
            result.confidence = conf
        return result

    findings: list[LineFinding] = []
    for idx, raw in enumerate(text.splitlines(), 1):
        stripped = raw.strip()
        if len(stripped) < MIN_LINE_LEN:
            continue
        l_lang, l_conf, _ = backend.detect(stripped)
        if _is_finding(l_lang, l_conf, min_conf):
            findings.append(
                LineFinding(
                    line_num=idx,
                    text=stripped if len(stripped) <= 240 else stripped[:240] + "…",
                    lang=l_lang,
                    confidence=l_conf,
                )
            )

    if findings:
        dominant = Counter(f.lang for f in findings).most_common(1)[0][0]
        result.language = dominant
        result.confidence = max(f.confidence for f in findings)
        result.non_english_lines = findings
    elif file_is_non_english:
        result.language = lang
        result.confidence = conf

    return result


def _discover_files(paths: Sequence[str], extensions: set[str], exclude_dirs: set[str]) -> list[Path]:
    found: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            if p.suffix.lower() in extensions:
                found.add(p.resolve())
            continue
        if not p.is_dir():
            print(f"warning: skipping non-existent path: {p}", file=sys.stderr)
            continue
        for candidate in rglob(p, "*"):
            try:
                if not candidate.is_file():
                    continue
            except OSError:
                continue
            if candidate.suffix.lower() not in extensions:
                continue
            if any(part in exclude_dirs for part in candidate.parts):
                continue
            found.add(candidate.resolve())
    return sorted(found)


def _build_report(
    backend_name: str,
    paths: Sequence[str],
    files_scanned: int,
    results: list[FileResult],
    errors: list[FileResult],
    min_confidence: float,
    detailed: bool,
) -> dict:
    files_with_findings = sum(1 for r in results if r.language)
    return {
        "backend": backend_name,
        "generated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "paths": [str(p) for p in paths],
        "files_scanned": files_scanned,
        "files_with_findings": files_with_findings,
        "min_confidence": min_confidence,
        "detailed": detailed,
        "results": [asdict(r) for r in results],
        "errors": [{"path": r.path, "error": r.error} for r in errors],
    }


def _write_text_report(output_path: Path, report: dict) -> None:
    bar = "=" * 60
    with output_path.open("w", encoding="utf-8") as fh:
        fh.write(f"{bar}\n")
        fh.write("Non-English Text Detection Report\n")
        fh.write(f"{bar}\n")
        fh.write(f"Backend            : {report['backend']}\n")
        fh.write(f"Generated          : {report['generated']}\n")
        fh.write(f"Paths              : {', '.join(report['paths'])}\n")
        fh.write(f"Files scanned      : {report['files_scanned']}\n")
        fh.write(f"Files with findings: {report['files_with_findings']}\n")
        fh.write(f"Min confidence     : {report['min_confidence']}\n")
        fh.write(f"Detailed mode      : {report['detailed']}\n")
        fh.write(f"{bar}\n\n")

        results = report["results"]
        if not results:
            fh.write("No non-English content detected.\n\n")
        else:
            for r in results:
                fh.write(f"{'-' * 60}\n")
                fh.write(f"File: {r['path']}\n")
                fh.write(f"  Language  : {r.get('language') or '?'}\n")
                fh.write(f"  Confidence: {r.get('confidence', 0.0):.3f}\n")
                findings = r.get("non_english_lines") or []
                if findings:
                    fh.write(f"  Non-English lines: {len(findings)}\n")
                    for line in findings:
                        fh.write(f"    L{line['line_num']} [{line['lang']}] ({line['confidence']:.3f})\n")
                        fh.write(f"      {line['text']}\n")
                fh.write("\n")

        errors = report["errors"]
        if errors:
            fh.write(f"{bar}\n")
            fh.write(f"Errors encountered: {len(errors)}\n")
            fh.write(f"{bar}\n")
            for e in errors:
                fh.write(f"  {e['path']}: {e['error']}\n")


def _write_json_report(output_path: Path, report: dict) -> None:
    with output_path.open("w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="detect_nonenglish.py",
        description="Find non-English content in text files using a chosen backend.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  detect_nonenglish.py --backend langdetect ./src\n"
            "  detect_nonenglish.py --backend lingua -l -o report.json ./src\n"
            "  detect_nonenglish.py --backend gcld3 file1.py file2.md\n"
        ),
    )
    parser.add_argument("--backend", "-b", choices=sorted(BACKEND_REGISTRY), help="Language-detection backend to use.")
    parser.add_argument("paths", nargs="*", help="Files and/or directories to scan.")
    parser.add_argument(
        "-e", "--extensions", nargs="+", default=[], help="Additional file extensions to include (e.g. '.foo .bar')."
    )
    parser.add_argument(
        "--exclude-dirs", nargs="+", default=[], help="Additional directory names to skip (e.g. 'vendor tmp')."
    )
    parser.add_argument(
        "-o", "--output", default=None, help="Output report path. Extension decides the format (.txt/.json)."
    )
    parser.add_argument(
        "-f",
        "--format",
        choices=["text", "json"],
        default=None,
        help="Force output format (overrides the one inferred from --output).",
    )
    parser.add_argument(
        "-l", "--detailed", action="store_true", help="Also scan and report each non-English line within files."
    )
    parser.add_argument(
        "--min-confidence",
        type=float,
        default=DEFAULT_MIN_CONFIDENCE,
        help=f"Minimum confidence (0.0-1.0) for a detection to be reported (default: {DEFAULT_MIN_CONFIDENCE}).",
    )
    parser.add_argument(
        "-j",
        "--workers",
        type=int,
        default=DEFAULT_WORKERS,
        help=f"Number of worker processes (default: {DEFAULT_WORKERS}).",
    )
    parser.add_argument(
        "--max-size-mb",
        type=int,
        default=DEFAULT_MAX_BYTES // (1024 * 1024),
        help="Maximum file size in MB to analyse (default: 10).",
    )
    parser.add_argument("--list-backends", action="store_true", help="List available backends and exit.")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    from concurrent.futures import ProcessPoolExecutor, as_completed

    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.list_backends:
        print("Available backends:")
        for name in sorted(BACKEND_REGISTRY):
            print(f"  {name:<16} {_backend_status(name)}")
        return 0

    if not args.backend:
        parser.error("--backend is required (use --list-backends to see options).")
    if not args.paths:
        parser.error("at least one file or directory path is required.")
    if not 0.0 <= args.min_confidence <= 1.0:
        parser.error("--min-confidence must be between 0.0 and 1.0.")

    try:
        _get_backend(args.backend)
    except Exception as exc:
        print(f"error: cannot initialize backend {args.backend!r}: {exc}", file=sys.stderr)
        return 2

    extensions = set(DEFAULT_EXTENSIONS)
    extensions.update(ext.lower() for ext in args.extensions)
    exclude_dirs = set(DEFAULT_EXCLUDE_DIRS) | set(args.exclude_dirs)

    print(f"Scanning with backend: {args.backend}", file=sys.stderr)
    files = _discover_files(args.paths, extensions, exclude_dirs)
    print(f"Found {len(files)} candidate files.", file=sys.stderr)

    max_bytes = args.max_size_mb * 1024 * 1024
    tasks = [(str(f), args.backend, args.detailed, args.min_confidence, max_bytes) for f in files]

    results: list[FileResult] = []
    errors: list[FileResult] = []

    if tasks:
        workers = max(1, min(args.workers, len(tasks)))
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_process_file, t): t for t in tasks}
            total = len(futures)
            done = 0
            for future in as_completed(futures):
                done += 1
                if done % 25 == 0 or done == total:
                    print(f"\rProgress: {done}/{total} files processed", file=sys.stderr, end="", flush=True)
                try:
                    r = future.result()
                except Exception as exc:  # pragma: no cover
                    path = futures[future][0]
                    r = FileResult(path=path, error=f"worker crashed: {exc}")
                if r.error:
                    errors.append(r)
                elif r.language or r.non_english_lines:
                    results.append(r)
            print(file=sys.stderr)

    results.sort(key=lambda r: r.path)
    errors.sort(key=lambda r: r.path)

    report = _build_report(
        backend_name=args.backend,
        paths=args.paths,
        files_scanned=len(files),
        results=results,
        errors=errors,
        min_confidence=args.min_confidence,
        detailed=args.detailed,
    )

    output = args.output
    fmt = args.format
    if fmt is None:
        if output and output.lower().endswith(".json"):
            fmt = "json"
        else:
            fmt = "text"
    if output is None:
        output = "noneng.json" if fmt == "json" else "noneng.txt"

    output_path = Path(output)
    if fmt == "json":
        _write_json_report(output_path, report)
    else:
        _write_text_report(output_path, report)

    bar = "=" * 60
    print(bar)
    print(f"Backend          : {args.backend}")
    print(f"Files scanned    : {report['files_scanned']}")
    print(f"Files with hits  : {report['files_with_findings']}")
    print(f"Errors           : {len(report['errors'])}")
    print(f"Report written to: {output_path.resolve()}")
    print(bar)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
