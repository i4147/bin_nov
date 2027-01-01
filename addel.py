#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement addel.py, a Termux CLI that reports the files added or removed in every commit of a git repository, exploding renames into a removal plus an addition, optionally cross-checking history against the working tree, and rendering a colorized text ledger plus optional JSON, CSV, and Markdown reports.

## Goal

Given any path inside a git repository and a revision or range (default HEAD), produce a per-commit ledger of added and removed paths (modified files are deliberately ignored). Two collection modes: diff-tree (one batched git log call, fast) and walk (checkout each commit into a temporary git worktree and diff directory snapshots, paranoid). Exit codes: 0 success, 1 git failure during collection, 2 no repository found, 3 git executable missing.

## Interface

Public API:

- `RepoError(RuntimeError)` — all git/discovery failures.
- `painter(enabled: bool) -> Callable[..., str]`: returns paint(text, *styles) that wraps text in the ANSI codes of STYLES (bold, dim, green, red, amber, teal) plus a reset suffix; returns text unchanged when disabled or no styles given.
- `discover_repo(start: Path) -> tuple[Path, Path]`: expanduser then resolve (fall back to absolute on OSError); walk start and every parent looking for a ".git" entry that is a directory or a file (worktree/gitfile); returns (repo root, .git path); raises RepoError "no git repository found at or above {start}".
- `git(repo: Path, *args: str) -> str`: run `git -C repo args` capturing output with UTF-8 text and errors replaced; RepoError on spawn failure ("could not execute git: ...") or nonzero exit ("git {args} failed ({rc}): {stderr}") .
- Dataclasses: `Commit` (frozen, slots; fields sha, short, author, date, parents: tuple[str, ...], subject; properties is_merge = len(parents) > 1, is_root = not parents; method when() -> date parsed from ISO format re-rendered as "%Y-%m-%d %H:%M", or the raw string on ValueError); `Change` (frozen, slots; status, path; property added = status == "A"); `CommitEntry` (slots; commit, added: list[str], removed: list[str]; property quiet = both lists empty; to_dict() with keys sha, short, date, author, subject, is_merge, is_root, added, removed); `Verification` (slots; tracked_now: int, ghosts: list[str], missing: list[str]; to_dict() -> files_on_disk, ghosts, missing); `Summary` (slots; commits, active_commits, merges, added, removed, unique_added, unique_removed, span: tuple[str, str], hot_directories and churn as (name, count) lists; property net = added - removed).
- `parse_commit_header(record: str) -> Commit`: split a log record on the ASCII unit-separator control character (byte 0x1F), maxsplit 5, into sha, short, author, date, parents (whitespace-split), subject.
- `list_commits(repo: Path, revision: str, first_parent: bool = False) -> list[Commit]`: git log --reverse --date-order with a unit-separator-joined format of hash, short hash, author name, author ISO date, parent hashes, subject; optional --first-parent; lines without the separator ignored.
- `parse_name_status(tokens: Sequence[str]) -> list[Change]`: parse git -z name-status tokens: a rename/copy token consumes itself plus old and new paths and yields Change("D", old) then Change("A", new); a plain A/D token consumes itself plus one path; anything else is skipped.
- `collect_ledger(repo, revision="HEAD", *, keep_renames=False, diff_merges=True, first_parent=False) -> list[CommitEntry]` (see Behavior).
- `snapshot_tree(root: Path, skip: Iterable[str] = SKIP_DIRS) -> set[str]`: set of posix-style relative paths of all files and symlinks under root, excluding any path whose parent components intersect skip.
- `drop_worktree(repo: Path, tree: Path) -> None`: `git worktree remove --force`; on failure rmtree the tree ignoring errors and `git worktree prune` (suppressing RepoError); no-op when the tree does not exist.
- `walk_ledger(repo, commits, *, log=no-op) -> list[CommitEntry]` (see Behavior).
- `verify_against_disk(repo: Path, entries) -> Verification` (see Behavior).
- `directory_of(path: str, depth: int = 2) -> str`: "(root)" for a bare filename; otherwise the first `depth` path components joined with slashes, or all components but the last when the path is shallower than depth.
- `summarize(entries, top: int = 8) -> Summary`: totals; hot_directories = Counter of directory_of over every added and removed path, most_common(top); churn = Counter over added plus removed paths, most_common(top); span = (when of first, when of last entry having a date), or ("-", "-").
- `render_text(repo, revision, mode, entries, summary, verification, *, max_files: int = 25, paint) -> str`: the console report (see Behavior).
- `write_json(path: Path, payload: dict) -> None`: mkdir parents; atomic_write of json.dumps(payload, indent=2, ensure_ascii=False) plus a trailing newline.
- `write_csv(path: Path, entries) -> None`: CSV with header sha, short, date, author, subject, status, path and one row per added/removed path.
- `write_markdown(path, repo, revision, entries, summary) -> None`: title "Added & removed files"; a line quoting repo and revision with commit count and plus/minus totals and net; a right-aligned pipe table (#, commit, date, author, subject with pipe characters escaped, +, -) over all entries; a "Per-commit detail" section of HTML details blocks per non-quiet commit listing "- `+` path" and "- `-` path" lines; written atomically with a trailing newline.
- `parse_args(argv=None) -> argparse.Namespace`, `main(argv=None) -> int`.

CLI contract (prog "addel.py", RawDescriptionHelpFormatter, epilog with usage examples): positional `repo` nargs="?" type=Path default Path.cwd(); `-r/--revision` default "HEAD"; `-m/--mode` choices diff-tree, walk, default diff-tree; `-f/--first-parent` store_true (follow only first parent of merges); `-n/--no-diff-merges` store_true (report no changes for merges); `-k/--keep-renames` store_true (git rename detection, still exploded); `-N/--no-verify` store_true (skip working-tree cross-check); `-j/--json FILE`, `-c/--csv FILE`, `-M/--md FILE` (type Path); `-a/--max-files` int default 25 (paths shown per commit); `-t/--top` int default 8 (table rows); `-o/--no-color` store_true (never emit ANSI); `-q/--quiet` store_true (no stderr progress).

## Behavior & Invariants

External dependency `dh` (device-side helper library): import `SKIP_DIRS` (an iterable of directory names treated as never-tracked, used as the default snapshot skip list) and `atomic_write(path, text, encoding=...)` which writes via a temporary file and atomic rename. Stdlib walk: the module also carries its own scandir-based rglob that never follows symlinks and skips heavy directories; snapshot_tree relies on it.

diff-tree mode (collect_ledger): one `git log --reverse --date-order -z --root --format=... --name-status --diff-filter=AD` call with --find-renames or --no-renames, --first-parent when requested, and --diff-merges=first-parent unless suppressed. If git rejects the --diff-merges flag and merges were not suppressed, print a two-line "note:" explanation to stderr and retry without it; otherwise propagate RepoError. The -z token stream splits on NUL: tokens containing the unit separator begin a new CommitEntry (flushing the previous one); other tokens accumulate as pending name-status tokens which are parsed and appended to the current entry's added (status A) or removed (anything else) lists in arrival order.

walk mode: commits are listed first, then each commit is materialized via `git worktree add --detach --force` into sandbox/tree under a fresh mkdtemp prefix "addel-walk-"; the previous worktree is dropped before each add; the entry's added/removed lists are the sorted set differences between consecutive snapshots (first commit diffs against an empty set); progress lines "[i/total] {short} +{a} -{r}" go to the log callback; the worktree and sandbox are always cleaned up, even on failure.

Verification: last_event maps each path to its most recent status across all entries in order (later commits override earlier ones); expected paths are those last added; ghosts are on-disk paths whose last event was a removal; missing are expected paths absent from disk; tracked_now is the on-disk file count. Verification runs only when there are entries and --no-verify was not given; an OSError during snapshotting logs a note and leaves verification unset.

Console report (render_text): a header (title, repository, revision with mode, span, rule line), then per commit a rule with "i/total", the short hash, formatted date, author, merge/root flags, quoted subject; quiet commits print "no files added or removed"; otherwise up to max_files paths prefixed "+ " (added, green) and "- " (removed, red), then a "… {n} more path(s) — raise --max-files" line when truncated, and a "+a / -r" tally. A summary block shows commits scanned (with activity and merge counts), files added/removed with distinct-path counts, and net with an explicit sign; optional bar charts for hottest directories (bars scaled to the peak, up to 28 characters) and most churned paths; a working-tree cross-check block listing up to six missing and ghost paths with an ellipsis, or "history and disk agree" when clean. An empty entry list prints "no commits matched that revision".

main flow: color is enabled only when not --no-color, the NO_COLOR environment variable is unset, and stdout is a TTY; on Windows enable ANSI via a harmless os.system call. Progress logs go to stderr unless --quiet. Order: check git on PATH (exit 3), discover the repo (exit 2 on failure), log repo/.git/range lines, collect (exit 1 on RepoError), summarize, verify, print the rendered report, then write JSON (payload: repository, revision, mode, generated_at UTC ISO timestamp, summary dict including net and span as a list, verification dict or null, and a commits array of entry dicts), CSV, and Markdown as requested, logging "wrote  {file}" after each. Return 0.

## Constraints

Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`. Stdlib: argparse, collections.Counter, contextlib, csv, dataclasses, datetime, fnmatch, json, os, pathlib, shutil, subprocess, sys, tempfile, typing. External: `dh` (only SKIP_DIRS and atomic_write as described); the git binary. Keep the -z streaming parse, the temp-worktree lifecycle with guaranteed cleanup, and atomic writes for report files. Diff filter is fixed to additions and deletions only.
"""

from __future__ import annotations
import argparse
from collections import Counter
import contextlib
import csv
from dataclasses import dataclass, field
from datetime import datetime, timezone
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Callable, Iterable, Optional, Sequence

from dh import SKIP_DIRS, atomic_write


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


UNIT_SEP: str = "\x1f"
DIFF_FILTER: str = "AD"
RESET: str = "\033[0m"
STYLES: dict[str, str] = {
    "bold": "\033[1m",
    "dim": "\033[2m",
    "green": "\033[32m",
    "red": "\033[31m",
    "amber": "\033[33m",
    "teal": "\033[36m",
}
EXAMPLES: str = """
examples:
  python addel.py                              ledger for the repo you are in
  python addel.py ~/code/api --json out.json   one machine readable report
  python addel.py --mode walk --md NOTES.md    audit by re-snapshotting trees
  python addel.py "main~25..main" --top 5      a slice of history
"""


class RepoError(RuntimeError):
    pass


def painter(enabled: bool) -> Callable[..., str]:

    def paint(text: str, *styles: str) -> str:
        if not enabled or not styles:
            return text
        return "".join(STYLES[s] for s in styles if s in STYLES) + text + RESET

    return paint


def discover_repo(start: Path) -> tuple[Path, Path]:

    start = Path(start).expanduser()
    try:
        start = start.resolve()
    except OSError:
        start = start.absolute()

    for directory in (start, *start.parents):
        git_entry = directory / ".git"
        if git_entry.is_dir() or git_entry.is_file():
            return directory, git_entry
    msg = f"no git repository found at or above {start}"
    raise RepoError(msg)


def git(repo: Path, *args: str) -> str:

    command = ["git", "-C", str(repo), *args]
    try:
        proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError as exc:
        msg = f"could not execute git: {exc}"
        raise RepoError(msg) from exc
    if proc.returncode != 0:
        msg = f"git {' '.join(args)} failed ({proc.returncode}): {(proc.stderr or '').strip()}"
        raise RepoError(msg)
    return proc.stdout


@dataclass(frozen=True, slots=True)
class Commit:
    sha: str
    short: str
    author: str
    date: str
    parents: tuple[str, ...]
    subject: str

    @property
    def is_merge(self) -> bool:
        return len(self.parents) > 1

    @property
    def is_root(self) -> bool:
        return not self.parents

    def when(self) -> str:

        try:
            return datetime.fromisoformat(self.date).strftime("%Y-%m-%d %H:%M")
        except ValueError:
            return self.date


LOG_FORMAT = UNIT_SEP.join(["%H", "%h", "%an", "%aI", "%P", "%s"])


def parse_commit_header(record: str) -> Commit:
    sha, short, author, date, parents, subject = record.split(UNIT_SEP, 5)
    return Commit(sha, short, author, date, tuple(parents.split()), subject)


def list_commits(repo: Path, revision: str, first_parent: bool = False) -> list[Commit]:
    args = ["log", "--reverse", "--date-order", f"--format={LOG_FORMAT}"]
    if first_parent:
        args.append("--first-parent")
    args.append(revision)
    return [parse_commit_header(line) for line in git(repo, *args).splitlines() if UNIT_SEP in line]


@dataclass(frozen=True, slots=True)
class Change:
    status: str
    path: str

    @property
    def added(self) -> bool:
        return self.status == "A"


@dataclass(slots=True)
class CommitEntry:
    commit: Commit
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)

    @property
    def quiet(self) -> bool:
        return not self.added and not self.removed

    def to_dict(self) -> dict[str, object]:
        c = self.commit
        return {
            "sha": c.sha,
            "short": c.short,
            "date": c.date,
            "author": c.author,
            "subject": c.subject,
            "is_merge": c.is_merge,
            "is_root": c.is_root,
            "added": self.added,
            "removed": self.removed,
        }


def parse_name_status(tokens: Sequence[str]) -> list[Change]:
    changes: list[Change] = []
    index = 0
    total = len(tokens)
    while index < total:
        token = tokens[index]
        letter = token[:1]
        if letter in ("R", "C") and index + 2 < total:
            changes.append(Change("D", tokens[index + 1]))
            changes.append(Change("A", tokens[index + 2]))
            index += 3
        elif letter in ("A", "D") and index + 1 < total:
            changes.append(Change(letter, tokens[index + 1]))
            index += 2
        else:
            index += 1
    return changes


def collect_ledger(
    repo: Path,
    revision: str = "HEAD",
    *,
    keep_renames: bool = False,
    diff_merges: bool = True,
    first_parent: bool = False,
) -> list[CommitEntry]:

    base = [
        "log",
        "--reverse",
        "--date-order",
        "-z",
        "--root",
        f"--format={LOG_FORMAT}",
        "--name-status",
        f"--diff-filter={DIFF_FILTER}",
        "--find-renames" if keep_renames else "--no-renames",
    ]
    if first_parent:
        base.append("--first-parent")

    def run(extra: Sequence[str]) -> str:
        return git(repo, *base, *extra, revision)

    try:
        raw = run(["--diff-merges=first-parent"] if diff_merges else [])
    except RepoError as exc:
        if not diff_merges:
            raise
        sys.stderr.write(f"note: {exc}\nnote: retrying without --diff-merges\n")
        raw = run([])

    entries: list[CommitEntry] = []
    current: Optional[CommitEntry] = None
    pending: list[str] = []

    def flush() -> None:
        if current is not None and pending:
            for change in parse_name_status(pending):
                (current.added if change.added else current.removed).append(change.path)
        pending.clear()

    for token in (t for t in raw.split("\0") if t):
        if UNIT_SEP in token:
            flush()
            current = CommitEntry(parse_commit_header(token))
            entries.append(current)
        else:
            pending.append(token)
    flush()
    return entries


def snapshot_tree(root: Path, skip: Iterable[str] = SKIP_DIRS) -> set[str]:

    skip = set(skip)
    found: set[str] = set()
    root = Path(root)
    for path in rglob(root, "*"):
        relative = path.relative_to(root)
        if skip.intersection(relative.parts[:-1]):
            continue
        try:
            if path.is_symlink() or path.is_file():
                found.add(relative.as_posix())
        except OSError:
            continue
    return found


def drop_worktree(repo: Path, tree: Path) -> None:

    if not tree.exists():
        return
    try:
        git(repo, "worktree", "remove", "--force", str(tree))
    except RepoError:
        shutil.rmtree(tree, ignore_errors=True)
        with contextlib.suppress(RepoError):
            git(repo, "worktree", "prune")


def walk_ledger(
    repo: Path, commits: Sequence[Commit], *, log: Callable[[str], None] = lambda _message: None
) -> list[CommitEntry]:

    sandbox = Path(tempfile.mkdtemp(prefix="addel-walk-"))
    tree = sandbox / "tree"
    entries: list[CommitEntry] = []
    previous: set[str] = set()
    total = len(commits)
    try:
        for number, commit in enumerate(commits, start=1):
            drop_worktree(repo, tree)
            git(repo, "worktree", "add", "--detach", "--force", str(tree), commit.sha)
            current = snapshot_tree(tree)
            entries.append(
                CommitEntry(commit, sorted(current.difference(previous)), sorted(previous.difference(current)))
            )
            previous = current
            log(f"  [{number}/{total}] {commit.short} +{len(entries[-1].added)} -{len(entries[-1].removed)}")
    finally:
        drop_worktree(repo, tree)
        shutil.rmtree(sandbox, ignore_errors=True)
    return entries


@dataclass(slots=True)
class Verification:
    tracked_now: int
    ghosts: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {"files_on_disk": self.tracked_now, "ghosts": self.ghosts, "missing": self.missing}


def verify_against_disk(repo: Path, entries: Sequence[CommitEntry]) -> Verification:
    on_disk = snapshot_tree(repo)
    last_event: dict[str, str] = {}
    for entry in entries:
        for path in entry.added:
            last_event[path] = "A"
        for path in entry.removed:
            last_event[path] = "D"

    expected = {p for p, status in last_event.items() if status == "A"}
    ghosts = sorted(p for p in on_disk if last_event.get(p) == "D")
    missing = sorted(expected.difference(on_disk))
    return Verification(len(on_disk), ghosts, missing)


def directory_of(path: str, depth: int = 2) -> str:

    parts = Path(path).parts
    if len(parts) == 1:
        return "(root)"
    return "/".join(parts[:depth]) if len(parts) > depth else "/".join(parts[:-1])


@dataclass(slots=True)
class Summary:
    commits: int
    active_commits: int
    merges: int
    added: int
    removed: int
    unique_added: int
    unique_removed: int
    span: tuple[str, str]
    hot_directories: list[tuple[str, int]]
    churn: list[tuple[str, int]]

    @property
    def net(self) -> int:
        return self.added - self.removed


def summarize(entries: Sequence[CommitEntry], top: int = 8) -> Summary:

    added_paths = [p for e in entries for p in e.added]
    removed_paths = [p for e in entries for p in e.removed]

    directories: Counter = Counter()
    for path in added_paths + removed_paths:
        directories[directory_of(path)] += 1

    churn: Counter = Counter(added_paths)
    churn.update(removed_paths)

    dated = [e for e in entries if e.commit.date]
    span = (dated[0].commit.when(), dated[-1].commit.when()) if dated else ("-", "-")
    return Summary(
        commits=len(entries),
        active_commits=sum(1 for e in entries if not e.quiet),
        merges=sum(1 for e in entries if e.commit.is_merge),
        added=len(added_paths),
        removed=len(removed_paths),
        unique_added=len(set(added_paths)),
        unique_removed=len(set(removed_paths)),
        span=span,
        hot_directories=directories.most_common(top),
        churn=churn.most_common(top),
    )


def render_text(
    repo: Path,
    revision: str,
    mode: str,
    entries: Sequence[CommitEntry],
    summary: Summary,
    verification: Optional[Verification],
    *,
    max_files: int = 25,
    paint: Callable[..., str],
) -> str:
    out: list[str] = []
    width = 74
    out.append(paint("addel", "bold", "teal") + paint(" · ledger of added & removed files", "dim"))
    out.append(paint("repository ", "dim") + str(repo))
    out.append(paint("revision   ", "dim") + f"{revision}  ({mode} mode)")
    out.append(paint("span       ", "dim") + f"{summary.span[0]} → {summary.span[1]}")
    out.append(paint("─" * width, "dim"))

    if not entries:
        out.append(paint("no commits matched that revision", "amber"))
        return "\n".join(out)

    for number, entry in enumerate(entries, start=1):
        commit = entry.commit
        head = f"{number}/{summary.commits} "
        out.append("")
        out.append(paint("─" * 3 + " " + head, "dim") + paint("─" * max(0, width - len(head) - 3), "dim"))
        flags = " merge" if commit.is_merge else (" root" if commit.is_root else "")
        out.append(
            paint(commit.short, "bold", "amber")
            + "  "
            + paint(commit.when(), "dim")
            + "  "
            + commit.author
            + paint(flags, "dim")
        )
        out.append("  " + paint(f'"{commit.subject}"', "dim"))
        if entry.quiet:
            out.append("  " + paint("no files added or removed", "dim"))
            continue

        shown = 0
        for path in entry.added:
            if shown >= max_files:
                break
            out.append("  " + paint("+ ", "green") + path)
            shown += 1
        for path in entry.removed:
            if shown >= max_files:
                break
            out.append("  " + paint("- ", "red") + path)
            shown += 1
        hidden = len(entry.added) + len(entry.removed) - shown
        if hidden > 0:
            out.append("  " + paint(f"… {hidden} more path(s) — raise --max-files", "dim"))
        out.append(
            "  " + paint(f"+{len(entry.added)}", "green") + paint(" / ", "dim") + paint(f"-{len(entry.removed)}", "red")
        )

    out.append("")
    out.append(paint("═" * width, "dim"))
    out.append(paint("summary", "bold", "teal"))
    rows = [
        ("commits scanned", f"{summary.commits}  ({summary.active_commits} with activity, {summary.merges} merges)"),
        ("files added", f"{summary.added}  ({summary.unique_added} distinct paths)"),
        ("files removed", f"{summary.removed}  ({summary.unique_removed} distinct paths)"),
        ("net", f"{summary.net:+d}"),
    ]
    label_width = max(len(label) for label, _ in rows)
    for label, value in rows:
        out.append("  " + paint(label.ljust(label_width), "dim") + "  " + value)

    if summary.hot_directories:
        out.append("")
        out.append("  " + paint("hottest directories", "dim"))
        peak = summary.hot_directories[0][1] or 1
        for name, count in summary.hot_directories:
            bar = "█" * max(1, round(count / peak * 28))
            out.append("    " + name.ljust(28)[:28] + paint(bar, "teal") + paint(f" {count}", "dim"))

    if summary.churn:
        out.append("")
        out.append("  " + paint("most churned paths", "dim"))
        for name, count in summary.churn:
            out.append("    " + paint(f"{count:>3}", "amber") + "  " + name)

    if verification is not None:
        out.append("")
        out.append(
            "  "
            + paint("working tree cross-check", "dim")
            + paint(f"  ({verification.tracked_now} files on disk)", "dim")
        )
        if verification.missing:
            out.append(
                "    "
                + paint("missing", "red")
                + ": "
                + ", ".join(verification.missing[:6])
                + (" …" if len(verification.missing) > 6 else "")
            )
        if verification.ghosts:
            out.append(
                "    "
                + paint("ghosts", "amber")
                + ": "
                + ", ".join(verification.ghosts[:6])
                + (" …" if len(verification.ghosts) > 6 else "")
            )
        if not verification.missing and not verification.ghosts:
            out.append("    " + paint("history and disk agree", "green"))

    return "\n".join(out)


def write_json(path: Path, payload: dict[str, object]) -> None:

    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_csv(path: Path, entries: Sequence[CommitEntry]) -> None:

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["sha", "short", "date", "author", "subject", "status", "path"])
        for entry in entries:
            for status, paths in (("added", entry.added), ("removed", entry.removed)):
                for item in paths:
                    writer.writerow([
                        entry.commit.sha,
                        entry.commit.short,
                        entry.commit.date,
                        entry.commit.author,
                        entry.commit.subject,
                        status,
                        item,
                    ])


def write_markdown(path: Path, repo: Path, revision: str, entries: Sequence[CommitEntry], summary: Summary) -> None:

    path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = [
        "# Added & removed files",
        "",
        (
            f"`{repo}` @ `{revision}` — {summary.commits} commits, "
            f"**+{summary.added}** / **-{summary.removed}** (net {summary.net:+d})."
        ),
        "",
        "| # | commit | date | author | subject | + | - |",
        "|--:|--------|------|--------|---------|--:|--:|",
    ]
    for number, entry in enumerate(entries, start=1):
        commit = entry.commit
        subject = commit.subject.replace("|", "\\|") or "(no subject)"
        lines.append(
            f"| {number} | `{commit.short}` | {commit.when()} | {commit.author} "
            f"| {subject} | {len(entry.added)} | {len(entry.removed)} |"
        )
    lines.append("")
    lines.append("## Per-commit detail")
    for entry in entries:
        if entry.quiet:
            continue
        commit = entry.commit
        lines.append("")
        lines.append(
            f"<details><summary><code>{commit.short}</code> "
            f"+{len(entry.added)} -{len(entry.removed)} — {commit.subject}</summary>"
        )
        lines.append("")
        for path_item in entry.added:
            lines.append(f"- `+` {path_item}")
        for path_item in entry.removed:
            lines.append(f"- `-` {path_item}")
        lines.append("")
        lines.append("</details>")
    atomic_write(path, "\n".join(lines) + "\n", encoding="utf-8")


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:

    parser = argparse.ArgumentParser(
        prog="addel.py",
        description="Report the files added or removed in every commit of a git "
        "repository. Modified files are ignored on purpose.",
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "repo", nargs="?", type=Path, default=Path.cwd(), help="any path inside the repository (default: cwd)"
    )
    parser.add_argument("-r", "--revision", default="HEAD", help="revision or range to walk (default: HEAD)")
    parser.add_argument(
        "-m",
        "--mode",
        choices=("diff-tree", "walk"),
        default="diff-tree",
        help="diff-tree: one batched git call (fast); walk: check out each commit and rglob it (paranoid)",
    )
    parser.add_argument(
        "-f", "--first-parent", action="store_true", help="follow only the first parent of merge commits"
    )
    parser.add_argument(
        "-n", "--no-diff-merges", action="store_true", help="report no changes for merge commits at all"
    )
    parser.add_argument(
        "-k",
        "--keep-renames",
        action="store_true",
        help="let git detect renames (they are still exploded into a removal plus an addition)",
    )
    parser.add_argument(
        "-N", "--no-verify", action="store_true", help="skip the pathlib cross-check against the working tree"
    )
    parser.add_argument("-j", "--json", type=Path, metavar="FILE", help="write a JSON report")
    parser.add_argument("-c", "--csv", type=Path, metavar="FILE", help="write a CSV report")
    parser.add_argument("-M", "--md", type=Path, metavar="FILE", help="write a Markdown report")
    parser.add_argument(
        "-a",
        "--max-files",
        type=int,
        default=25,
        metavar="N",
        help="paths printed per commit in the console ledger (default: 25)",
    )
    parser.add_argument(
        "-t", "--top", type=int, default=8, metavar="N", help="rows in the hot-directory and churn tables (default: 8)"
    )
    parser.add_argument("-o", "--no-color", action="store_true", help="never emit ANSI escapes")
    parser.add_argument("-q", "--quiet", action="store_true", help="no progress on stderr")
    return parser.parse_args(list(sys.argv[1:] if argv is None else argv))


def main(argv: Optional[Sequence[str]] = None) -> int:

    args = parse_args(argv)

    if os.name == "nt":
        os.system("")
    use_color = not args.no_color and os.environ.get("NO_COLOR") is None and sys.stdout.isatty()
    paint = painter(use_color)
    log: Callable[[str], None] = (lambda _m: None) if args.quiet else (lambda m: print(m, file=sys.stderr))

    if shutil.which("git") is None:
        print("error: the `git` executable was not found on PATH", file=sys.stderr)
        return 3

    try:
        repo, git_entry = discover_repo(args.repo)
    except RepoError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    log(f"repo   {repo}")
    log(f".git   {git_entry} ({'directory' if git_entry.is_dir() else 'gitfile'})")
    log(f"range  {args.revision} · mode {args.mode}")

    try:
        if args.mode == "walk":
            commits = list_commits(repo, args.revision, args.first_parent)
            log(f"walk   snapshotting {len(commits)} commit tree(s) with Path.rglob()")
            entries = walk_ledger(repo, commits, log=log)
        else:
            entries = collect_ledger(
                repo,
                args.revision,
                keep_renames=args.keep_renames,
                diff_merges=not args.no_diff_merges,
                first_parent=args.first_parent,
            )
    except RepoError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if not entries:
        log("nothing to report for that revision")

    summary = summarize(entries, top=args.top)
    verification = None
    if entries and not args.no_verify:
        try:
            verification = verify_against_disk(repo, entries)
        except OSError as exc:
            log(f"note: could not snapshot the working tree ({exc})")

    print(
        render_text(
            repo, args.revision, args.mode, entries, summary, verification, max_files=args.max_files, paint=paint
        )
    )

    generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if args.json:
        write_json(
            args.json,
            {
                "repository": str(repo),
                "revision": args.revision,
                "mode": args.mode,
                "generated_at": generated,
                "summary": {
                    "commits": summary.commits,
                    "active_commits": summary.active_commits,
                    "merges": summary.merges,
                    "added": summary.added,
                    "removed": summary.removed,
                    "unique_added": summary.unique_added,
                    "unique_removed": summary.unique_removed,
                    "net": summary.net,
                    "span": list(summary.span),
                    "hot_directories": [list(x) for x in summary.hot_directories],
                    "churn": [list(x) for x in summary.churn],
                },
                "verification": verification.to_dict() if verification else None,
                "commits": [entry.to_dict() for entry in entries],
            },
        )
        log(f"wrote  {args.json}")
    if args.csv:
        write_csv(args.csv, entries)
        log(f"wrote  {args.csv}")
    if args.md:
        write_markdown(args.md, repo, args.revision, entries, summary)
        log(f"wrote  {args.md}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
