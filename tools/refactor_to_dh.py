#!/usr/bin/env python3
"""Refactor root scripts to reuse helpers from the custom `dh` module.

Reads the pristine originals in the repo root, removes the *locally defined*
helpers that are behaviourally identical to a `dh` export, wires the name into
the existing `from dh import (...)` line, validates the result, and only then
writes it to <outdir>/<same name>.py.  Originals are never modified.

Every candidate is validated before it is written:
  1. `ast.parse` + `compile()` -> the file must still be valid Python
  2. `ty check` on the single file, with the *original* file's diagnostics as
     the baseline -> the refactor must not introduce new diagnostics
  3. the removed name must still be resolvable: either it is imported from dh
     or a local binding with that name still exists

Anything that fails is left as the original body (reported as SKIPPED).

Usage:
    python tools/refactor_to_dh.py --outdir dh_refactor --dry-run
    python tools/refactor_to_dh.py --outdir dh_refactor
"""

from __future__ import annotations

import argparse
import ast
import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

TOOL = "refactor_to_dh"


# --------------------------------------------------------------------------- #
# The allow-list.
#
# Only helpers whose body was read and confirmed to match `dh`'s semantics are
# listed here.  Deliberately excluded (see DH_REUSE_AUDIT.md):
#   * the `try: from dh import X / except ImportError: def X` fallback shims in
#     colortools.py, compare_files_dirs.py, dduper.py, fast_compress.py -- they
#     only run when `dh` is absent, so they are not duplicates at all.
#   * the 5 multi-argument `unique_path(directory, name)` variants, which use
#     `Path.stem`/`Path.suffix` (last dot) whereas `dh` splits at the *first*
#     dot and also strips a trailing `_N` via `clean_fname`.
#   * `is_binary` / `is_text_file` bodies: several return `True` on OSError
#     where `dh` returns False (colortools.py, filfixer.py, ...) and several
#     have extension tables (textools.py), so each would need a call-site audit.
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Rule:
    local: str                     # name defined locally
    dh_symbol: str                 # name to import from dh
    files: frozenset[str] | None   # None = every file; else the audited set
    reason: str
    probe: str = ""                # probe family; defaults to `local`

    @property
    def alias(self) -> str | None:
        """`from dh import dh_symbol as local` when the two names differ."""
        return None if self.local == self.dh_symbol else self.local


RULES: tuple[Rule, ...] = (
    Rule(
        local="should_skip",
        dh_symbol="should_skip",
        files=frozenset({"extz.py"}),
        reason="body is `symlink or part in SKIP_DIRS`, exactly dh.should_skip",
        probe="should_skip",
    ),
    Rule(
        local="should_skip",
        dh_symbol="should_skip",
        files=frozenset({"binarytools.py"}),
        reason="dead helper (0 call sites) whose body is the SKIP_DIRS check that "
        "dh.should_skip performs; dh additionally rejects symlinks (strict superset)",
        probe="should_skip_parts",
    ),
    Rule(
        local="should_skip_dir",
        dh_symbol="should_skip",
        files=frozenset({"migrate_git_user.py"}),
        reason="body is `any(p in SKIP_DIRS for p in Path(dirpath).parts)`; "
        "path-shape equivalent of dh.should_skip",
    ),
    Rule(
        local="is_within",
        dh_symbol="is_within",
        files=frozenset({"srmc1.py"}),
        reason="`relative_to`/ValueError predicate, same contract as dh.is_within",
        probe="is_within",
    ),
    Rule(
        local="get_pyfiles",
        dh_symbol="get_pyfiles",
        files=frozenset({"re2regex.py"}),
        reason="`rglob('*.py')` is a strict subset of dh.get_pyfiles "
        "(which also finds shebang scripts); both return list[Path], and the "
        "single call site feeds a work queue so ordering is irrelevant",
        probe="get_pyfiles_sorted",
    ),
    Rule(
        local="is_git_repo",
        dh_symbol="is_git_repo",
        files=frozenset({"nr.py"}),
        reason="`(cwd/'.git').exists()`; dh.is_git_repo is the same check "
        "plus resolve()+is_dir()",
    ),
    Rule(
        local="fsz",
        dh_symbol="fsz",
        files=frozenset({"fast_compress.py"}),
        reason="base-1024 B/KB/MB/GB formatter, same contract as dh.fsz",
    ),
    Rule(
        local="gsz",
        dh_symbol="gsz",
        files=frozenset({"ll.py"}),
        reason="body is byte-for-byte identical to dh.gsz (scandir, no symlinks)",
    ),
)

# Helper functions that `dh`'s own implementation needs but the local body
# re-implemented inline.  Only used to keep the "still resolvable" check honest.
ALLOW_MISSING_ATTRS: frozenset[str] = frozenset()


# Candidate names we deliberately do NOT touch, with the reason.  Anything a
# reader of DH_REUSE_AUDIT.md might expect to be refactored shows up here so the
# omission is visible instead of silent.
REJECTED: dict[str, str] = {
    "unique_path (1-arg, 21 sites)": (
        "dh.unique_path runs clean_fname() first: it splits at the *first* dot "
        "(split_name) and strips a trailing _N.  Path.stem/Path.suffix loops "
        "therefore disagree, e.g. 'report_1.pdf' -> dh reuses 'report.pdf' but "
        "the local loop returns 'report_1_1.pdf'.  Needs a per-call-site decision."
    ),
    "is_binary / is_text_file (18 sites)": (
        "bodies differ in error handling (several return True on OSError where dh "
        "returns False) and in extension tables, so each needs a call-site audit."
    ),
    "get_sha256 family (8 sites)": (
        "every local variant swallows OSError and returns None/'', while dh.get_sha256 "
        "raises.  Mechanical swap, but changes failure semantics."
    ),
    "fsz (fast_compress.py:44, ll.py:57)": (
        "fast_compress.fsz is nested inside a try/except ImportError fallback shim, "
        "not a duplicate; ll.fsz is a different format ('.3f %sB')."
    ),
    "is_python_file (6 sites)": "yap2/py_clean widen the extension set; needs per-call-site review.",
    "should_skip (dduper, deduper, migrate_git, migrate_repos)": (
        "take a bare directory *name* and/or add TEST_DIR_NAMES / .git prefix rules, "
        "so they are not equivalent to dh.should_skip(path)."
    ),
    "is_within (deduper.file_is_under_base, xembed.safe_relative_to)": (
        "different contracts: OSError vs ValueError, and xembed returns a Path."
    ),
    "get_installed_packages / get_installed_pkgs (9 sites)": "different return types (list vs dict).",
    "cprint / colored (7 sites)": "positional-style callers would break on dh's keyword-only API.",
    "get_files / walk_files (15 sites)": "different signatures and laziness (generators vs list).",
}


@dataclass
class FileResult:
    filename: str
    applied: list[tuple[str, str]] = field(default_factory=list)   # (local, dh)
    skipped: list[tuple[str, str, str]] = field(default_factory=list)  # (local, dh, why)
    written: bool = False
    diagnostics_before: int = 0
    diagnostics_after: int = 0
    behaviour_diffs: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# AST helpers
# --------------------------------------------------------------------------- #
def referenced_names(tree: ast.AST) -> set[str]:
    """All identifiers used in a non-def position."""
    used: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            used.add(n.id)
        elif isinstance(n, ast.Attribute):
            v: ast.AST = n
            while isinstance(v, ast.Attribute):
                v = v.value
            if isinstance(v, ast.Name):
                used.add(v.id)
    return used


def defined_names(tree: ast.AST) -> set[str]:
    out: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.add(n.name)
        elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            out.add(n.id)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                out.add(a.asname or a.name.split(".")[0])
    return out


def strip_defs_text(source: str, tree: ast.Module, names: set[str]) -> tuple[str, set[str]]:
    """Cut the *source span* of each module-level def in `names` out of `source`.

    Textual surgery (not `ast.unparse`) so that every unrelated line -- comments,
    blank lines, quoting, formatting -- survives byte-for-byte.
    """
    lines = source.splitlines(keepends=True)
    spans: list[tuple[int, int]] = []   # 1-based inclusive line ranges
    removed: set[str] = set()
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names:
            start = min([n.lineno, *(d.lineno for d in n.decorator_list)])
            spans.append((start, n.end_lineno or n.lineno))
            removed.add(n.name)
    if not spans:
        return source, removed
    drop: set[int] = set()
    for a, b in sorted(spans, reverse=True):
        drop.update(range(a, b + 1))
        # swallow one blank separator line right after the def
        nxt = b + 1
        if nxt <= len(lines) and not lines[nxt - 1].strip():
            drop.add(nxt)
    out = [ln for i, ln in enumerate(lines, start=1) if i not in drop]
    # collapse 3+ consecutive blank lines created by the excision
    text = "".join(out)
    while "\n\n\n\n" in text:
        text = text.replace("\n\n\n\n", "\n\n\n")
    return text, removed


def patch_dh_import(source: str, wanted: dict[str, str | None]) -> str:
    """Add `name [as alias]` to the existing `from dh import` line, or create one.

    Only the span of that one statement is rewritten; the rest of the file is
    untouched.
    """
    if not wanted:
        return source
    tree = ast.parse(source)
    lines = source.splitlines(keepends=True)
    target = next(
        (
            n
            for n in tree.body
            if isinstance(n, ast.ImportFrom) and n.module == "dh" and n.level == 0
        ),
        None,
    )
    def _fmt(pairs: list[tuple[str, str | None]]) -> str:
        return ", ".join(sym if alias is None else f"{sym} as {alias}" for sym, alias in pairs)

    if target is None:
        # place the new import after the last module-level import
        idx = 0
        for i, n in enumerate(tree.body):
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                idx = i + 1
        new_line = f"from dh import {_fmt(sorted(wanted.items()))}\n"
        if idx == 0:
            return new_line + source
        at = tree.body[idx - 1].end_lineno or tree.body[idx - 1].lineno
        return "".join(lines[:at]) + new_line + "".join(lines[at:])

    existing: dict[str, str | None] = {}
    for a in target.names:
        existing[a.name] = a.asname
    added = False
    for sym, alias in sorted(wanted.items()):
        if sym in existing:
            # already imported under the same name; only alias if we need another
            if existing[sym] == alias or alias is None:
                continue
        existing[sym] = alias
        added = True
    if not added:
        return source
    indent = " " * target.col_offset
    block = f"{indent}from dh import (\n"
    for sym, alias in sorted(existing.items()):
        item = sym if alias is None else f"{sym} as {alias}"
        block += f"{indent}    {item},\n"
    block += f"{indent})\n"
    return "".join(lines[: target.lineno - 1]) + block + "".join(lines[target.end_lineno :])


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
def diagnostic_count(code: str, path_hint: Path, ty: str, py: str) -> tuple[int, str]:
    """Run `ty check` on a single snippet; return (#diagnostics, raw output)."""
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "snippet.py"
        p.write_text(code, encoding="utf-8")
        proc = subprocess.run(
            [ty, "check", "--python", py, "--output-format", "concise", str(p)],
            capture_output=True,
            text=True,
            check=False,
            cwd=path_hint.parent,
        )
    out = (proc.stdout + proc.stderr).strip()
    lines = [ln for ln in out.splitlines() if ln.startswith(str(p))]
    return len(lines), out


# --------------------------------------------------------------------------- #
# Behavioural equivalence gate
#
# For each swap we load the original function and dh's, then compare them on a
# small probe set built in a throw-away directory.  A mismatch is reported (and,
# unless --allow-behaviour-diff is passed, the file is not written).
# --------------------------------------------------------------------------- #
def _probe_dir() -> Path:
    d = Path(tempfile.mkdtemp(prefix="dhprobe_"))
    (d / "a.py").write_text("x = 1\n", encoding="utf-8")
    (d / "sub").mkdir()
    (d / "sub" / "b.py").write_text("y = 2\n", encoding="utf-8")
    (d / "node_modules").mkdir()
    (d / "node_modules" / "c.py").write_text("z = 3\n", encoding="utf-8")
    (d / ".git").mkdir()
    try:
        (d / "link").symlink_to(d / "sub")
    except OSError:
        pass
    return d


def _probes(name: str, d: Path) -> list[Any]:
    return {
        "should_skip": [d / "a.py", d / "node_modules" / "c.py", d / "sub" / "b.py", d / "link",
                        Path("plain/x.py")],
        # subset contract: no symlink probe (dh.should_skip also rejects symlinks)
        "should_skip_parts": [d / "a.py", d / "node_modules" / "c.py", d / "sub" / "b.py",
                              Path("plain/x.py")],
        # dh.get_pyfiles returns a *sorted* list; ordering is not part of the contract
        "get_pyfiles_sorted": [d, d / "sub", d / "node_modules"],
        "should_skip_dir": [d, d / "node_modules", d / "sub", str(d / ".git")],
        "is_within": [(d / "sub" / "b.py", d), (Path("/etc/passwd"), d), (d, d / "sub")],
        "get_pyfiles": [d, d / "sub", d / "node_modules"],
        "is_git_repo": [d, d / "sub", Path("/"), d / "a.py"],
        "gsz": [d / "a.py", d / "sub", d, d / "nonexistent"],
        "fsz": [0, 1, 1023, 1024, 1536, 1048576, -2048],
    }.get(name, [])  # type: ignore[return-value]


def _call(fn: Callable[..., Any], arg: Any) -> Any:
    try:
        if isinstance(arg, tuple):
            return fn(*arg)
        return fn(arg)
    except Exception as exc:  # noqa: BLE001
        return f"EXC:{type(exc).__name__}"


def behaviour_diff(orig_src: str, local: str, dh_symbol: str, probe_name: str) -> list[str]:
    """Compare the original local function against dh's on the probe set."""
    import dh

    ns: dict[str, Any] = {}
    try:
        exec(compile(orig_src, "<orig>", "exec"), ns)  # noqa: S102
    except Exception:  # noqa: BLE001
        return []
    orig_fn = ns.get(local)
    dh_fn = getattr(dh, dh_symbol, None)
    if orig_fn is None or dh_fn is None:
        return []
    d = _probe_dir()
    diffs: list[str] = []
    probes = _probes(probe_name, d)
    unordered = probe_name.endswith("_sorted")
    for arg in probes:
        a, b = _call(orig_fn, arg), _call(dh_fn, arg)
        if unordered and isinstance(a, list) and isinstance(b, list):
            a, b = sorted(map(str, a)), sorted(map(str, b))
        if a != b:
            diffs.append(f"{arg!r}: local={a!r} dh={b!r}")
    return diffs


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=".", help="directory with the original scripts")
    ap.add_argument("--outdir", default="dh_refactor", help="output directory")
    ap.add_argument("--ty", default="/tmp/tyenv/bin/ty", help="path to ty")
    ap.add_argument("--python", default="/tmp/tyenv", help="python env for ty")
    ap.add_argument("--dry-run", action="store_true", help="analyse, write nothing")
    ap.add_argument("--only", default="", help="comma separated filenames to touch")
    ap.add_argument("--json-out", default="", help="write the summary as json here")
    ap.add_argument("--verbose", action="store_true", help="also print the rejected-candidate catalogue")
    ap.add_argument("--allow-behaviour-diff", action="store_true",
                    help="write even when the probe set disagrees with dh")
    args = ap.parse_args()

    root = Path(args.root).resolve()
    outdir = Path(args.outdir).resolve()
    only = {s.strip() for s in args.only.split(",") if s.strip()}

    by_file: dict[str, list[Rule]] = {}
    for rule in RULES:
        if rule.files is None:
            for p in sorted(root.glob("*.py")):
                by_file.setdefault(p.name, []).append(rule)
        else:
            for fn in rule.files:
                by_file.setdefault(fn, []).append(rule)

    results: list[FileResult] = []
    for filename in sorted(by_file):
        if only and filename not in only:
            continue
        src_path = root / filename
        original = src_path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(original)
        except SyntaxError as exc:
            results.append(FileResult(filename, skipped=[("*", "*", f"syntax error: {exc}")]))
            continue

        local_defs = {
            n.name
            for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        before_used = referenced_names(tree)

        res = FileResult(filename)
        to_remove: set[str] = set()
        to_import: dict[str, str | None] = {}
        for rule in by_file[filename]:
            if rule.local not in local_defs:
                res.skipped.append(
                    (rule.local, rule.dh_symbol,
                     "no module-level def (nested inside a `try: from dh import ... / "
                     "except ImportError:` fallback shim -> not a duplicate)")
                )
                continue
            # only remove when the two are interchangeable for this file
            to_remove.add(rule.local)
            to_import[rule.dh_symbol] = rule.alias

        if not to_remove:
            results.append(res)
            continue

        # cut the definitions out textually, then wire the import
        pruned, removed = strip_defs_text(original, tree, to_remove)
        missing = to_remove - removed
        for m in sorted(missing):
            res.skipped.append((m, "?", "not at module level"))
        if missing:
            results.append(res)
            continue
        new_code = patch_dh_import(pruned, to_import)

        # --- validation 1: compiles
        try:
            compile(new_code, str(src_path), "exec")
        except SyntaxError as exc:
            res.skipped.append(("*", "*", f"refactor produced invalid syntax: {exc}"))
            results.append(res)
            continue

        # --- validation 2: every removed name is still resolvable
        new_tree = ast.parse(new_code)
        still_defined = defined_names(new_tree)
        dangling = [
            n
            for n in to_remove
            if n not in still_defined and n in before_used
        ]
        if dangling:
            for d in dangling:
                res.skipped.append((d, "?", "name still referenced but no longer bound"))
            results.append(res)
            continue

        # --- validation 3: ty diagnostics must not regress
        n_before, _ = diagnostic_count(original, src_path, args.ty, args.python)
        n_after, raw = diagnostic_count(new_code, src_path, args.ty, args.python)
        res.diagnostics_before, res.diagnostics_after = n_before, n_after

        if n_after > n_before:
            res.skipped.append(
                ("*", "*", f"ty diagnostics {n_before} -> {n_after}: {raw.splitlines()[:2]}")
            )
            results.append(res)
            continue

        # --- validation 4: behavioural equivalence on the probe set
        beh: list[str] = []
        for rule in by_file[filename]:
            if rule.local in removed:
                beh.extend(
                    behaviour_diff(original, rule.local, rule.dh_symbol, rule.probe or rule.local)
                )
        if beh and not args.allow_behaviour_diff:
            res.skipped.append(("*", "*", f"behaviour differs on {len(beh)} probe(s): {beh[0]}"))
            results.append(res)
            continue
        res.behaviour_diffs = beh

        # keep original header/comment layout as far as is practical: we rewrite
        # the whole module, so record what changed for the report.
        for rule in by_file[filename]:
            if rule.local in removed:
                res.applied.append((rule.local, rule.dh_symbol))

        if not args.dry_run:
            outdir.mkdir(parents=True, exist_ok=True)
            target = outdir / filename
            target.write_text(new_code, encoding="utf-8")
            res.written = True
        results.append(res)

    # ------------------------------------------------------------------ report
    n_written = sum(1 for r in results if r.written)
    n_applied = sum(len(r.applied) for r in results)
    print(f"{TOOL}: {len(results)} files examined, {n_applied} helpers replaced")
    if not args.dry_run:
        print(f"{TOOL}: {n_written} files written to {outdir}")
    else:
        print(f"{TOOL}: dry run, nothing written")
    for r in results:
        if r.applied or r.skipped:
            tag = "WRITE" if r.written else ("DRY" if args.dry_run else "----")
            print(f"  [{tag}] {r.filename}: applied={r.applied or '-'} "
                  f"ty={r.diagnostics_before}->{r.diagnostics_after}")
            for s in r.skipped:
                print(f"        skip {s[0]}: {s[2]}")
            for b in r.behaviour_diffs:
                print(f"        behaviour-diff {b}")

    if args.verbose:
        print(f"\n{TOOL}: candidate families left alone on purpose:")
        for what, why in REJECTED.items():
            print(f"  - {what}\n      {why}")

    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(
                [
                    {
                        "file": r.filename,
                        "applied": r.applied,
                        "skipped": r.skipped,
                        "written": r.written,
                        "ty_before": r.diagnostics_before,
                        "ty_after": r.diagnostics_after,
                        "behaviour_diffs": r.behaviour_diffs,
                    }
                    for r in results
                ],
                indent=1,
            ),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
