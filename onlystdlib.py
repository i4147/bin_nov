#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import sys
from dataclasses import dataclass, field
from functools import partial
from importlib import metadata
from multiprocessing import Pool
from pathlib import Path
from typing import Callable, TypeVar

try:
    import tree_sitter_python as tspython
    from tree_sitter import Language, Parser
except ImportError:
    sys.exit("error: install dependencies first: pip install tree-sitter tree-sitter-python")

DEFAULT_ALLOWED = frozenset({"dh", "codeutils", "walkfs"})
STDLIB = frozenset(sys.stdlib_module_names)
SKIP_DIRS = frozenset({
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "__pycache__",
    "build",
    "dist",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
})
MP_THRESHOLD = 32
MAX_AUTO_JOBS = 8

PY_LANGUAGE = Language(tspython.language())
_PARSER: Parser | None = None

T = TypeVar("T")
R = TypeVar("R")


# --------------------------------------------------------------------------- #
# Import detection (tree-sitter)
# --------------------------------------------------------------------------- #
def get_parser() -> Parser:
    """Create the parser once per process. Parsers cannot be pickled, so workers build their own."""
    global _PARSER
    if _PARSER is None:
        _PARSER = Parser(PY_LANGUAGE)
    return _PARSER


def _top(node) -> str:
    return node.text.decode("utf-8", "replace").partition(".")[0]


def _iter_nodes(root):
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(node.children)


def parse_imports(source: bytes) -> tuple[set[str], int | None]:
    """Return (top-level absolute imports, line of first parse error or None)."""
    tree = get_parser().parse(source)
    mods: set[str] = set()
    error_line: int | None = None

    for node in _iter_nodes(tree.root_node):
        kind = node.type
        if kind == "ERROR" or node.is_missing:
            if error_line is None:
                error_line = node.start_point[0] + 1
        elif kind == "import_statement":
            # `import a.b`, `import a.b as c`, `import a, b`
            for child in node.named_children:
                target = child.child_by_field_name("name") if child.type == "aliased_import" else child
                if target is not None and target.type == "dotted_name":
                    mods.add(_top(target))
        elif kind == "import_from_statement":
            # `from a.b import c`; relative imports have type "relative_import" and are skipped
            module = node.child_by_field_name("module_name")
            if module is not None and module.type == "dotted_name":
                mods.add(_top(module))

    return mods, error_line


# --------------------------------------------------------------------------- #
# Editable installs
# --------------------------------------------------------------------------- #
def editable_top_level_modules() -> set[str]:
    """Return top-level module names of all distributions installed in editable mode."""
    names: set[str] = set()
    for dist in metadata.distributions():
        try:
            raw = dist.read_text("direct_url.json")
        except Exception:
            continue
        if not raw:
            continue
        try:
            editable = json.loads(raw).get("dir_info", {}).get("editable")
        except (json.JSONDecodeError, AttributeError):
            continue
        if not editable:
            continue

        top = dist.read_text("top_level.txt")
        if top:
            names.update(line.strip() for line in top.splitlines() if line.strip())
            continue

        for f in dist.files or []:
            parts = f.parts
            if len(parts) == 1 and f.suffix == ".py":
                names.add(f.stem)
            elif len(parts) > 1 and not parts[0].endswith((".dist-info", ".egg-info", ".data")):
                names.add(parts[0])
    return names


# --------------------------------------------------------------------------- #
# File discovery
# --------------------------------------------------------------------------- #
@dataclass
class Entry:
    file: str
    deps: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass
class Report:
    stdlib_only: list[str] = field(default_factory=list)
    with_deps: list[Entry] = field(default_factory=list)


def iter_py_files(root: Path, recursive: bool, excludes: list[str], output: Path) -> list[Path]:
    output_resolved = output.resolve()

    if recursive:
        candidates: list[Path] = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            base = Path(dirpath)
            candidates.extend(base / fn for fn in filenames if fn.endswith(".py"))
    else:
        candidates = list(root.glob("*.py"))

    files: list[Path] = []
    for path in sorted(candidates):
        if path.name == output.name and path.resolve() == output_resolved:
            continue
        rel = path.relative_to(root).as_posix()
        if any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(path.name, pat) for pat in excludes):
            continue
        if path.is_file():
            files.append(path)
    return files


# --------------------------------------------------------------------------- #
# Parallel analysis
# --------------------------------------------------------------------------- #
def default_jobs() -> int:
    try:
        n = len(os.sched_getaffinity(0))
    except AttributeError:
        n = os.cpu_count() or 1
    return max(1, min(n, MAX_AUTO_JOBS))


def parallel_map(func: Callable[[T], R], items: list[T], jobs: int) -> list[R]:

    chunk = max(1, len(items) // (jobs * 4))
    with Pool(processes=jobs) as pool:
        return pool.map(func, items, chunksize=chunk)


def check_file(path: Path, root: Path, allowed: frozenset[str]) -> Entry:
    name = path.relative_to(root).as_posix()
    try:
        source = path.read_bytes()
    except OSError as exc:
        return Entry(name, error=f"ReadError: {exc}")

    mods, error_line = parse_imports(source)
    if error_line is not None:
        return Entry(name, error=f"SyntaxError: could not parse (line {error_line})")

    deps = sorted(m for m in mods if m not in STDLIB and m not in allowed)
    return Entry(name, deps=deps)


def analyze(
    files: list[Path], root: Path, allowed: set[str], jobs: int, on_result: Callable[[Entry], None] | None = None
) -> Report:
    worker = partial(check_file, root=root, allowed=frozenset(allowed))
    entries: list[Entry] = []

    def emit(e: Entry) -> None:
        entries.append(e)
        if on_result is not None:
            on_result(e)

    if jobs > 1 and len(files) >= MP_THRESHOLD:
        try:
            from multiprocessing import Pool

            # Small chunks keep output lively; larger ones cut IPC overhead
            chunk = max(1, min(16, len(files) // (jobs * 8)))
            with Pool(processes=jobs) as pool:
                for e in pool.imap_unordered(worker, files, chunksize=chunk):
                    emit(e)
        except (OSError, ImportError, NotImplementedError) as exc:
            print(f"note: multiprocessing unavailable ({exc}); running serially", file=sys.stderr)
            # Skip files already finished before the failure, so nothing is printed twice
            done = {e.file for e in entries}
            for f in files:
                if f.relative_to(root).as_posix() not in done:
                    emit(worker(f))
    else:
        for f in files:
            emit(worker(f))

    report = Report()
    for e in sorted(entries, key=lambda e: e.file):
        if e.error or e.deps:
            report.with_deps.append(e)
        else:
            report.stdlib_only.append(e.file)
    return report


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #
def render_text(report: Report) -> str:
    lines = ["# Stdlib-only .py files"]
    lines += report.stdlib_only or ["(none)"]
    lines += ["", "# Files with non-stdlib dependencies"]
    lines += [f"{e.file}: {e.error or ', '.join(e.deps)}" for e in report.with_deps] or ["(none)"]
    return "\n".join(lines) + "\n"


def render_json(report: Report) -> str:
    payload = {
        "stdlib_only": report.stdlib_only,
        "with_deps": [{"file": e.file, "dependencies": e.deps, "error": e.error} for e in report.with_deps],
    }
    return json.dumps(payload, indent=2) + "\n"


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
EPILOG = """\
examples:
  %(prog)s                          scan current dir, write only_stdlib.txt
  %(prog)s -r -f json               scan recursively, write only_stdlib.json
  %(prog)s -r -j 4 --stdout         use 4 worker processes, print to terminal
  %(prog)s -r -a numpy -x "test_*"  treat numpy as stdlib, skip test_* files
  %(prog)s -r --check               exit 1 if any dependency found (CI)
  %(prog)s -r --no-mp -v            serial mode with per-file output
"""


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Report .py files that only depend on the stdlib (plus allowed modules).",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("-d", "--dir", type=Path, default=Path("."), help="directory to scan (default: .)")
    p.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="output file (default: only_stdlib.txt, or only_stdlib.json with --format json)",
    )
    p.add_argument(
        "-r", "--recursive", action="store_true", help="scan subdirectories too (skips .venv, .git, __pycache__, etc.)"
    )
    p.add_argument(
        "-a",
        "--allow",
        action="append",
        default=[],
        metavar="MODULE",
        help="extra module name to treat as stdlib (repeatable)",
    )
    p.add_argument(
        "-x", "--exclude", action="append", default=[], metavar="GLOB", help="skip files matching a glob (repeatable)"
    )
    p.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=None,
        metavar="N",
        help=f"worker processes (default: auto, up to {MAX_AUTO_JOBS})",
    )

    p.add_argument("--no-stream", action="store_true", help="do not print each file to stderr as it is checked")

    p.add_argument("--no-mp", action="store_true", help="disable multiprocessing (equivalent to --jobs 1)")
    p.add_argument("--no-editable", action="store_true", help="do not auto-allow packages installed in editable mode")
    p.add_argument("-f", "--format", choices=("text", "json"), default="text", help="output format (default: text)")
    p.add_argument("--stdout", action="store_true", help="print the report instead of writing a file")
    p.add_argument("--check", action="store_true", help="exit with status 1 if any file has non-stdlib deps (for CI)")
    verbosity = p.add_mutually_exclusive_group()
    verbosity.add_argument("-q", "--quiet", action="store_true", help="suppress the summary line")
    verbosity.add_argument("-v", "--verbose", action="store_true", help="print per-file results to stderr")
    args = p.parse_args(argv)
    if args.jobs is not None and args.jobs < 1:
        p.error("--jobs must be at least 1")
    return args


def stream_line(e: Entry, verbose: bool) -> str:
    if e.error:
        return f"fail  {e.file}: {e.error}"
    if e.deps:
        return f"deps  {e.file}" + (f": {', '.join(e.deps)}" if verbose else "")
    return f"ok    {e.file}"


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    root: Path = args.dir
    if not root.is_dir():
        print(f"error: {root} is not a directory", file=sys.stderr)
        return 2

    allowed = set(DEFAULT_ALLOWED) | set(args.allow)
    if not args.no_editable:
        allowed |= editable_top_level_modules()

    output = args.output or Path("only_stdlib.json" if args.format == "json" else "only_stdlib.txt")
    jobs = 1 if args.no_mp else (args.jobs or default_jobs())

    files = iter_py_files(root, args.recursive, args.exclude, output)

    on_result = None
    if not (args.quiet or args.no_stream):

        def on_result(e: Entry) -> None:
            print(stream_line(e, args.verbose), file=sys.stderr, flush=True)

    report = analyze(files, root, allowed, jobs, on_result)

    content = render_json(report) if args.format == "json" else render_text(report)

    if args.stdout:
        sys.stdout.write(content)
    else:
        output.write_text(content, encoding="utf-8")
        if not args.quiet:
            print(
                f"Wrote {len(report.stdlib_only)} stdlib-only and {len(report.with_deps)} dependent file(s) to {output}"
            )

    if args.check and report.with_deps:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
