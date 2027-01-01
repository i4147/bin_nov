#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement myinfo, a Termux CLI that injects personal metadata (name, email, GitHub username) from a validated JSON info file into Python project files, offering a format-aware structured engine for pyproject.toml/setup.cfg/setup.py and a regex-based scan engine that rewrites every matching file in a project tree.

## Goal

Read personal metadata from a JSON file (default the dot-myinfo file in the home directory) and stamp it into packaging files. Engine 1 (structured) edits one project's pyproject.toml, setup.cfg, and setup.py with format-aware parsers so unrelated formatting survives. Engine 2 (scan) walks a directory tree and regex-rewrites every setup.py, setup.cfg, pyproject.toml, MANIFEST.in, tox.ini, and Pipfile found. The CLI is prog "myinfo" with two required subparsers (dest "command"): structured and scan. Both share a parent parser: -i/--info type Path default the home dot-myinfo path; -d/--dry-run store_true (report without writing); -D/--diff store_true (print a unified diff of every change); -c/--check store_true (implies dry-run semantics and exits 1 when any file would change); -q/--quiet store_true (suppress per-file status lines). structured adds -p/--pyproject (default pyproject.toml), -s/--setupcfg (default setup.cfg), -S/--setuppy (default setup.py), -f/--force-setuppy store_true (inject into setup.py even when pyproject.toml exists). scan adds positional project_dir (type Path) and repeatable -I/--include (metavar NAME, append, default empty list) naming extra filenames to scan. -v/--version prints the program name and version. main(argv: Sequence[str] | None = None) -> int dispatches to the subcommand handler stored on the namespace and returns its value as int.

## Interface

Module constants: __version__ = "1.0.0"; INFO_PATH = Path.home() / ".myinfo"; DEFAULT_PYPROJECT / DEFAULT_SETUPCFG / DEFAULT_SETUPPY = pyproject.toml / setup.cfg / setup.py; REQUIRED_KEYS = ("name", "email", "github_username"); TARGET_FILENAMES = frozenset of setup.py, setup.cfg, pyproject.toml, MANIFEST.in, tox.ini, Pipfile; GITHUB_USER_RE matching one or more letters, digits, underscores, dots, or hyphens; _HEADER_RE recognizing an INI section header line; _KEY_RE recognizing an INI key assignment at line start; Edit = tuple of (start offset, end offset, replacement string); Transform = tuple of (compiled regex, match-to-string callable).

Types: Info (TypedDict with keys name, email, github_username, all str); Plan (NamedTuple with original: str and new: str).

Functions (signatures are the contract):
- load_info(path: Path) -> Info: exits via sys.exit with a message when the file is missing ("Missing info file: <path>"), is not valid JSON, is not a JSON object, is missing or has empty values for any required key (listing the missing keys), or has a github_username that does not fully match the allowed username pattern; values are coerced to str.
- _emit(path: Path, plan: Plan, *, dry_run: bool, show_diff: bool, check: bool, quiet: bool) -> bool: no-op returning False when the text is unchanged; with diff enabled print a unified diff (fromfile the path, tofile the path plus " (new)") followed by a blank line; under dry-run or check print "would update: <path>" (unless quiet or the diff already showed) and return True; otherwise write atomically (UTF-8) and print "updated: <path>" unless quiet, returning True.
- plan_pyproject(info: Info, path: Path) -> Plan | None; plan_setupcfg(info: Info, path: Path) -> Plan | None; plan_setuppy(info: Info, path: Path) -> Plan | None.
- run_structured(args: argparse.Namespace) -> int; run_scan(args: argparse.Namespace) -> int.
- build_transformations(info: Info) -> dict[str, list[Transform]]; find_target_files(root: Path, extra: Iterable[str] = ()) -> Iterator[Path]; plan_scan_file(path: Path, transforms: Iterable[Transform]) -> Plan | None.
- Internal helpers to keep: _pyproject_slug(doc), _update_ini_section(text, section, updates), _offset(src, lineno, col), _node_end_offset(src, node), _find_setup_call(src), _guess_indent(src, call), _setup_slug(src, call), _apply_edits(src, edits).

## Behavior & Invariants

Structured engine. pyproject.toml: parse with tomlkit (format-preserving); create the project table when absent; replace authors with an array of tables containing exactly one table with name and email from the info; compute base URL as the GitHub URL of the username plus a slug taken from project.name, falling back to the current directory name; set urls table keys Homepage and Repository to the base and Issues to base plus the issues path. setup.cfg: use the INI section rewriter on section metadata with updates author, author_email, and url (the GitHub profile URL of the username); the rewriter replaces matching key lines inside the section with "key = value" lines, appends any update keys missing at the end of the section (or end of file), and when the whole section is absent appends it after ensuring the file ends with a newline and a blank separator line.

setup.py: locate the setup call by AST walk (a call whose function is a bare name setup or an attribute ending in setup); a syntax error or missing call prints "Warning: <path>: <reason>; skipping" to stderr and yields no plan; a call using keyword-unpacking (star-star kwargs) is skipped with a warning to avoid conflicts. For each of author, author_email, and url: when the keyword exists, replace exactly the value node's source span with repr of the new value (url uses the username plus the project slug taken from the setup call's name keyword, else the current directory name); when a keyword is missing, insert it before the call's closing parenthesis: verify the byte before the call's end offset is a closing paren (else warn and skip); for a single-line call, insert with a separator depending on the preceding character (nothing right after an open paren, a space after a comma, comma-and-space otherwise); for a multi-line call whose closing paren sits alone on its line, add a comma to the previous entry line when it does not already end with a comma or open paren, then insert one "key = value," line per missing key at the guessed indentation (derived from the first keyword's own indentation, defaulting to four spaces); for a multi-line call with trailing content on the last line, insert after a comma (omitted when the previous character is an open paren or comma) a newline-prefixed, indentation-guessed run of "key = value," lines. Edits are applied from the highest offset backwards so earlier spans stay valid.

run_structured: load the info once; process pyproject.toml and setup.cfg in order, printing "Skipping <path> (not found)" to stderr when absent; then setup.py, which is skipped with the message "Skipping <path> (pyproject.toml present; pass --force-setuppy to override)" whenever pyproject.toml exists and --force-setuppy was not passed, or "Skipping <path> (not found)" when the file is absent. Count changed files, print "<n> file(s) changed" with a " (dry-run)" suffix when dry-run or check applied, and exit 1 only under --check when something would have changed.

Scan engine. build_transformations returns a suffix-keyed table of ordered transformations; common rules applied to every supported suffix rewrite GitHub repository URLs (http or https, optionally prefixed www, not preceded by a git-plus editable-install prefix) whose username segment differs from the info username, plus bare github.com slash URLs, and rewrite any "<user>.github.io" domain whose user differs to the info username. Python-file rules rewrite author, author_email, maintainer, and maintainer_email assignments preserving the original quote character. Config rules (suffixes .cfg and .ini) rewrite the same four keys as line-anchored bare values. TOML rules rewrite author and author_email quoted values, the name and email fields inside authors or maintainers tables, and, as a final fallback, replace a non-empty inline authors or maintainers list with a single quoted "Name <email>" entry (leaving empty lists and table-style entries to the earlier rules). The suffix map is: .py gets the Python rules plus common; .cfg and .ini get the config rules plus common; .toml gets the TOML rules plus common; all other suffixes get nothing.

find_target_files: os.walk the root, pruning any directory listed in the device helper's skip set and walking directories in sorted order, yielding files whose exact name is in the target set (extended by extras), also in sorted order. plan_scan_file reads the file as UTF-8, printing "  skipped <path>: <reason>" to stderr on decode or OS errors; applies every transformation pattern in order via substitution; returns a plan only when the text changed.

run_scan: exits via sys.exit when project_dir is not a directory; loads the info; builds the transformation table once; walks the tree counting scanned files, applying suffix-specific transforms, and emitting plans through the shared emit path; finishes with a blank line then "Scanned <n> file(s), <m> changed" plus the dry-run suffix, exiting 1 only under --check when changes would occur.

## Constraints

Required stdlib: argparse, ast, collections.abc (Callable, Iterable, Iterator, Sequence), difflib, json, os, pathlib, re, sys, typing (TYPE_CHECKING, Any, NamedTuple, TypedDict). Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations` at top.

External dependencies: tomlkit is mandatory (an import failure exits with a pip install hint) and is used for format-preserving TOML parse, table and array-of-table construction, and dump; dh (device-side helper lib) supplies atomic_write(path, text, encoding="utf-8") for every write and SKIP_DIRS (directory-name collection pruned during tree walks). Design decisions to keep: plans are pure (original/new string pairs) so dry-run, diff, and check share one code path; structured edits are span-based AST edits applied back-to-front; scan edits are ordered regex substitutions; walk order is deterministic (sorted). Script entry: `if __name__ == "__main__": raise SystemExit(main())`.

## Known Issues

The scan engine matches filenames exactly, so Pipfile (no suffix) is counted as scanned but never transformed, and MANIFEST.in gets no transformations; keep this behavior. The structured engine's setup.py inserter assumes the closing parenthesis ends the call; calls with trailing comments after the paren are handled by the span replacement only for existing keywords, which is intentional.
"""

from __future__ import annotations
import argparse
import ast
from collections.abc import Callable, Iterable, Iterator, Sequence
import difflib
import json
import os
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Any, NamedTuple, TypedDict

from dh import SKIP_DIRS, atomic_write


try:
    import tomlkit
except ImportError:  # pragma: no cover
    sys.exit("This script needs 'tomlkit'. Install with: pip install tomlkit")

__version__: str = "1.0.0"

INFO_PATH = Path.home() / ".myinfo"
DEFAULT_PYPROJECT: Path = Path("pyproject.toml")
DEFAULT_SETUPCFG: Path = Path("setup.cfg")
DEFAULT_SETUPPY: Path = Path("setup.py")

REQUIRED_KEYS: tuple[str, ...] = ("name", "email", "github_username")
TARGET_FILENAMES: frozenset[str] = frozenset({
    "setup.py",
    "setup.cfg",
    "pyproject.toml",
    "MANIFEST.in",
    "tox.ini",
    "Pipfile",
})
GITHUB_USER_RE = re.compile(r"[A-Za-z0-9_.-]+")
_HEADER_RE = re.compile(r"^\s*\[([^\]]+)\]\s*$")
_KEY_RE = re.compile(r"^([A-Za-z0-9_\-]+)\s*=")

Edit = tuple[int, int, str]
Transform = tuple[re.Pattern[str], Callable[[re.Match[str]], str]]


class Info(TypedDict):
    """Validated contents of ``~/.myinfo``."""

    name: str
    email: str
    github_username: str


class Plan(NamedTuple):
    """A pending change for one file."""

    original: str
    new: str


# ---------------------------------------------------------------------------
# Shared: info loading
# ---------------------------------------------------------------------------


def load_info(path: Path) -> Info:
    """Read and validate the ``~/.myinfo`` JSON file."""

    if not path.is_file():
        sys.exit(f"Missing info file: {path}")
    try:
        raw: Any = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        sys.exit(f"Invalid JSON in {path}: {exc}")
    if not isinstance(raw, dict):
        sys.exit(f"{path} must contain a JSON object")
    missing = [key for key in REQUIRED_KEYS if not raw.get(key)]
    if missing:
        sys.exit(f"Missing/empty keys in {path}: {missing}")
    info: Info = {"name": str(raw["name"]), "email": str(raw["email"]), "github_username": str(raw["github_username"])}
    if not GITHUB_USER_RE.fullmatch(info["github_username"]):
        sys.exit(f"Invalid github_username: {info['github_username']!r}")
    return info


# ---------------------------------------------------------------------------
# Shared: emit / preview
# ---------------------------------------------------------------------------


def _emit(path: Path, plan: Plan, *, dry_run: bool, show_diff: bool, check: bool, quiet: bool) -> bool:
    """Write ``plan`` or preview it. Returns ``True`` when a change is pending."""

    if plan.new == plan.original:
        return False
    if show_diff:
        sys.stdout.writelines(
            difflib.unified_diff(
                plan.original.splitlines(keepends=True),
                plan.new.splitlines(keepends=True),
                fromfile=str(path),
                tofile=f"{path} (new)",
            )
        )
        print()
    if dry_run or check:
        if not quiet and not show_diff:
            print(f"would update: {path}")
        return True
    atomic_write(path, plan.new, encoding="utf-8")
    if not quiet:
        print(f"updated: {path}")
    return True


# ---------------------------------------------------------------------------
# Engine 1: structured edits (tomlkit / ast / ini)
# ---------------------------------------------------------------------------


def _pyproject_slug(doc: Any) -> str:
    try:
        name = doc["project"]["name"]
        if name:
            return str(name)
    except (KeyError, TypeError):
        pass
    return Path.cwd().name


def plan_pyproject(info: Info, path: Path) -> Plan | None:
    """Plan author/urls updates for ``pyproject.toml``."""
    original = path.read_text(encoding="utf-8")
    doc: Any = tomlkit.parse(original)
    if "project" not in doc:
        doc["project"] = tomlkit.table()
    project: Any = doc["project"]
    author = tomlkit.table()
    author["name"] = info["name"]
    author["email"] = info["email"]
    authors = tomlkit.aot()
    authors.append(author)
    project["authors"] = authors
    base = f"https://github.com/{info['github_username']}/{_pyproject_slug(doc)}"
    if "urls" not in project:
        project["urls"] = tomlkit.table()
    urls: Any = project["urls"]
    urls["Homepage"] = base
    urls["Repository"] = base
    urls["Issues"] = f"{base}/issues"
    return Plan(original=original, new=tomlkit.dumps(doc))


def _update_ini_section(text: str, section: str, updates: dict[str, str]) -> str:
    """Rewrite keys inside ``[section]`` of an INI file, appending when absent."""
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    in_section = False
    found_section = False
    written: set[str] = set()

    def flush_missing() -> None:
        for key, value in updates.items():
            if key not in written:
                out.append(f"{key} = {value}\n")
                written.add(key)

    for line in lines:
        header = _HEADER_RE.match(line.rstrip("\n"))
        if header:
            if in_section:
                flush_missing()
            in_section = header.group(1).strip() == section
            found_section = found_section or in_section
            out.append(line)
            continue
        if in_section:
            key_match = _KEY_RE.match(line)
            if key_match and key_match.group(1) in updates:
                out.append(f"{key_match.group(1)} = {updates[key_match.group(1)]}\n")
                written.add(key_match.group(1))
                continue
        out.append(line)
    if in_section:
        flush_missing()
    if not found_section:
        if out and not out[-1].endswith("\n"):
            out[-1] += "\n"
        if out and out[-1].strip():
            out.append("\n")
        out.append(f"[{section}]\n")
        out.extend(f"{key} = {value}\n" for key, value in updates.items())
    return "".join(out)


def plan_setupcfg(info: Info, path: Path) -> Plan | None:
    """Plan ``[metadata]`` updates for ``setup.cfg``."""
    original = path.read_text(encoding="utf-8")
    updates = {
        "author": info["name"],
        "author_email": info["email"],
        "url": f"https://github.com/{info['github_username']}",
    }
    return Plan(original=original, new=_update_ini_section(original, "metadata", updates))


def _offset(src: str, lineno: int, col: int) -> int:
    """Convert an AST ``(lineno, col_offset)`` pair into an absolute char offset."""
    if lineno <= 1:
        return col
    lines = src.splitlines(keepends=True)
    return sum(len(line) for line in lines[: lineno - 1]) + col


def _node_end_offset(src: str, node: ast.expr) -> int:
    """Absolute end offset of an AST expression node."""
    if node.end_lineno is None or node.end_col_offset is None:
        msg = "AST node is missing end position information"
        raise ValueError(msg)
    return _offset(src, node.end_lineno, node.end_col_offset)


def _find_setup_call(src: str) -> tuple[ast.Call | None, str | None]:

    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        return None, f"syntax error: {exc}"
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if (isinstance(func, ast.Name) and func.id == "setup") or (
                isinstance(func, ast.Attribute) and func.attr == "setup"
            ):
                return node, None
    return None, "no setup() call found"


def _guess_indent(src: str, call: ast.Call) -> str:
    """Best-effort indentation used by the first arg/keyword of ``call``."""
    if call.keywords:
        kw = call.keywords[0]
        arg = kw.arg
        if arg is None:
            return "    "
        value_start = _offset(src, kw.value.lineno, kw.value.col_offset)
        eq_pos = src.rfind("=", 0, value_start)
        if eq_pos < 0:
            return "    "
        pos = eq_pos - 1
        while pos >= 0 and src[pos] in " \t":
            pos -= 1
        arg_start = pos - len(arg) + 1
        if arg_start < 0 or src[arg_start : arg_start + len(arg)] != arg:
            return "    "
        line_start = src.rfind("\n", 0, arg_start) + 1
        indent = src[line_start:arg_start]
        return indent if not indent.strip() else "    "
    if call.args:
        first = call.args[0]
        arg_start = _offset(src, first.lineno, first.col_offset)
        line_start = src.rfind("\n", 0, arg_start) + 1
        indent = src[line_start:arg_start]
        return indent if not indent.strip() else "    "
    return "    "


def _setup_slug(src: str, call: ast.Call) -> str:

    for kw in call.keywords:
        if kw.arg == "name" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
            return kw.value.value
    return Path.cwd().name


def _apply_edits(src: str, edits: list[Edit]) -> str:
    """Apply edits from highest offset to lowest so earlier offsets stay valid."""
    for start, end, repl in sorted(edits, key=lambda edit: edit[0], reverse=True):
        src = src[:start] + repl + src[end:]
    return src


def plan_setuppy(info: Info, path: Path) -> Plan | None:
    """Plan ``setup()`` keyword updates for ``setup.py``."""

    original = path.read_text(encoding="utf-8")
    call, err = _find_setup_call(original)
    if call is None:
        print(f"Warning: {path}: {err}; skipping", file=sys.stderr)
        return None
    if any(kw.arg is None for kw in call.keywords):
        print(f"Warning: {path}: setup(**kwargs) present; skipping to avoid conflict", file=sys.stderr)
        return None

    new_values = {
        "author": info["name"],
        "author_email": info["email"],
        "url": f"https://github.com/{info['github_username']}/{_setup_slug(original, call)}",
    }
    existing: dict[str, ast.keyword] = {}
    for kw in call.keywords:
        if kw.arg is not None:
            existing[kw.arg] = kw

    edits: list[Edit] = []
    for key, value in new_values.items():
        kw = existing.get(key)
        if kw is not None:
            start = _offset(original, kw.value.lineno, kw.value.col_offset)
            edits.append((start, _node_end_offset(original, kw.value), repr(value)))

    missing = [(key, value) for key, value in new_values.items() if key not in existing]
    if missing:
        close = _node_end_offset(original, call) - 1
        if close < 0 or original[close] != ")":
            print(f"Warning: {path}: could not locate closing paren; skipping", file=sys.stderr)
            return None
        if call.lineno == call.end_lineno:
            pos = close - 1
            while pos >= 0 and original[pos] in " \t":
                pos -= 1
            if pos >= 0 and original[pos] == "(":
                sep = ""
            elif pos >= 0 and original[pos] == ",":
                sep = " "
            else:
                sep = ", "
            insert = sep + ", ".join(f"{key}={value!r}" for key, value in missing)
            edits.append((close, close, insert))
        else:
            line_start = original.rfind("\n", 0, close) + 1
            leading = original[line_start:close]
            indent = _guess_indent(original, call)
            if not leading.strip():
                pos = line_start - 1
                while pos >= 0 and original[pos] in " \t":
                    pos -= 1
                if pos >= 0 and original[pos] == "\n":
                    pos -= 1
                    while pos >= 0 and original[pos] in " \t":
                        pos -= 1
                if pos >= 0 and original[pos] not in "(,":
                    edits.append((pos + 1, pos + 1, ","))
                insert = "".join(f"{indent}{key}={value!r},\n" for key, value in missing)
                edits.append((line_start, line_start, insert))
            else:
                pos = close - 1
                while pos >= 0 and original[pos] in " \t\n\r":
                    pos -= 1
                prefix = "" if pos < 0 or original[pos] in "(," else ","
                insert = prefix + "".join(f"\n{indent}{key}={value!r}," for key, value in missing)
                edits.append((close, close, insert))
    return Plan(original=original, new=_apply_edits(original, edits))


def run_structured(args: argparse.Namespace) -> int:
    """Sub-command: format-aware edits for one project."""
    info = load_info(args.info)
    changed = 0
    for path, planner in ((args.pyproject, plan_pyproject), (args.setupcfg, plan_setupcfg)):
        if not path.exists():
            print(f"Skipping {path} (not found)", file=sys.stderr)
            continue
        plan = planner(info, path)
        if plan is not None and _emit(
            path, plan, dry_run=args.dry_run, show_diff=args.diff, check=args.check, quiet=args.quiet
        ):
            changed += 1

    if args.pyproject.exists() and not args.force_setuppy:
        print(f"Skipping {args.setuppy} (pyproject.toml present; pass --force-setuppy to override)", file=sys.stderr)
    elif not args.setuppy.exists():
        print(f"Skipping {args.setuppy} (not found)", file=sys.stderr)
    else:
        plan = plan_setuppy(info, args.setuppy)
        if plan is not None and _emit(
            args.setuppy, plan, dry_run=args.dry_run, show_diff=args.diff, check=args.check, quiet=args.quiet
        ):
            changed += 1

    suffix = " (dry-run)" if (args.dry_run or args.check) else ""
    print(f"{changed} file(s) changed{suffix}")
    return 1 if (args.check and changed) else 0


# ---------------------------------------------------------------------------
# Engine 2: regex-based tree scanner
# ---------------------------------------------------------------------------


def build_transformations(info: Info) -> dict[str, list[Transform]]:
    """Return suffix -> ordered list of regex transformations."""
    name = info["name"]
    email = info["email"]
    gh_user = info["github_username"]

    def quote_literal(value: str) -> Callable[[re.Match[str]], str]:

        def _replace(m: re.Match[str]) -> str:
            return f"{m.group(1)}{m.group(2)}{value}{m.group(2)}"

        return _replace

    def bare_value(value: str) -> Callable[[re.Match[str]], str]:

        def _replace(m: re.Match[str]) -> str:
            return f"{m.group(1)}{value}"

        return _replace

    def _gh_user(m: re.Match[str]) -> str:
        return m.group(0) if m.group(2) == gh_user else f"{m.group(1)}{gh_user}/"

    def _gh_io(m: re.Match[str]) -> str:
        return m.group(0) if m.group(1) == gh_user else f"{gh_user}.github.io"

    def _poetry_author(m: re.Match[str]) -> str:
        inner = m.group(2)
        if not inner.strip() or inner.lstrip().startswith("{"):
            return m.group(0)
        return f'{m.group(1)}"{name} <{email}>"{m.group(3)}'

    common: list[Transform] = [
        (re.compile(r"(?<!git\+)(https?://(?:www\.)?github\.com/)([A-Za-z0-9_.-]+)/"), _gh_user),
        (re.compile(r"(?<!git\+)(\bgithub\.com/)([A-Za-z0-9_.-]+)/"), _gh_user),
        (re.compile(r"\b([A-Za-z0-9_.-]+)\.github\.io\b"), _gh_io),
    ]
    py: list[Transform] = [
        (re.compile(r'(?<![.\w])(author[ \t]*=[ \t]*)(["\'])(?:[^"\'\\]|\\.)*\2'), quote_literal(name)),
        (re.compile(r'(?<![.\w])(author_email[ \t]*=[ \t]*)(["\'])(?:[^"\'\\]|\\.)*\2'), quote_literal(email)),
        (re.compile(r'(?<![.\w])(maintainer[ \t]*=[ \t]*)(["\'])(?:[^"\'\\]|\\.)*\2'), quote_literal(name)),
        (re.compile(r'(?<![.\w])(maintainer_email[ \t]*=[ \t]*)(["\'])(?:[^"\'\\]|\\.)*\2'), quote_literal(email)),
    ]
    cfg: list[Transform] = [
        (re.compile(r'(?m)^([ \t]*author[ \t]*=[ \t]*)(?![ "\']).*$'), bare_value(name)),
        (re.compile(r'(?m)^([ \t]*author_email[ \t]*=[ \t]*)(?![ "\']).*$'), bare_value(email)),
        (re.compile(r'(?m)^([ \t]*maintainer[ \t]*=[ \t]*)(?![ "\']).*$'), bare_value(name)),
        (re.compile(r'(?m)^([ \t]*maintainer_email[ \t]*=[ \t]*)(?![ "\']).*$'), bare_value(email)),
    ]
    toml: list[Transform] = [
        (re.compile(r'(?<![.\w])(author[ \t]*=[ \t]*)(["\'])(?:[^"\'\\]|\\.)*\2'), quote_literal(name)),
        (re.compile(r'(?<![.\w])(author_email[ \t]*=[ \t]*)(["\'])(?:[^"\'\\]|\\.)*\2'), quote_literal(email)),
        (
            re.compile(r'(\b(?:authors|maintainers)\s*=\s*\[\s*\{\s*name\s*=\s*)(["\'])(?:[^"\'\\]|\\.)*\2'),
            quote_literal(name),
        ),
        (
            re.compile(r'(\b(?:authors|maintainers)\s*=\s*\[\s*\{[^}]*?\bemail\s*=\s*)(["\'])(?:[^"\'\\]|\\.)*\2'),
            quote_literal(email),
        ),
        (re.compile(r"(\b(?:authors|maintainers)\s*=\s*\[)([^\]]*)(\])"), _poetry_author),
    ]
    return {".py": py + common, ".cfg": cfg + common, ".ini": cfg + common, ".toml": toml + common}


def find_target_files(root: Path, extra: Iterable[str] = ()) -> Iterator[Path]:
    """Yield all target files under ``root``, pruning ``SKIP_DIRS``."""

    wanted = TARGET_FILENAMES | frozenset(extra)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fname in sorted(filenames):
            if fname in wanted:
                yield Path(dirpath) / fname


def plan_scan_file(path: Path, transforms: Iterable[Transform]) -> Plan | None:
    """Apply ``transforms`` to ``path`` and return a plan if anything changed."""
    try:
        original = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError) as exc:
        print(f"  skipped {path}: {exc}", file=sys.stderr)
        return None
    new = original
    for pattern, repl in transforms:
        new = pattern.sub(repl, new)
    if new == original:
        return None
    return Plan(original=original, new=new)


def run_scan(args: argparse.Namespace) -> int:
    """Sub-command: regex rewrite of every target file under a project tree."""
    if not args.project_dir.is_dir():
        sys.exit(f"Not a directory: {args.project_dir}")
    info = load_info(args.info)
    table = build_transformations(info)
    changed = 0
    scanned = 0
    for path in find_target_files(args.project_dir, args.include):
        scanned += 1
        transforms = table.get(path.suffix.lower())
        if transforms is None:
            continue
        plan = plan_scan_file(path, transforms)
        if plan is not None and _emit(
            path, plan, dry_run=args.dry_run, show_diff=args.diff, check=args.check, quiet=args.quiet
        ):
            changed += 1
    print()
    suffix = " (dry-run)" if args.dry_run else ""
    print(f"Scanned {scanned} file(s), {changed} changed{suffix}")
    return 1 if (args.check and changed) else 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

_DESCRIPTION: str = (__doc__ or "Inject personal metadata into project files.").strip().splitlines()[0]


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the ``myinfo`` CLI."""

    parser = argparse.ArgumentParser(prog="myinfo", description=_DESCRIPTION)
    parser.add_argument("-v", "--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-i", "--info", type=Path, default=INFO_PATH, help=f"Path to info file (default: {INFO_PATH})")
    common.add_argument("-d", "--dry-run", action="store_true", help="Do not write any files, just report")
    common.add_argument("-D", "--diff", action="store_true", help="Print a unified diff of every change")
    common.add_argument(
        "-c", "--check", action="store_true", help="Exit 1 if any file would change (implies --dry-run)"
    )
    common.add_argument("-q", "--quiet", action="store_true", help="Suppress per-file status lines")

    structured = sub.add_parser("structured", parents=[common], help="Format-aware edits in a single project")
    structured.add_argument("-p", "--pyproject", type=Path, default=DEFAULT_PYPROJECT, help="Path to pyproject.toml")
    structured.add_argument("-s", "--setupcfg", type=Path, default=DEFAULT_SETUPCFG, help="Path to setup.cfg")
    structured.add_argument("-S", "--setuppy", type=Path, default=DEFAULT_SETUPPY, help="Path to setup.py")
    structured.add_argument(
        "-f", "--force-setuppy", action="store_true", help="Inject into setup.py even when pyproject.toml exists"
    )
    structured.set_defaults(func=run_structured)

    scan = sub.add_parser("scan", parents=[common], help="Regex-based rewrite of a project tree")
    scan.add_argument("project_dir", type=Path, help="Project directory to update")
    scan.add_argument(
        "-I", "--include", action="append", default=[], metavar="NAME", help="Extra filename to scan (repeatable)"
    )
    scan.set_defaults(func=run_scan)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
