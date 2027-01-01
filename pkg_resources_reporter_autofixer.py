#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a scanner that reports deprecated pkg_resources usage in Python files under the current directory and can mechanically rewrite it to importlib.metadata and importlib.resources equivalents using an 8-process pool.

## Goal
Walk the current working directory for .py files, find every pkg_resources import and call, classify each finding as autofixable or manual, print a per-file report, and optionally (with -a) rewrite files: known call patterns become importlib equivalents, plain pkg_resources imports are deleted and the needed importlib imports are added at the top. Aliased imports (import x as y, from x import y as z) are never rewritten.

## Interface
Dataclasses (plain, not frozen):
- Finding(path: Path, lineno: int, col: int, line: str, kind: str, pattern: str = "", autofixable: bool = False); kind is one of "import", "usage_known", "usage_unknown".
- FileReport(path: Path, findings: list[Finding] = factory, needs_metadata: bool = False, needs_resources: bool = False, has_pkg_resources_import: bool = False) with property has_findings -> bool.
Functions:
- scan_file(path: Path) -> FileReport: line-oriented detection described below.
- autofix_file(path: Path) -> tuple[bool, list[str]]: returns whether the file changed plus human-readable notes (replaced counts, removed import statements, the added-imports note, and the aliased-import warning).
- iter_python_files(root: Path) -> Iterator[Path]: rglob(root, "*.py") minus any path with a part in SKIPPED_DIRS, files only.
- _build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int; entry raise SystemExit(main()).
Pattern tables:
- IMPORT_RE: line-anchored VERBOSE regex matching optional leading whitespace, then import pkg_resources or from pkg_resources import names, then an optional comment; named groups indent, stmt, names.
- USAGE_PATTERNS: ordered list of (regex, replacement, needs_metadata, needs_resources) tuples:
  1. pkg_resources.get_distribution(X).version -> importlib.metadata.version(X) (metadata)
  2. pkg_resources.get_distribution(X) -> importlib.metadata.distribution(X) (metadata)
  3. pkg_resources.resource_string(P, R) -> importlib.resources.files(P).joinpath(R).read_bytes() (resources)
  4. pkg_resources.resource_text(P, R) -> importlib.resources.files(P).joinpath(R).read_text(encoding='utf-8') (resources)
  5. pkg_resources.resource_filename(P, R) -> str(importlib.resources.files(P).joinpath(R)) (resources)
  6. pkg_resources.resource_stream(P, R) -> importlib.resources.files(P).joinpath(R).open('rb') (resources)
  7. pkg_resources.require(X) -> importlib.metadata.requires(X) (metadata)
  8. pkg_resources.DistributionNotFound -> importlib.metadata.PackageNotFoundError (metadata)
  Each regex tolerates whitespace inside the parentheses and captures the argument text for backreferences; order matters - the .version form must run before bare get_distribution.
- GENERIC_USAGE_RE: any pkg_resources.NAME attribute access (kind usage_unknown, not autofixable).
- ALIAS_RE: detects "as name" clauses.
- SKIPPED_DIRS: frozenset of .git, __pycache__, .venv, venv, env, .tox, build, dist, .eggs. POOL_SIZE = 8. The shared _RGLIB_SKIP_DIRS and scandir-based rglob walker (skips symlinks and heavy directories) are required.

## Behavior & Invariants
scan_file: an unreadable or undecodable file yields a single Finding (lineno 0, col 0, line "<unreadable: {exc}>", kind usage_unknown, not autofixable). Otherwise, per source line: an IMPORT_RE match records kind "import" (autofixable) and sets has_pkg_resources_import; every USAGE_PATTERNS match records kind "usage_known" (autofixable) and ORs the needs_metadata / needs_resources flags; every GENERIC_USAGE_RE match NOT already covered by a usage_known match on the same line (same-line span containment check) records kind "usage_unknown" (not autofixable). Columns are 1-based.
autofix_file: apply all USAGE_PATTERNS with subn in order, noting each non-zero replacement ("replaced {n} occurrence(s) of {pattern!r}") and ORing the needs flags; then drop import lines matched by IMPORT_RE unless the statement or the imported names contain an alias (ALIAS_RE) - aliased imports stay and add the warning note "WARNING: aliased pkg_resources import left untouched; manual review required"; removed imports are noted ("removed import: {stmt}"). When any replacement happened or an import was removed, prepend "import importlib.metadata" and/or "import importlib.resources" lines to the top as needed. Write back utf-8 only when the text actually changed; otherwise return (False, notes). Unreadable input returns (False, ["cannot read {path}"]).
main: root is the current directory; no .py files prints "no .py files found" and exits 0. A multiprocessing.Pool of POOL_SIZE workers runs scan_file via apply_async per file (worker exceptions are logged via loguru and that file is skipped); reports are sorted by path. Files with findings print "== {path} ==" then per finding "  {lineno}:{col}  [{AUTOFIX|MANUAL}] ({kind})  {pattern!r}" and "      | {stripped source line}" - suppressed by -q, though counts still accumulate. Summary block: "scanned files      : {n}", "files with findings: {n}", "total findings     : {n}". With -a: print "--autofix enabled--", then a second Pool(8) runs autofix_file over exactly the files that had findings; changed files print "  fixed: {path}" plus "      - {note}" lines; unchanged files with notes print "  no-op: {path}" plus notes; worker errors are logged. Final line "files autofixed    : {n}". Exit code: 0 when there are no findings or -a was not given; 1 when findings exist AND -a ran.
loguru is imported inside main and used only for error logging.

## Constraints
Stdlib: argparse, collections.abc, dataclasses, fnmatch, os, pathlib, re, sys, multiprocessing (imported inside main). Third-party: loguru only. Keep the regex-table design (the same table drives scan and fix), the 8-process pools, and the exact output strings. Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required; main guarded.
"""

from __future__ import annotations
import argparse
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys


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


IMPORT_RE: re.Pattern[str] = re.compile(
    r"""^(?P<indent>\s*)(?P<stmt>(?:import|from)\s+pkg_resources(?:\s+import\s+(?P<names>[^\n#]+))?)\s*(?P<comment>#.*)?$""",
    re.VERBOSE,
)

USAGE_PATTERNS: list[tuple[re.Pattern[str], str, bool, bool]] = [
    (
        re.compile(r"pkg_resources\.get_distribution\(\s*([^)]+?)\s*\)\.version"),
        r"importlib.metadata.version(\1)",
        True,
        False,
    ),
    (
        re.compile(r"pkg_resources\.get_distribution\(\s*([^)]+?)\s*\)"),
        r"importlib.metadata.distribution(\1)",
        True,
        False,
    ),
    (
        re.compile(r"pkg_resources\.resource_string\(\s*([^,]+?)\s*,\s*([^)]+?)\s*\)"),
        r"importlib.resources.files(\1).joinpath(\2).read_bytes()",
        False,
        True,
    ),
    (
        re.compile(r"pkg_resources\.resource_text\(\s*([^,]+?)\s*,\s*([^)]+?)\s*\)"),
        r"importlib.resources.files(\1).joinpath(\2).read_text(encoding='utf-8')",
        False,
        True,
    ),
    (
        re.compile(r"pkg_resources\.resource_filename\(\s*([^,]+?)\s*,\s*([^)]+?)\s*\)"),
        r"str(importlib.resources.files(\1).joinpath(\2))",
        False,
        True,
    ),
    (
        re.compile(r"pkg_resources\.resource_stream\(\s*([^,]+?)\s*,\s*([^)]+?)\s*\)"),
        r"importlib.resources.files(\1).joinpath(\2).open('rb')",
        False,
        True,
    ),
    (re.compile(r"pkg_resources\.require\(\s*([^)]+?)\s*\)"), r"importlib.metadata.requires(\1)", True, False),
    (re.compile(r"pkg_resources\.DistributionNotFound"), r"importlib.metadata.PackageNotFoundError", True, False),
]

GENERIC_USAGE_RE: re.Pattern[str] = re.compile(r"pkg_resources\.([A-Za-z_][A-Za-z0-9_]*)")

SKIPPED_DIRS: frozenset[str] = frozenset({
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    ".tox",
    "build",
    "dist",
    ".eggs",
})

ALIAS_RE: re.Pattern[str] = re.compile(r"\bas\s+\w+\b")

POOL_SIZE: int = 8


@dataclass
class Finding:
    path: Path
    lineno: int
    col: int
    line: str
    kind: str
    pattern: str = ""
    autofixable: bool = False


@dataclass
class FileReport:
    path: Path
    findings: list[Finding] = field(default_factory=list)
    needs_metadata: bool = False
    needs_resources: bool = False
    has_pkg_resources_import: bool = False

    @property
    def has_findings(self) -> bool:
        return bool(self.findings)


def scan_file(path: Path) -> FileReport:
    report = FileReport(path=path)
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        report.findings.append(
            Finding(
                path=path,
                lineno=0,
                col=0,
                line=f"<unreadable: {exc}>",
                kind="usage_unknown",
                pattern="",
                autofixable=False,
            )
        )
        return report

    for i, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.rstrip("\n")
        m_import = IMPORT_RE.match(stripped)
        if m_import:
            report.has_pkg_resources_import = True
            report.findings.append(
                Finding(
                    path=path,
                    lineno=i,
                    col=m_import.start("stmt") + 1,
                    line=stripped,
                    kind="import",
                    pattern=m_import.group("stmt"),
                    autofixable=True,
                )
            )
            continue

        for pat, _repl, needs_meta, needs_res in USAGE_PATTERNS:
            for m in pat.finditer(stripped):
                report.findings.append(
                    Finding(
                        path=path,
                        lineno=i,
                        col=m.start() + 1,
                        line=stripped,
                        kind="usage_known",
                        pattern=m.group(0),
                        autofixable=True,
                    )
                )
                report.needs_metadata = report.needs_metadata or needs_meta
                report.needs_resources = report.needs_resources or needs_res

        for m in GENERIC_USAGE_RE.finditer(stripped):
            span = m.span()
            already = False
            for f in report.findings:
                if f.lineno == i and f.kind == "usage_known":
                    pos = stripped.find(f.pattern)
                    if pos != -1 and pos <= span[0] and span[1] <= pos + len(f.pattern):
                        already = True
                        break
            if not already:
                report.findings.append(
                    Finding(
                        path=path,
                        lineno=i,
                        col=m.start() + 1,
                        line=stripped,
                        kind="usage_unknown",
                        pattern=m.group(0),
                        autofixable=False,
                    )
                )
    return report


def autofix_file(path: Path) -> tuple[bool, list[str]]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False, [f"cannot read {path}"]

    original = text
    notes: list[str] = []
    needs_metadata = False
    needs_resources = False

    for pat, repl, needs_meta, needs_res in USAGE_PATTERNS:
        new_text, n = pat.subn(repl, text)
        if n:
            notes.append(f"replaced {n} occurrence(s) of {pat.pattern!r}")
            needs_metadata = needs_metadata or needs_meta
            needs_resources = needs_resources or needs_res
            text = new_text

    lines = text.splitlines(keepends=True)
    new_lines: list[str] = []
    removed_import = False
    skipped_alias = False

    for line in lines:
        m = IMPORT_RE.match(line.rstrip("\n"))
        if not m:
            new_lines.append(line)
            continue
        stmt = m.group("stmt")
        names = m.group("names")
        if ALIAS_RE.search(stmt) or (stmt.startswith("from") and names and ALIAS_RE.search(names)):
            skipped_alias = True
            new_lines.append(line)
            continue
        removed_import = True
        notes.append(f"removed import: {stmt.strip()}")

    text = "".join(new_lines)

    if removed_import or needs_metadata or needs_resources:
        insertion_lines: list[str] = []
        if needs_metadata:
            insertion_lines.append("import importlib.metadata\n")
        if needs_resources:
            insertion_lines.append("import importlib.resources\n")
        if insertion_lines:
            text = "".join(insertion_lines) + text
            notes.append("added importlib.metadata / importlib.resources imports")

    if skipped_alias:
        notes.append("WARNING: aliased pkg_resources import left untouched; manual review required")

    if text == original:
        return False, notes

    path.write_text(text, encoding="utf-8")
    return True, notes


def iter_python_files(root: Path) -> Iterator[Path]:
    for p in rglob(root, "*.py"):
        if any(part in SKIPPED_DIRS for part in p.parts):
            continue
        if p.is_file():
            yield p


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Report (and optionally autofix) deprecated pkg_resources usage in .py files."
    )
    parser.add_argument("-a", "--autofix", action="store_true", help="Apply mechanical autofixes.")
    parser.add_argument("-q", "--quiet", action="store_true", help="Suppress per-file output.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    from multiprocessing import Pool
    from loguru import logger

    parser = _build_parser()
    args = parser.parse_args(argv)

    root = Path.cwd()
    files: list[Path] = list(iter_python_files(root))
    if not files:
        print("no .py files found")
        return 0

    total_findings = 0
    files_with_findings = 0
    autofixed_files = 0
    reports: list[FileReport] = []

    with Pool(processes=POOL_SIZE) as pool:
        async_results = [pool.apply_async(scan_file, (p,)) for p in files]
        for p, ar in zip(files, async_results):
            try:
                rep: FileReport = ar.get()
            except Exception as exc:  # pragma: no cover - defensive
                logger.error(f"error scanning {p}: {exc}")
                continue
            reports.append(rep)

    reports.sort(key=lambda r: r.path)

    for rep in reports:
        if not rep.has_findings:
            continue
        files_with_findings += 1
        if not args.quiet:
            print(f"== {rep.path} ==")
        for f in rep.findings:
            total_findings += 1
            tag = "AUTOFIX" if f.autofixable else "MANUAL"
            if not args.quiet:
                print(f"  {f.lineno}:{f.col}  [{tag}] ({f.kind})  {f.pattern!r}")
                print(f"      | {f.line.strip()}")

    print(f"scanned files      : {len(files)}")
    print(f"files with findings: {files_with_findings}")
    print(f"total findings     : {total_findings}")

    if args.autofix:
        print("--autofix enabled--")
        with Pool(processes=POOL_SIZE) as pool:
            targets: list[Path] = [r.path for r in reports if r.has_findings]
            async_results = [pool.apply_async(autofix_file, (p,)) for p in targets]
            for p, ar in zip(targets, async_results):
                try:
                    changed, notes = ar.get()
                except Exception as exc:  # pragma: no cover - defensive
                    logger.error(f"  error autofixing {p}: {exc}")
                    continue
                if changed:
                    autofixed_files += 1
                    print(f"  fixed: {p}")
                    for n in notes:
                        print(f"      - {n}")
                else:
                    if notes:
                        print(f"  no-op: {p}")
                        for n in notes:
                            print(f"      - {n}")
        print(f"files autofixed    : {autofixed_files}")

    return 0 if total_findings == 0 or not args.autofix else 1


if __name__ == "__main__":
    raise SystemExit(main())
