#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Git history reporter CLI that prints, for every commit of a repository, the files it added or removed, selectable across four interchangeable backends (subprocess, GitPython, pygit2, dulwich).

## Goal
Given a repository path, walk the whole history (newest first) and print each commit with its author and the paths it added or removed. The same report stream must be producible through whichever Git access library is installed; plain subprocess git is always available and is the default. Termux CLI tool, run as python gitreportx.py or an installed command.

## Interface
Data model (frozen dataclasses with slots):
- FileChange(path: str, status: "A" or "D") - the public per-path change type (declared API even though the backends aggregate into lists; keep it).
- CommitReport(sha: str, short_sha: str, summary: str, author: str, added: tuple[str, ...], removed: tuple[str, ...]); added/removed always sorted alphabetically.
- GitBackend: typing.Protocol with a single method iter_commits(self) -> Iterator[CommitReport].
Backends - each constructor takes repo: Path and raises RuntimeError("{library} is not installed") when its library is unavailable:
- SubprocessBackend: runs git with cwd set to the resolved repo, check=True, text mode.
- GitPythonBackend: git.Repo; root commits (no parents) list every blob via tree.traverse(); other commits diff against parents[0] keeping change_type A/D; commit.summary may be bytes and must be decoded utf-8 with replacement.
- Pygit2Backend: pygit2.Repository; walk the head target sorted by time plus topological; root commits collect blobs recursively; other commits use repo.diff(parent, commit) deltas (GIT_DELTA_ADDED / GIT_DELTA_DELETED); helper _collect_blobs(entry, prefix, out) skips entries whose name is None and recurses into trees.
- DulwichBackend: dulwich.repo.Repo; get_walker(include=[head]); root commits walk the tree recursively via _walk_tree(tree, prefix bytes, out), distinguishing directories by mode bits (directory when mode masked with 0o170000 equals 0o040000); other commits use dulwich porcelain diff_tree changes of type "add"/"delete"; byte fields decoded utf-8 with replacement, ids ascii.
- create_backend(name, repo) -> GitBackend: dispatch on subprocess/gitpython/pygit2/dulwich; unknown name raises ValueError.
- Module setup: import git (as gitpython), pygit2, and dulwich (porcelain plus Repo) each inside its own try/except ImportError block setting HAS_GITPYTHON / HAS_PYGIT2 / HAS_DULWICH; BackendName = Literal of the four names; AVAILABLE_BACKENDS (list) starts ["subprocess"] and appends each available library name in that order.
- parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace; main(argv=None) -> int; entry raise SystemExit(main()).
CLI (description "Report files added or removed in every commit of a Git repository.", RawDescriptionHelpFormatter, epilog = module docstring): positional repo (type=Path, nargs "?", default Path(), meaning current directory); -b/--backend choices=AVAILABLE_BACKENDS default "subprocess"; -o/--only-with-changes store_true; -m/--max-commits type=int default None metavar N.

## Behavior & Invariants
- Repository check: resolve repo; if neither repo/.git nor repo/HEAD exists (bare repos allowed), print "error: {repo} does not look like a Git repository" to stderr and return 1.
- Backend creation failures of any kind print "error: failed to initialise backend '{name}': {exc}" and return 1.
- Header: "Repository : {repo}", "Backend    : {name}", then a line of 72 dashes.
- Subprocess change extraction: git log --pretty=format:%H for the sha list; per sha metadata from log -1 --pretty=format:%h%n%s%n%an <%ae> (three lines: short sha, subject, author with email); changes from diff-tree --no-commit-id --name-status -r --diff-filter=AD -z sha, falling back to show --pretty=format: --name-status --diff-filter=AD -z sha when diff-tree raises CalledProcessError; the output is NUL-separated status/path pairs consumed two at a time; a status starting with A means added, D means removed.
- Printing per commit: "commit {short_sha}  {summary}", "Author: {author}", then "  Added:" with "    + {path}" lines and/or "  Removed:" with "    - {path}" lines; commits with neither print "  (no files added or removed)"; a blank line follows every commit.
- --only-with-changes skips commits whose added and removed are both empty BEFORE counting; --max-commits N stops the loop after N printed commits (the generator is lazy and the counter is the stop condition).
- Footer: "Processed {count} commit(s)."; return 0.

## Constraints
Stdlib: argparse, dataclasses, pathlib, subprocess, sys, typing (Protocol, Literal, cast, Any). Third-party git (GitPython), pygit2 and dulwich are OPTIONAL dependencies - each import must be guarded and the corresponding backend simply absent from AVAILABLE_BACKENDS when missing; use only the calls listed above. Keep the Protocol/backend layering: one class per library, identical CommitReport output regardless of backend. Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required; main guarded.
"""

from __future__ import annotations
import argparse
from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys
from typing import TYPE_CHECKING, Any, Iterator, Literal, Protocol, Sequence, cast


try:
    import git as gitpython

    HAS_GITPYTHON = True
except ImportError:
    HAS_GITPYTHON = False
try:
    import pygit2

    HAS_PYGIT2 = True
except ImportError:
    HAS_PYGIT2 = False
try:
    from dulwich import porcelain as dulwich_porcelain
    from dulwich.repo import Repo as DulwichRepo

    HAS_DULWICH = True
except ImportError:
    HAS_DULWICH = False
BackendName = Literal["subprocess", "gitpython", "pygit2", "dulwich"]
AVAILABLE_BACKENDS: list[BackendName] = ["subprocess"]
if HAS_GITPYTHON:
    AVAILABLE_BACKENDS.append("gitpython")
if HAS_PYGIT2:
    AVAILABLE_BACKENDS.append("pygit2")
if HAS_DULWICH:
    AVAILABLE_BACKENDS.append("dulwich")


@dataclass(frozen=True, slots=True)
class FileChange:
    path: str
    status: Literal["A", "D"]


@dataclass(frozen=True, slots=True)
class CommitReport:
    sha: str
    short_sha: str
    summary: str
    author: str
    added: tuple[str, ...]
    removed: tuple[str, ...]


class GitBackend(Protocol):
    def iter_commits(self) -> Iterator[CommitReport]: ...


class SubprocessBackend:
    def __init__(self, repo: Path) -> None:
        self._repo = repo.resolve()

    def _run(self, *args: str) -> str:

        result = subprocess.run(["git", *args], cwd=self._repo, capture_output=True, text=True, check=True)
        return result.stdout

    def iter_commits(self) -> Iterator[CommitReport]:

        log = self._run("log", "--pretty=format:%H")
        shas = [line.strip() for line in log.splitlines() if line.strip()]
        for sha in shas:
            meta = self._run("log", "-1", "--pretty=format:%h%n%s%n%an <%ae>", sha).splitlines()
            short_sha = meta[0] if meta else sha[:7]
            summary = meta[1] if len(meta) > 1 else ""
            author = meta[2] if len(meta) > 2 else ""
            try:
                name_status = self._run(
                    "diff-tree", "--no-commit-id", "--name-status", "-r", "--diff-filter=AD", "-z", sha
                )
            except subprocess.CalledProcessError:
                name_status = self._run("show", "--pretty=format:", "--name-status", "--diff-filter=AD", "-z", sha)
            added: list[str] = []
            removed: list[str] = []
            parts = name_status.split("\0")
            i = 0
            while i + 1 < len(parts):
                status = parts[i]
                path = parts[i + 1]
                if not status or not path:
                    i += 2
                    continue
                if status.startswith("A"):
                    added.append(path)
                elif status.startswith("D"):
                    removed.append(path)
                i += 2
            yield CommitReport(
                sha=sha,
                short_sha=short_sha,
                summary=summary,
                author=author,
                added=tuple(sorted(added)),
                removed=tuple(sorted(removed)),
            )


class GitPythonBackend:
    def __init__(self, repo: Path) -> None:
        if not HAS_GITPYTHON:
            msg = "GitPython is not installed"
            raise RuntimeError(msg)
        self._repo = gitpython.Repo(str(repo.resolve()))

    def iter_commits(self) -> Iterator[CommitReport]:

        for commit in self._repo.iter_commits():
            added: list[str] = []
            removed: list[str] = []
            if not commit.parents:
                for item in cast("Any", commit.tree.traverse()):
                    if item.type == "blob":
                        added.append(item.path)
            else:
                parent = commit.parents[0]
                for diff in parent.diff(commit, create_patch=False):
                    if diff.change_type == "A":
                        added.append(diff.b_path or diff.a_path or "")
                    elif diff.change_type == "D":
                        removed.append(diff.a_path or diff.b_path or "")
            yield CommitReport(
                sha=commit.hexsha,
                short_sha=commit.hexsha[:7],
                summary=commit.summary
                if isinstance(commit.summary, str)
                else commit.summary.decode("utf-8", errors="replace"),
                author=f"{commit.author.name} <{commit.author.email}>",
                added=tuple(sorted(p for p in added if p)),
                removed=tuple(sorted(p for p in removed if p)),
            )


class Pygit2Backend:
    def __init__(self, repo: Path) -> None:
        if not HAS_PYGIT2:
            msg = "pygit2 is not installed"
            raise RuntimeError(msg)
        self._repo = pygit2.Repository(str(repo.resolve()))

    def iter_commits(self) -> Iterator[CommitReport]:

        walker = self._repo.walk(
            self._repo.head.target, cast("pygit2.enums.SortMode", pygit2.GIT_SORT_TIME | pygit2.GIT_SORT_TOPOLOGICAL)
        )
        for commit in walker:
            added: list[str] = []
            removed: list[str] = []
            if len(commit.parents) == 0:
                for entry in commit.tree:
                    self._collect_blobs(entry, "", added)
            else:
                parent = commit.parents[0]
                diff = self._repo.diff(parent, commit)
                for patch in diff:
                    delta = patch.delta
                    status = delta.status
                    if status == pygit2.GIT_DELTA_ADDED:
                        new_path = delta.new_file.path
                        if new_path:
                            added.append(new_path)
                    elif status == pygit2.GIT_DELTA_DELETED:
                        old_path = delta.old_file.path
                        if old_path:
                            removed.append(old_path)
            author = commit.author
            yield CommitReport(
                sha=str(commit.id),
                short_sha=str(commit.id)[:7],
                summary=commit.message.splitlines()[0] if commit.message else "",
                author=f"{author.name} <{author.email}>",
                added=tuple(sorted(added)),
                removed=tuple(sorted(removed)),
            )

    def _collect_blobs(self, entry: pygit2.Object, prefix: str, out: list[str]) -> None:
        entry_name = entry.name
        if entry_name is None:
            return
        name = f"{prefix}/{entry_name}" if prefix else entry_name
        if entry.type == pygit2.GIT_OBJ_BLOB:
            out.append(name)
        elif entry.type == pygit2.GIT_OBJ_TREE:
            for child in entry:
                self._collect_blobs(child, name, out)


class DulwichBackend:
    def __init__(self, repo: Path) -> None:
        if not HAS_DULWICH:
            msg = "dulwich is not installed"
            raise RuntimeError(msg)
        self._repo = DulwichRepo(str(repo.resolve()))

    def iter_commits(self) -> Iterator[CommitReport]:
        head = self._repo.head()
        for entry in self._repo.get_walker(include=[head]):
            commit = entry.commit
            sha = commit.id.decode("ascii")
            short_sha = sha[:7]
            message = commit.message.decode("utf-8", errors="replace")
            summary = message.splitlines()[0] if message else ""
            author = commit.author.decode("utf-8", errors="replace")
            added: list[str] = []
            removed: list[str] = []
            parents = commit.parents
            if not parents:
                tree = self._repo[commit.tree]
                self._walk_tree(tree, b"", added)
            else:
                parent_commit = self._repo[parents[0]]
                changes = dulwich_porcelain.diff_tree(self._repo, parent_commit.tree, commit.tree)
                for change in changes:
                    if change.type == "add":
                        path = change.new.path.decode("utf-8", errors="replace")
                        added.append(path)
                    elif change.type == "delete":
                        path = change.old.path.decode("utf-8", errors="replace")
                        removed.append(path)
            yield CommitReport(
                sha=sha,
                short_sha=short_sha,
                summary=summary,
                author=author,
                added=tuple(sorted(added)),
                removed=tuple(sorted(removed)),
            )

    def _walk_tree(self, tree: Any, prefix: bytes, out: list[str]) -> None:
        for entry in tree.items():
            name = entry.path
            full = prefix + b"/" + name if prefix else name
            if entry.mode & 0o170000 == 0o040000:
                child = self._repo[entry.sha]
                self._walk_tree(child, full, out)
            else:
                out.append(full.decode("utf-8", errors="replace"))


def create_backend(name: BackendName, repo: Path) -> GitBackend:
    if name == "subprocess":
        return SubprocessBackend(repo)
    if name == "gitpython":
        return GitPythonBackend(repo)
    if name == "pygit2":
        return Pygit2Backend(repo)
    if name == "dulwich":
        return DulwichBackend(repo)
    msg = f"Unknown backend: {name}"
    raise ValueError(msg)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:

    parser = argparse.ArgumentParser(
        description="Report files added or removed in every commit of a Git repository.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "repo", type=Path, nargs="?", default=Path(), help="Path to the Git repository (default: current directory)"
    )
    parser.add_argument(
        "-b",
        "--backend",
        choices=AVAILABLE_BACKENDS,
        default="subprocess",
        help=(f"Git access backend to use. Available: {', '.join(AVAILABLE_BACKENDS)} (default: subprocess)"),
    )
    parser.add_argument(
        "-o", "--only-with-changes", action="store_true", help="Skip commits that neither added nor removed any files"
    )
    parser.add_argument(
        "-m", "--max-commits", type=int, default=None, metavar="N", help="Stop after processing N commits"
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:

    args = parse_args(argv)
    repo: Path = args.repo.resolve()
    if not (repo / ".git").exists() and not (repo / "HEAD").exists():
        print(f"error: {repo} does not look like a Git repository", file=sys.stderr)
        return 1
    try:
        backend = create_backend(args.backend, repo)
    except Exception as exc:
        print(f"error: failed to initialise backend '{args.backend}': {exc}", file=sys.stderr)
        return 1
    print(f"Repository : {repo}")
    print(f"Backend    : {args.backend}")
    print("-" * 72)
    count = 0
    for report in backend.iter_commits():
        if args.only_with_changes and not report.added and not report.removed:
            continue
        print(f"commit {report.short_sha}  {report.summary}")
        print(f"Author: {report.author}")
        if report.added:
            print("  Added:")
            for p in report.added:
                print(f"    + {p}")
        if report.removed:
            print("  Removed:")
            for p in report.removed:
                print(f"    - {p}")
        if not report.added and not report.removed:
            print("  (no files added or removed)")
        print()
        count += 1
        if args.max_commits is not None and count >= args.max_commits:
            break
    print(f"Processed {count} commit(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
