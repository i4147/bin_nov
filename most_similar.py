#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI tool that finds the Python scripts in a directory (default ~/bin) most similar to a given file, comparing every candidate with a normalized-AST SHA-256 hash, a line-overlap score, and an ssdeep fuzzy hash, and printing the top matches per method.

## Goal
Given a target .py file, compare it against every .py file under a search directory using three independent methods and report, per method, the best matches with scores. Useful for spotting near-duplicate scripts and dead code in a personal bin folder. Exit 0 on success, 1 on bad input paths.

## Interface
Module constants: BOLD_BLUE = the ANSI escape sequence for bold blue text; RESET = the ANSI reset escape sequence (both plain str, used by fmt_score).

- class _Normalizer(ast.NodeTransformer): internal normalizer used by normalize_python; must strip module, class, function, and async-function docstrings (a body left empty becomes a Pass), clear all parameter annotations (positional-only, positional, keyword-only, vararg, kwarg) and return annotations, and convert annotated assignments to plain assignments (with value) or Pass (without).
- normalize_python(source: str) -> str: drop a leading shebang line, ast.parse the rest; on SyntaxError return the source unchanged; otherwise normalize with _Normalizer, fix_missing_locations, and return ast.unparse of the tree; if unparse fails return the original source.
- iter_py_files(root: Path) -> Iterator[Path]: recursive walk of root (Path.walk), pruning directory names listed in dh.SKIP_DIRS, yielding only *.py paths.
- sha256_hash(content: str) -> str: hex digest of the UTF-8 encoding.
- line_similarity(target_lines: set[str], candidate_lines: set[str]) -> float: Jaccard overlap of the two line sets times 100; 0.0 when either set is empty.
- fmt_score(score: float) -> str: the score formatted with one decimal, wrapped in the bold blue ANSI color and reset.
- @dataclass(slots=True) MatchResult: fields path (Path), method (str), score (float), detail (str, default "").
- @dataclass(slots=True) AnalysisResult: fields target_path (Path), sha256_matches, line_matches, ssdeep_matches (lists of MatchResult, default empty); method all_results() -> list[MatchResult] concatenating the three lists in that order.
- analyze_similarity(target: Path, bin_dir: Path, top_n: int = 3, verbose: bool = False) -> AnalysisResult: ssdeep is imported lazily here; contract: ssdeep.hash(text) returns a fuzzy hash string, ssdeep.compare(h1, h2) returns an int 0 to 100.
- print_results(result: AnalysisResult) -> None; parse_args(argv: list[str]) -> argparse.Namespace; main(argv: list[str] | None = None) -> int.

CLI: prog is the invoked script name (Path(argv[0]).name); positional file (type Path) target Python file; -b/--bin-dir (Path, default Path.home() / "bin") directory to search; -t/--top (int, default 3) number of results per method; -v/--verbose store_true, show each comparison live. parse_args parses argv[1:].

## Behavior and Invariants
- main: argv defaults to sys.argv. Expand user and resolve target and bin_dir. Target not a file: print "error: not a file: <path>" to stderr, return 1. Bin dir not a directory: print "error: no such directory: <path>" to stderr, return 1. Otherwise run the analysis and print results, return 0.
- analyze_similarity: read target text UTF-8 with errors replaced; compute its normalized source, SHA-256, line set, and ssdeep hash once. For each candidate .py file: skip when its resolved path equals the target's resolved path; unreadable (OSError) candidates are skipped, with a stderr note in verbose mode.
- Comparison order per candidate: SHA-256 on normalized sources; an exact hash match yields a MatchResult (method "sha256", score 100.0, detail "exact match after normalization") and skips the remaining methods for that candidate. Otherwise compute line similarity; a positive score is recorded (method "line", detail "N common lines"). Then ssdeep compare; a positive score is recorded (method "ssdeep", detail "fuzzy score N/100"); ssdeep errors are caught, reported to stderr only in verbose mode, and never abort the scan.
- Verbose mode prints one live line per method per candidate (sha256 MATCH or no match; line percentage with common-line count; ssdeep score out of 100).
- Each method list is sorted by descending score and truncated to top_n.
- print_results: blank line, "Target: <name>", a 60-character equals rule; sections printed only when non-empty, in order: "[1] SHA-256 Exact Matches:", "[2] Line Similarity:", "[3] ssdeep Fuzzy Hash Similarity:", each entry "  <colored score>%  <filename>"; when nothing matched print "No similar files found.".
- Normalization guarantees: two scripts identical except for docstrings, comments-free formatting differences produced by unparse, or type annotations hash equal; comments other than docstrings are removed by the unparse round-trip itself.

## Constraints
- ; from __future__ import annotations; complete type annotations.
- Stdlib: argparse, ast, dataclasses, hashlib, pathlib, sys, typing (TYPE_CHECKING, Iterator). Third-party: dh (only SKIP_DIRS, the standard heavy-directory skip-name set) and ssdeep (lazy import; pinned dependency).
- Keep the design: three independent similarity methods, normalization before hashing, sequential scan with per-candidate short-circuit after an exact match, top-N truncation per method.
- Entrypoint: under if __name__ == "__main__", raise SystemExit(main()).
"""

from __future__ import annotations
import argparse
import ast
from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Iterator

from dh import SKIP_DIRS


BOLD_BLUE: str = "\033[1;34m"
RESET: str = "\033[0m"


class _Normalizer(ast.NodeTransformer):
    @staticmethod
    def _strip_docstring(node: ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) -> ast.AST:
        body = node.body
        if (
            body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            node.body = body[1:] or [ast.Pass()]
        return node

    @staticmethod
    def _clear_arg_annotations(args: ast.arguments) -> None:
        for a in (*args.posonlyargs, *args.args, *args.kwonlyargs):
            a.annotation = None
        if args.vararg:
            args.vararg.annotation = None
        if args.kwarg:
            args.kwarg.annotation = None

    def visit_Module(self, node: ast.Module) -> ast.AST:
        self.generic_visit(node)
        return self._strip_docstring(node)

    def _visit_func(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> ast.AST:
        self.generic_visit(node)
        node.returns = None
        self._clear_arg_annotations(node.args)
        return self._strip_docstring(node)

    visit_FunctionDef = _visit_func
    visit_AsyncFunctionDef = _visit_func

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.AST:
        self.generic_visit(node)
        return self._strip_docstring(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> ast.AST:
        self.generic_visit(node)
        if node.value is not None:
            return ast.copy_location(ast.Assign(targets=[node.target], value=node.value), node)
        return ast.copy_location(ast.Pass(), node)


def normalize_python(source: str) -> str:
    lines: list[str] = source.splitlines()
    if lines and lines[0].startswith("#!"):
        lines = lines[1:]
    src: str = "\n".join(lines)
    try:
        tree: ast.Module = ast.parse(src)
    except SyntaxError:
        return src
    tree = _Normalizer().visit(tree)
    ast.fix_missing_locations(tree)
    try:
        return ast.unparse(tree)
    except Exception:
        return src


def iter_py_files(root: Path) -> Iterator[Path]:

    for dirpath, dirnames, filenames in root.walk():
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if name.endswith(".py"):
                yield dirpath / name


def sha256_hash(content: str) -> str:

    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def line_similarity(target_lines: set[str], candidate_lines: set[str]) -> float:
    if not target_lines or not candidate_lines:
        return 0.0
    intersection: set[str] = target_lines & candidate_lines
    union: set[str] = target_lines | candidate_lines
    return len(intersection) / len(union) * 100


def fmt_score(score: float) -> str:
    return f"{BOLD_BLUE}{score:.1f}{RESET}"


@dataclass(slots=True)
class MatchResult:
    path: Path
    method: str
    score: float
    detail: str = ""


@dataclass(slots=True)
class AnalysisResult:
    target_path: Path
    sha256_matches: list[MatchResult] = field(default_factory=list)
    line_matches: list[MatchResult] = field(default_factory=list)
    ssdeep_matches: list[MatchResult] = field(default_factory=list)

    def all_results(self) -> list[MatchResult]:
        return self.sha256_matches + self.line_matches + self.ssdeep_matches


def analyze_similarity(target: Path, bin_dir: Path, top_n: int = 3, verbose: bool = False) -> AnalysisResult:

    import ssdeep

    target_src: str = target.read_text(encoding="utf-8", errors="replace")
    target_normalized: str = normalize_python(target_src)
    target_sha: str = sha256_hash(target_normalized)
    target_lines: set[str] = set(target_normalized.splitlines())
    target_ssdeep: str = ssdeep.hash(target_normalized)
    result: AnalysisResult = AnalysisResult(target_path=target)
    sha_matches: list[MatchResult] = []
    line_matches: list[MatchResult] = []
    ssdeep_matches: list[MatchResult] = []
    for candidate in iter_py_files(bin_dir):
        if candidate.resolve() == target.resolve():
            continue
        try:
            candidate_src: str = candidate.read_text(encoding="utf-8", errors="replace")
        except OSError:
            if verbose:
                print(f"  [skip] {candidate.name}: unreadable", file=sys.stderr)
            continue
        candidate_normalized: str = normalize_python(candidate_src)
        candidate_sha: str = sha256_hash(candidate_normalized)
        sha_match: bool = candidate_sha == target_sha
        if verbose:
            print(f"  [sha256] {candidate.name}: {'MATCH' if sha_match else 'no match'}")
        if sha_match:
            sha_matches.append(
                MatchResult(path=candidate, method="sha256", score=100.0, detail="exact match after normalization")
            )
            continue
        candidate_lines: set[str] = set(candidate_normalized.splitlines())
        line_score: float = line_similarity(target_lines, candidate_lines)
        if verbose:
            print(
                f"  [line]   {candidate.name}: {line_score:.1f}% ({len(target_lines & candidate_lines)} common lines)"
            )
        if line_score > 0:
            line_matches.append(
                MatchResult(
                    path=candidate,
                    method="line",
                    score=line_score,
                    detail=f"{len(target_lines & candidate_lines)} common lines",
                )
            )
        try:
            candidate_ssdeep: str = ssdeep.hash(candidate_normalized)
            fuzzy_score: int = ssdeep.compare(target_ssdeep, candidate_ssdeep)
            if verbose:
                print(f"  [ssdeep] {candidate.name}: {fuzzy_score}/100")
            if fuzzy_score > 0:
                ssdeep_matches.append(
                    MatchResult(
                        path=candidate,
                        method="ssdeep",
                        score=float(fuzzy_score),
                        detail=f"fuzzy score {fuzzy_score}/100",
                    )
                )
        except Exception as e:
            if verbose:
                print(f"  [ssdeep] {candidate.name}: error ({e})", file=sys.stderr)
            continue
    result.sha256_matches = sorted(sha_matches, key=lambda m: -m.score)[:top_n]
    result.line_matches = sorted(line_matches, key=lambda m: -m.score)[:top_n]
    result.ssdeep_matches = sorted(ssdeep_matches, key=lambda m: -m.score)[:top_n]
    return result


def print_results(result: AnalysisResult) -> None:
    print(f"\nTarget: {result.target_path.name}")
    print("=" * 60)
    if result.sha256_matches:
        print("\n[1] SHA-256 Exact Matches:")
        for m in result.sha256_matches:
            print(f"  {fmt_score(m.score)}%  {m.path.name}")
    if result.line_matches:
        print("\n[2] Line Similarity:")
        for m in result.line_matches:
            print(f"  {fmt_score(m.score)}%  {m.path.name}")
    if result.ssdeep_matches:
        print("\n[3] ssdeep Fuzzy Hash Similarity:")
        for m in result.ssdeep_matches:
            print(f"  {fmt_score(m.score)}%  {m.path.name}")
    if not result.all_results():
        print("\nNo similar files found.")


def parse_args(argv: list[str]) -> argparse.Namespace:

    ap = argparse.ArgumentParser(
        prog=Path(argv[0]).name, description="Find similar .py files in ~/bin using multiple methods."
    )
    ap.add_argument("file", type=Path, help="target Python file to compare")
    ap.add_argument(
        "-b", "--bin-dir", type=Path, default=Path.home() / "bin", help="directory to search (default: ~/bin)"
    )
    ap.add_argument("-t", "--top", type=int, default=3, help="number of results per method (default: 3)")
    ap.add_argument("-v", "--verbose", action="store_true", help="show each comparison result live as it's computed")
    return ap.parse_args(argv[1:])


def main(argv: list[str] | None = None) -> int:

    if argv is None:
        argv = sys.argv
    args = parse_args(argv)
    target: Path = args.file.expanduser().resolve()
    if not target.is_file():
        print(f"error: not a file: {target}", file=sys.stderr)
        return 1
    bin_dir: Path = args.bin_dir.expanduser().resolve()
    if not bin_dir.is_dir():
        print(f"error: no such directory: {bin_dir}", file=sys.stderr)
        return 1
    if args.verbose:
        print(f"Comparing {target.name} against files in {bin_dir}...")
    result: AnalysisResult = analyze_similarity(target, bin_dir, args.top, verbose=args.verbose)
    print_results(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
