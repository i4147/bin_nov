#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement py_refact.py, a Termux CLI that merges a multi-file Python package (a scanned directory tree or a pre-merged sentinel file) into one deduplicated, dependency-ordered Python 3.12 module with Python 2 constructs removed and pathlib, multiprocessing.Pool, and loguru idioms applied.

## Goal
The tool consolidates many small Python modules into a single importable file. Inputs: the current directory scanned recursively for .py files (default), or a merged file containing "File:" sentinel lines when -f is given. Output: one generated .py file (default out.py) containing a generated module docstring, consolidated imports, an __all__ list, and merged constants, classes, and functions in dependency order. It is a migration aid: generated content carries TODO(manual-review) markers the user must review.

## Interface
CLI (argparse, RawDescriptionHelpFormatter, description from the module docstring):
- -f/--file: path of a merged input file whose lines start with sentinel comments of the form "# File: relpath" (line regex: hash sign, optional whitespace, "File:", whitespace, path).
- -o/--output: output .py filename (default out.py).
Entry point: main() -> None behind an if __name__ == "__main__" guard invoked as raise SystemExit(main()); validation failures call sys.exit with a message.

Public functions (exact signatures):
rglob(root, pattern="*", skip_dirs=None); find_source_files(root: Path) -> list[Path]; parse_merged_file(merged_path: Path) -> dict[str, str]; load_sources(args: argparse.Namespace) -> dict[str, str]; strip_six_and_py2(text: str) -> str; flag_ambiguous_paths(text: str) -> str; rewrite_os_path(text: str) -> str; rewrite_parallelism(text: str) -> str; rewrite_logging(text: str) -> str; strip_relative_imports(text: str) -> str; apply_all_rewrites(text: str) -> str; block_hash(node_source: str) -> str; collect_top_level_items(filename: str, text: str) -> tuple[list[str], list[CollectedItem]]; dedup_by_hash(items: list[CollectedItem]) -> list[CollectedItem]; resolve_name_collisions(items: list[CollectedItem]) -> list[CollectedItem]; extract_referenced_names(source: str) -> set[str]; topo_sort_items(items: list[CollectedItem]) -> list[CollectedItem]; optimize_imports(raw_imports: list[str]) -> str; build_module_docstring(filenames: list[str], n_constants: int, n_classes: int, n_functions: int, used_pathlib: bool, used_pool: bool, used_loguru: bool) -> str; strip_docstrings_and_comments(source: str) -> str; determine_output_path(requested: str | None) -> Path; build_output(sources: dict[str, str]) -> str; main() -> None.

Class CollectedItem: __slots__ = ("name", "kind", "source", "hash", "origin", "node"); __init__(self, name: str, kind: str, source: str, origin: str, node: ast.AST) -> None; the hash attribute is computed in the constructor from source.

Contracted constants: WORKERS: int = 6; _RGLIB_SKIP_DIRS (heavy directory names: VCS dirs, __pycache__, tool caches, venv names, node_modules, site-packages, dist, build, target, IDE dirs, .cache, __pypackages__, .gradle); FILE_SENTINEL; SIX_MOVES_MAP (six.moves.copyreg to copyreg, six.moves.urllib to urllib, six.moves.http_client to http.client, six.moves.cPickle to pickle, six.moves.input/zip/map/range to the plain builtins); TEXT_REWRITES and OS_PATH_REWRITES (ordered (compiled pattern, replacement) tables); AMBIGUOUS_MARKERS (patterns for os.path.join( and os.path.split(); POOL_BLOCK_RE, LOGGING_IMPORT_RE, LOGGER_GETLOGGER_RE, BASICCONFIG_RE, WORKERS_ARG_RE, WORKERS_CLI_LINE_RE, PICKLE_METHOD_BLOCK_RE.

## Behavior & Invariants
- rglob walks with os.scandir, never follows symlinks, skips skip_dirs names, matches with fnmatchcase, swallows OSError (partial results), delegates to Path.rglob for slashed patterns. find_source_files returns sorted *.py real files.
- load_sources: with -f the path is expanduser plus resolve; missing file exits with "error: -f target not found: {path}"; no sentinels exits with "error: no '# File: ...' sentinels found in -f input". Directory mode maps relative path to text; no .py files exits with "error: no .py files found under {root}".
- Rewrites run per file in this order. (1) strip_six_and_py2 removes __future__ import lines; converts unicode(x, utf-8) calls into x.decode("utf-8"); renames bare unicode to str (except assignments of string literals), basestring to (str, bytes), string_types to str, binary_type to bytes, xrange to range; iteritems/iterkeys/itervalues to items/keys/values; super(AnyClass, self) to super(); def __unicode__ to def __str__; drops @implements_to_string decorators; replaces SIX_MOVES_MAP keys textually; deletes copyreg.pickle MethodType registrations plus following _pickle_method/_unpickle_method helper definitions. (2) rewrite_os_path maps os.path.exists/isdir/isfile to Path(...).exists()/is_dir()/is_file(), os.makedirs to Path(...).mkdir(parents=True, exist_ok=True), os.remove to unlink, os.listdir to list(Path(...).iterdir()), abspath to resolve, expanduser to Path(...).expanduser(), basename to Path(...).name, dirname to str(Path(...).parent), splitext to (Path(...).stem, Path(...).suffix); then flag_ambiguous_paths appends a "TODO(manual-review): verify this is a filesystem path, not a URL..." trailing comment to every line containing os.path.join( or os.path.split( lacking one. (3) rewrite_parallelism deletes concurrent.futures import lines, rewrites "with Executor(...) as name:" plus a for loop over name.map(fn, iterable) into "with mp.Pool(WORKERS) as pool:" plus "for item in pool.imap_unordered(fn, iterable):", deletes add_argument lines registering -w or --workers, and strips workers= keyword substrings globally. (4) rewrite_logging turns import logging into from loguru import logger, deletes logger = logging.getLogger(...) lines, and expands logging.basicConfig(...) into logger.remove() plus logger.add(sys.stderr, level="INFO", format="{time:YYYY-MM-DD HH:mm:ss.SSS} {level} {file.name}:{line} {message}"). (5) strip_relative_imports deletes relative import lines.
- collect_top_level_items parses with ast.parse; a SyntaxError prints "warning: {file} failed to parse after rewrites ({exc}); skipping its body" to stderr and yields nothing for that file. Imports are recorded via ast.unparse. Items: ClassDef; FunctionDef/AsyncFunctionDef (any named main is dropped); Assign with one uppercase Name target and AnnAssign with an uppercase Name target become constants.
- dedup_by_hash uses block_hash (source stripped, trailing whitespace removed per line, joined with newline, sha256 hex); first occurrence wins, order preserved.
- resolve_name_collisions: duplicate names print a stderr note listing origins; the first definition is kept, later ones renamed name_1, name_2, ... with only the first occurrence of the old name rewritten inside the item source.
- topo_sort_items: Kahn's algorithm over identifier references restricted to known item names; ready nodes emitted in sorted order; a cyclic remainder is appended in sorted order.
- optimize_imports dedupes and sorts; classifies by top-level module via sys.stdlib_module_names (when present) plus os, sys, pathlib, re, ast, hashlib, argparse; stdlib group then other group, blank-line separated.
- build_output: iterates sources sorted by key; sets used flags when rewritten text contains mp.Pool, loguru, or Path(; appends import multiprocessing as mp, from pathlib import Path, and from loguru import logger plus import sys as needed; emits WORKERS: int = 6 before the constants when pool rewriting happened; constants sorted by name, then topo-sorted classes, then topo-sorted functions, blocks separated by two blank lines; __all__ lists sorted public names; the body passes through strip_docstrings_and_comments (AST-based: remove leading string expressions from module/class/function bodies, insert pass when a body empties, unparse; unparseable input returned unchanged); build_module_docstring opens with a TODO(manual-review) disclaimer and lists merged filenames, item counts, the target (Python 3.12, Linux/Termux, no Python 2 layer), and the infrastructure features actually used.
- The final text is validated with ast.parse; a SyntaxError prints a warning to stderr and the file is still written.
- determine_output_path: requested name or out.py; when taken, writes {stem}_{n}{suffix} from n=1 upward with a stderr note.
- Success prints "wrote {path} ({n} source files merged, {k} manual-review markers)".

## Constraints

- Stdlib only: argparse, ast, fnmatch.fnmatchcase, hashlib, os, pathlib, re, sys.
- Keep the rewrites as declarative (pattern, replacement) tables applied in a fixed order; dedup and ordering operate on source text and hashes, with AST use limited to parse/unparse as specified.
"""

from __future__ import annotations
import argparse
import ast
from fnmatch import fnmatchcase
import hashlib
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


WORKERS: int = 6

FILE_SENTINEL = re.compile(r"^#\s*File:\s*(.+?)\s*$")

SIX_MOVES_MAP: dict[str, str] = {
    "six.moves.copyreg": "copyreg",
    "six.moves.urllib": "urllib",
    "six.moves.http_client": "http.client",
    "six.moves.cPickle": "pickle",
    "six.moves.input": "input",
    "six.moves.zip": "zip",
    "six.moves.map": "map",
    "six.moves.range": "range",
}

TEXT_REWRITES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"^\s*from __future__ import [^\n]+\n", re.MULTILINE), ""),
    (re.compile(r"\bunicode\s*\(([^,()]+),\s*['\"]utf-8['\"]\s*\)"), r"\1.decode('utf-8')"),
    (re.compile(r"(?<!\.)\bunicode\b(?!\s*=\s*['\"])"), "str"),
    (re.compile(r"\bbasestring\b"), "(str, bytes)"),
    (re.compile(r"\bstring_types\b"), "str"),
    (re.compile(r"\bbinary_type\b"), "bytes"),
    (re.compile(r"\bxrange\b"), "range"),
    (re.compile(r"(\w+)\.iteritems\(\)"), r"\1.items()"),
    (re.compile(r"(\w+)\.iterkeys\(\)"), r"\1.keys()"),
    (re.compile(r"(\w+)\.itervalues\(\)"), r"\1.values()"),
    (re.compile(r"\bsuper\(\s*\w+\s*,\s*self\s*\)"), "super()"),
    (re.compile(r"\bdef __unicode__\b"), "def __str__"),
    (re.compile(r"^\s*@implements_to_string\s*\n", re.MULTILINE), ""),
]

OS_PATH_REWRITES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bos\.path\.exists\(([^()]*)\)"), r"Path(\1).exists()"),
    (re.compile(r"\bos\.path\.isdir\(([^()]*)\)"), r"Path(\1).is_dir()"),
    (re.compile(r"\bos\.path\.isfile\(([^()]*)\)"), r"Path(\1).is_file()"),
    (re.compile(r"\bos\.makedirs\(([^,()]*)\)"), r"Path(\1).mkdir(parents=True, exist_ok=True)"),
    (re.compile(r"\bos\.remove\(([^()]*)\)"), r"Path(\1).unlink()"),
    (re.compile(r"\bos\.listdir\(([^()]*)\)"), r"list(Path(\1).iterdir())"),
    (re.compile(r"\bos\.path\.abspath\(([^()]*)\)"), r"Path(\1).resolve()"),
    (re.compile(r"\bos\.path\.expanduser\(([^()]*)\)"), r"Path(\1).expanduser()"),
    (re.compile(r"\bos\.path\.basename\(([^()]*)\)"), r"Path(\1).name"),
    (re.compile(r"\bos\.path\.dirname\(([^()]*)\)"), r"str(Path(\1).parent)"),
    (re.compile(r"\bos\.path\.splitext\(([^()]*)\)"), r"(Path(\1).stem, Path(\1).suffix)"),
]

AMBIGUOUS_MARKERS: list[re.Pattern] = [re.compile(r"\bos\.path\.join\("), re.compile(r"\bos\.path\.split\(")]

POOL_BLOCK_RE = re.compile(
    r"with\s+(?:ProcessPoolExecutor|ThreadPoolExecutor)\s*\(\s*(?:max_workers\s*=\s*[^)]*)?\)\s+as\s+(\w+)\s*:\s*\n"
    r"((?:[ \t]+.*\n)*?)"
    r"[ \t]*for\s+(\w+)\s+in\s+\1\.map\(([^,]+),\s*([^)]+)\)\s*:"
)

LOGGING_IMPORT_RE = re.compile(r"^import logging\n", re.MULTILINE)
LOGGER_GETLOGGER_RE = re.compile(r"^\s*\w+\s*=\s*logging\.getLogger\([^)]*\)\n", re.MULTILINE)
BASICCONFIG_RE = re.compile(r"logging\.basicConfig\([^)]*\)")
WORKERS_ARG_RE = re.compile(r"(?:workers\s*=\s*[\w.]+\s*,?\s*)")
WORKERS_CLI_LINE_RE = re.compile(r"^.*add_argument\(\s*['\"](-w|--workers)['\"].*\n", re.MULTILINE)

PICKLE_METHOD_BLOCK_RE = re.compile(
    r"^\s*copyreg\.pickle\(types\.MethodType,.*?\)\s*\n"
    r"(?:^\s*def _(?:un)?pickle_method\b.*(?:\n(?:[ \t].*)?)*\n?)*",
    re.MULTILINE,
)


def find_source_files(root: Path) -> list[Path]:
    return sorted(p for p in rglob(root, "*.py") if p.is_file())


def parse_merged_file(merged_path: Path) -> dict[str, str]:
    files: dict[str, list[str]] = {}
    current: str | None = None
    for line in merged_path.read_text(encoding="utf-8").splitlines():
        match = FILE_SENTINEL.match(line)
        if match:
            current = match.group(1)
            files[current] = []
            continue
        if current is not None:
            files[current].append(line)
    return {name: "\n".join(lines) for name, lines in files.items()}


def load_sources(args: argparse.Namespace) -> dict[str, str]:
    if args.file:
        merged_path = Path(args.file).expanduser().resolve()
        if not merged_path.is_file():
            sys.exit(f"error: -f target not found: {merged_path}")
        sources = parse_merged_file(merged_path)
        if not sources:
            sys.exit("error: no '# File: ...' sentinels found in -f input")
        return sources

    root = Path(".").resolve()
    py_files = find_source_files(root)
    if not py_files:
        sys.exit(f"error: no .py files found under {root}")
    return {str(p.relative_to(root)): p.read_text(encoding="utf-8") for p in py_files}


def strip_six_and_py2(text: str) -> str:
    for pattern, repl in TEXT_REWRITES:
        text = pattern.sub(repl, text)
    for six_path, native in SIX_MOVES_MAP.items():
        text = text.replace(six_path, native)
    text = PICKLE_METHOD_BLOCK_RE.sub("", text)
    return text


def flag_ambiguous_paths(text: str) -> str:
    lines = text.splitlines()
    out = []
    for line in lines:
        if any(p.search(line) for p in AMBIGUOUS_MARKERS) and "TODO(manual-review)" not in line:
            out.append(
                line
                + "  # TODO(manual-review): verify this is a filesystem path, not a URL, before trusting the pathlib rewrite"
            )
        else:
            out.append(line)
    return "\n".join(out)


def rewrite_os_path(text: str) -> str:
    for pattern, repl in OS_PATH_REWRITES:
        text = pattern.sub(repl, text)
    return flag_ambiguous_paths(text)


def rewrite_parallelism(text: str) -> str:
    text = re.sub(r"^from concurrent\.futures import[^\n]*\n", "", text, flags=re.MULTILINE)

    def _replace_pool_block(match: re.Match) -> str:
        loop_var, body, item_var, fn_name, iterable = match.groups()
        return (
            f"with mp.Pool(WORKERS) as pool:\n"
            f"    for {item_var} in pool.imap_unordered({fn_name.strip()}, {iterable.strip()}):"
        )

    text = POOL_BLOCK_RE.sub(_replace_pool_block, text)
    text = WORKERS_CLI_LINE_RE.sub("", text)
    text = WORKERS_ARG_RE.sub("", text)
    return text


def rewrite_logging(text: str) -> str:
    text = LOGGING_IMPORT_RE.sub("from loguru import logger\n", text)
    text = LOGGER_GETLOGGER_RE.sub("", text)
    text = BASICCONFIG_RE.sub(
        "logger.remove()\n"
        'logger.add(sys.stderr, level="INFO", '
        'format="{time:YYYY-MM-DD HH:mm:ss.SSS} {level} {file.name}:{line} {message}")',
        text,
    )
    return text


def strip_relative_imports(text: str) -> str:
    text = re.sub(r"^\s*from \.+\S*\s+import[^\n]*\n", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*import \.+\S*\n", "", text, flags=re.MULTILINE)
    return text


def apply_all_rewrites(text: str) -> str:
    text = strip_six_and_py2(text)
    text = rewrite_os_path(text)
    text = rewrite_parallelism(text)
    text = rewrite_logging(text)
    text = strip_relative_imports(text)
    return text


def block_hash(node_source: str) -> str:
    normalized = "\n".join(line.rstrip() for line in node_source.strip().splitlines())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


class CollectedItem:
    __slots__ = ("name", "kind", "source", "hash", "origin", "node")

    def __init__(self, name: str, kind: str, source: str, origin: str, node: ast.AST) -> None:
        self.name = name
        self.kind = kind
        self.source = source
        self.hash = block_hash(source)
        self.origin = origin
        self.node = node


def collect_top_level_items(filename: str, text: str) -> tuple[list[str], list[CollectedItem]]:
    try:
        tree = ast.parse(text, filename=filename)
    except SyntaxError as exc:
        print(f"warning: {filename} failed to parse after rewrites ({exc}); skipping its body", file=sys.stderr)
        return [], []

    lines = text.splitlines()
    imports: list[str] = []
    items: list[CollectedItem] = []

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            imports.append(ast.unparse(node))
            continue

        start = node.lineno - 1
        end = getattr(node, "end_lineno", start + 1)
        source = "\n".join(lines[start:end])

        if isinstance(node, ast.ClassDef):
            items.append(CollectedItem(node.name, "class", source, filename, node))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name == "main":
                continue
            items.append(CollectedItem(node.name, "function", source, filename, node))
        elif (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id.isupper()
        ):
            items.append(CollectedItem(node.targets[0].id, "constant", source, filename, node))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id.isupper():
            items.append(CollectedItem(node.target.id, "constant", source, filename, node))

    return imports, items


def dedup_by_hash(items: list[CollectedItem]) -> list[CollectedItem]:
    seen_hashes: set[str] = set()
    result: list[CollectedItem] = []
    for item in items:
        if item.hash in seen_hashes:
            continue
        seen_hashes.add(item.hash)
        result.append(item)
    return result


def resolve_name_collisions(items: list[CollectedItem]) -> list[CollectedItem]:
    by_name: dict[str, list[CollectedItem]] = {}
    for item in items:
        by_name.setdefault(item.name, []).append(item)

    resolved: list[CollectedItem] = []
    for name, group in by_name.items():
        if len(group) == 1:
            resolved.append(group[0])
            continue
        print(
            f"note: {len(group)} distinct definitions of '{name}' found "
            f"({', '.join(i.origin for i in group)}); keeping the first, "
            f"renaming the rest with a numeric suffix",
            file=sys.stderr,
        )
        for idx, item in enumerate(group):
            if idx == 0:
                resolved.append(item)
                continue
            new_name = f"{name}_{idx}"
            item.source = re.sub(rf"\b{re.escape(name)}\b", new_name, item.source, count=1)
            item.name = new_name
            resolved.append(item)
    return resolved


def extract_referenced_names(source: str) -> set[str]:
    return set(re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\b", source))


def topo_sort_items(items: list[CollectedItem]) -> list[CollectedItem]:
    names = {item.name for item in items}
    by_name = {item.name: item for item in items}

    deps: dict[str, set[str]] = {}
    for item in items:
        refs = extract_referenced_names(item.source) & names
        refs.discard(item.name)
        deps[item.name] = refs

    in_degree = {name: 0 for name in by_name}
    dependents: dict[str, list[str]] = {name: [] for name in by_name}
    for name, refs in deps.items():
        for ref in refs:
            in_degree[name] += 1
            dependents[ref].append(name)

    queue = sorted(name for name, deg in in_degree.items() if deg == 0)
    ordered: list[str] = []
    while queue:
        queue.sort()
        current = queue.pop(0)
        ordered.append(current)
        for dependent in dependents[current]:
            in_degree[dependent] -= 1
            if in_degree[dependent] == 0:
                queue.append(dependent)

    if len(ordered) != len(by_name):
        remaining = sorted(set(by_name) - set(ordered))
        ordered.extend(remaining)

    return [by_name[name] for name in ordered]


def optimize_imports(raw_imports: list[str]) -> str:
    unique = sorted(set(line for line in raw_imports if line.strip()))
    stdlib_modules = set(sys.stdlib_module_names) if hasattr(sys, "stdlib_module_names") else set()

    stdlib_lines: list[str] = []
    thirdparty_lines: list[str] = []

    for line in unique:
        if line.startswith("import "):
            top_module = line[len("import ") :].split(".")[0].split(" as ")[0].strip()
        elif line.startswith("from "):
            top_module = line[len("from ") :].split(".")[0].split(" import")[0].strip()
        else:
            top_module = ""

        if top_module in stdlib_modules or top_module in {"os", "sys", "pathlib", "re", "ast", "hashlib", "argparse"}:
            stdlib_lines.append(line)
        else:
            thirdparty_lines.append(line)

    parts = []
    if stdlib_lines:
        parts.append("\n".join(sorted(stdlib_lines)))
    if thirdparty_lines:
        parts.append("\n".join(sorted(thirdparty_lines)))
    return "\n\n".join(parts)


def build_module_docstring(
    filenames: list[str],
    n_constants: int,
    n_classes: int,
    n_functions: int,
    used_pathlib: bool,
    used_pool: bool,
    used_loguru: bool,
) -> str:
    features = []
    if used_pathlib:
        features.append("pathlib.Path for all filesystem operations")
    if used_pool:
        features.append(f"multiprocessing.Pool with WORKERS = {WORKERS} for any parallel work")
    if used_loguru:
        features.append("loguru for logging, configured via logger.remove()/logger.add()")

    feature_text = "; ".join(features) if features else "no additional infrastructure beyond the merged API"

    lines = [
        "TODO(manual-review): this docstring is a generated summary, not a verified",
        "original prompt. Replace it with an accurate description before relying on it",
        "as documentation, or hand it to an LLM to phrase as a proper generation prompt.",
        "",
        f"Source files merged ({len(filenames)}): {', '.join(filenames)}",
        f"Result: {n_constants} constant(s), {n_classes} class(es), {n_functions} function(s).",
        f"Target: Python 3.12, Linux/Termux, no Python 2 compatibility layer.",
        f"Infrastructure: {feature_text}.",
    ]
    return '"""\n' + "\n".join(lines) + '\n"""\n'


def strip_docstrings_and_comments(source: str) -> str:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source

    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                body.pop(0)
                if not body:
                    body.append(ast.Pass())

    return ast.unparse(tree)


def determine_output_path(requested: str | None) -> Path:
    candidate = Path(requested) if requested else Path("out.py")
    if not candidate.exists():
        return candidate
    n = 1
    while True:
        alt = candidate.with_name(f"{candidate.stem}_{n}{candidate.suffix}")
        if not alt.exists():
            print(f"note: '{candidate}' already exists, writing to '{alt}' instead", file=sys.stderr)
            return alt
        n += 1


def build_output(sources: dict[str, str]) -> str:
    all_imports: list[str] = []
    all_items: list[CollectedItem] = []
    used_pool = used_loguru = used_pathlib = False

    for filename, raw_text in sorted(sources.items()):
        rewritten = apply_all_rewrites(raw_text)
        used_pool = used_pool or "mp.Pool" in rewritten
        used_loguru = used_loguru or "loguru" in rewritten
        used_pathlib = used_pathlib or "Path(" in rewritten

        file_imports, file_items = collect_top_level_items(filename, rewritten)
        all_imports.extend(file_imports)
        all_items.extend(file_items)

    all_items = dedup_by_hash(all_items)
    all_items = resolve_name_collisions(all_items)

    constants = sorted((i for i in all_items if i.kind == "constant"), key=lambda i: i.name)
    classes = topo_sort_items([i for i in all_items if i.kind == "class"])
    functions = topo_sort_items([i for i in all_items if i.kind == "function"])

    if used_pool:
        all_imports.append("import multiprocessing as mp")
    if used_pathlib:
        all_imports.append("from pathlib import Path")
    if used_loguru:
        all_imports.append("from loguru import logger")
        all_imports.append("import sys")

    imports_block = optimize_imports(all_imports)

    body_sections = []
    if used_pool:
        body_sections.append(f"WORKERS: int = {WORKERS}\n")

    if constants:
        body_sections.append("\n".join(i.source.strip() for i in constants))
    if classes:
        body_sections.append("\n\n\n".join(i.source.strip() for i in classes))
    if functions:
        body_sections.append("\n\n\n".join(i.source.strip() for i in functions))

    public_names = sorted(i.name for i in constants + classes + functions)
    all_decl = "__all__ = [\n" + "".join(f'    "{n}",\n' for n in public_names) + "]\n"

    body = "\n\n\n".join(s for s in body_sections if s)
    stripped_body = strip_docstrings_and_comments(body) if body.strip() else body

    docstring = build_module_docstring(
        filenames=list(sources.keys()),
        n_constants=len(constants),
        n_classes=len(classes),
        n_functions=len(functions),
        used_pathlib=used_pathlib,
        used_pool=used_pool,
        used_loguru=used_loguru,
    )

    return docstring + "\n" + imports_block.strip() + "\n\n\n" + all_decl + "\n\n" + stripped_body + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-f", "--file", help="merged input file with '# File: relpath' sentinels")
    parser.add_argument("-o", "--output", help="output .py filename (default: out.py)")
    args = parser.parse_args()

    sources = load_sources(args)
    output_src = build_output(sources)

    try:
        ast.parse(output_src)
    except SyntaxError as exc:
        print(f"warning: generated output has a syntax issue and needs manual review: {exc}", file=sys.stderr)

    out_path = determine_output_path(args.output)
    out_path.write_text(output_src, encoding="utf-8")
    print(
        f"wrote {out_path} ({len(sources)} source files merged, "
        f"{output_src.count('TODO(manual-review)')} manual-review markers)"
    )


if __name__ == "__main__":
    raise SystemExit(main())
