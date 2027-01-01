#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement gp.py, a Git convenience CLI that stages all changes in a repository, commits them with an automatic datetime message (or a user-supplied or prompted one), optionally tags, and pushes, selectable across four interchangeable Git backends (subprocess, GitPython, pygit2, dulwich).

## Goal
One-shot commit-and-push for Termux workflows: verify the target looks like a Git repository, pick a commit message (flag override, previous message when amending, or a human-readable local-time datetime string), warn and confirm on non-main branches and empty files, then stage, commit, tag, and push while reporting progress; --dry-run prints the whole plan without side effects.

## Interface
Constants and types: BackendName = Literal["subprocess", "gitpython", "pygit2", "dulwich"]; AVAILABLE_BACKENDS list ordered subprocess, gitpython, dulwich, pygit2; WHITE_LIST = {"py.typed", "__init__.py"} (empty-file check exemptions); HAS_DULWICH/HAS_PYGIT2/HAS_GITPYTHON availability flags.

Helpers: format_commit_message(when: Optional[datetime] = None) -> str — local-timezone aware datetime rendered as "Weekday, D Month YYYY,  H:MMAMPM" (12-hour clock with a leading-zero hour stripped, two spaces before the time); confirm(prompt, *, default: bool = False) -> bool — appends " [Y/n] " or " [y/N] ", empty answer returns the default, y/yes accept, EOF or KeyboardInterrupt prints a blank line and returns False; prompt_commit_message(default: str) -> str — shows the first line of the default (plus an ellipsis when multi-line), reads a line, blank input or EOF/KeyboardInterrupt keeps the default; find_empty_files(repo, paths) -> list[str] — 0-byte files, WHITE_LIST names excluded, sorted; get_diff_stat(repo) -> str — "git diff HEAD --stat" via subprocess (check=False, empty on OSError); get_last_commit_message(repo) -> Optional[str] — "git log -1 --format=%B" body or None on failure or empty output.

GitBackend Protocol methods: current_branch() -> Optional[str]; has_changes() -> bool; list_relevant_files() -> list[str]; stage_all() -> None; commit(message, *, allow_empty=False, amend=False, no_verify=False, signoff=False) -> str (new commit sha); push(remote, branch, *, force_with_lease=False, no_verify=False, push_tags=False) -> None; create_tag(name) -> None.

Backends (all constructed with the resolved repo path): SubprocessBackend shells out to git with capture_output and text; branch from "branch --show-current"; changes from a non-empty "status --porcelain"; relevant files from "ls-files -z" plus "ls-files --others --exclude-standard -z"; stage via "add -A"; commit builds the flag list (allow-empty, amend, no-verify maps to --no-verify, signoff to --signoff) then returns "rev-parse HEAD"; push runs "push -u" with optional --force-with-lease, --no-verify, --tags, then remote and the branch or HEAD; create_tag raises RuntimeError carrying git's stderr on failure. GitPythonBackend wraps git.Repo: branch None on TypeError (detached); is_dirty(untracked_files=True); relevant files sorted from index entries plus untracked; stage via repo.git.add(A=True); push via remote.push with refspec branch:branch and set_upstream=True when a branch is known (plain push otherwise), tags via "push remote --tags". Pygit2Backend wraps pygit2.Repository: branch shorthand, None when detached or unborn; status(); relevant files from status keys plus index paths; stage via index.add_all plus index.write; signature from config user.name/user.email with fallbacks "Unknown" and "unknown@example.com"; signoff appends a "Signed-off-by: name <email>" trailer; commit writes the index tree, amends by creating a commit on the head ref with the head commit's parents (RuntimeError "Cannot amend: no commits yet" when unborn) else creates on HEAD with the head target as parent; push refuses --force-with-lease with a dedicated RuntimeError, resolves a branch from HEAD (unborn errors), pushes refs/heads/branch:refs/heads/branch, and pushes all refs/tags refspecs with push_tags; create_tag writes a lightweight refs/tags/name at HEAD. DulwichBackend wraps dulwich.repo.Repo with porcelain calls: branch by reading the HEAD symlink reference; changes true when any staged add/delete/modify, unstaged, or untracked set is non-empty; relevant files union the status collections and the index entries (bytes decoded utf-8 with replacement); stage via porcelain.add(paths=None); commit does not support --amend (RuntimeError), reads user.name/user.email from the repo config with the same fallbacks, encodes message and author, returns the ascii sha; push refuses --force-with-lease, derives the branch from current_branch (RuntimeError for detached HEAD asking for --branch), builds head and optional tag refspecs, pushes via porcelain.push(remote_location=remote); create_tag assigns refs/tags/name to HEAD. create_backend(name, repo) -> GitBackend maps the four names, ValueError for unknown.

parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace and main(argv: Optional[Sequence[str]] = None) -> int. CLI: positional repo (type Path, default "."), -b/--backend choices AVAILABLE_BACKENDS default subprocess, -r/--remote default origin, -B/--branch default None, -m/--message default None, -M/--prompt-message store_true, -a/--allow-empty store_true, -f/--force-with-lease store_true, --amend, --no-verify, --signoff, --tag (metavar NAME), --push-tags, --show-diff-stat, -q/--quiet, --yes (also -y), -d/--dry-run, -n/--no-push, -s/--skip-empty-check.

## Behavior and Invariants
main resolves the repo path; when neither repo/.git nor repo/HEAD exists print "error: path does not look like a Git repository" to stderr and return 1; backend construction failures likewise print an error and return 1. Message selection: --message wins, else under --amend the previous commit message (falling back to the datetime string), else the datetime string; -M prompts the user. All ordinary progress output goes through a quiet-aware out() helper (suppressed by -q), while warnings and confirmations always print. Header block lists repository, backend, branch (or detached note), message, remote, plus amend/signoff/no-verify/tag lines and a 60-dash rule. A non-main branch prints a warning and, unless --yes or --dry-run, requires confirmation (default no; declining prints "Aborted by user." and returns 1); dry-run prints a would-ask note instead. Unless -s, relevant files are scanned for empty files, listed with bullet characters, and require the same confirmation flow. Dry-run reports dirty state, the amend intent, staging, optional diff stat ("(no diff to display)" when empty), the message repr, signoff/no-verify notes, tag, and push plans (honoring --no-push), then returns 0. A real run prints "Nothing to commit - working tree is clean." and returns 0 when the tree is clean without --allow-empty and not amending; otherwise stages all changes, prints the diff stat (always via plain print) when requested, commits, prints the first 12 sha characters, creates the tag when requested, and pushes unless --no-push (branch defaults to the current branch when -B is absent). subprocess.CalledProcessError prints the command stderr (or a generic fallback) to stderr; any other exception prints "error: ..." and returns 1. Return 0 on success.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations". Stdlib: argparse, datetime, pathlib, subprocess, sys, typing (Protocol, Literal). Third-party pinned deps imported unconditionally at module top: GitPython as module git (Repo, active_branch, is_dirty, index, git shortcut, create_tag, remote push), pygit2 (Repository, Signature, status, index, references, remotes), dulwich (porcelain status/add/commit/push, Repo, refs). All four libraries are required at import time even though only the selected backend runs.
"""

from __future__ import annotations
import argparse
from datetime import datetime
from pathlib import Path
import subprocess
import sys
from typing import TYPE_CHECKING, Any, Literal, Protocol, Sequence


import git as gitpython
import pygit2
from dulwich import porcelain as dulwich_porcelain
from dulwich.repo import Repo as DulwichRepo

HAS_DULWICH = True
HAS_PYGIT2 = True
HAS_GITPYTHON = True

BackendName = Literal["subprocess", "gitpython", "pygit2", "dulwich"]
WHITE_LIST: set[str] = {"py.typed", "__init__.py"}
AVAILABLE_BACKENDS: list[BackendName] = ["subprocess", "gitpython", "dulwich", "pygit2"]


def format_commit_message(when: datetime | None = None) -> str:

    dt = when or datetime.now().astimezone()
    day_name = dt.strftime("%A")
    day = str(dt.day)
    month = dt.strftime("%B")
    year = dt.strftime("%Y")
    hour = dt.strftime("%I").lstrip("0") or "0"
    minute = dt.strftime("%M")
    ampm = dt.strftime("%p")
    return f"{day_name}, {day} {month} {year},  {hour}:{minute}{ampm}"


def confirm(prompt: str, *, default: bool = False) -> bool:
    suffix = " [Y/n] " if default else " [y/N] "
    try:
        answer = input(prompt + suffix).strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    if not answer:
        return default
    return answer in {"y", "yes"}


def prompt_commit_message(default: str) -> str:
    """Interactively prompt the user for a commit message.

    Pressing Enter (empty input) returns *default* unchanged.
    """
    display = default.split("\n", 1)[0]
    if "\n" in default:
        display += " …"
    print(f"Default commit message: {display}")
    try:
        answer = input("Enter commit message (blank to use default): ")
    except (EOFError, KeyboardInterrupt):
        print()
        return default
    return answer.strip() or default


def find_empty_files(repo: Path, paths: Sequence[str]) -> list[str]:
    empty: list[str] = []
    for rel in paths:
        full = repo / rel
        try:
            if full.is_file() and full.stat().st_size == 0:
                if full.name in WHITE_LIST:
                    continue
                empty.append(rel)
        except OSError:
            continue
    return sorted(empty)


def get_diff_stat(repo: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "diff", "HEAD", "--stat"], cwd=repo, capture_output=True, text=True, check=False
        )
    except OSError:
        return ""
    return result.stdout.strip()


def get_last_commit_message(repo: Path) -> str | None:
    """Return the subject/body of HEAD (used as the default under --amend)."""
    try:
        result = subprocess.run(
            ["git", "log", "-1", "--format=%B"], cwd=repo, capture_output=True, text=True, check=False
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    msg = result.stdout.strip()
    return msg or None


class GitBackend(Protocol):
    def current_branch(self) -> str | None: ...

    def has_changes(self) -> bool: ...

    def list_relevant_files(self) -> list[str]: ...

    def stage_all(self) -> None: ...

    def commit(
        self,
        message: str,
        *,
        allow_empty: bool = False,
        amend: bool = False,
        no_verify: bool = False,
        signoff: bool = False,
    ) -> str: ...

    def push(
        self,
        remote: str,
        branch: str | None,
        *,
        force_with_lease: bool = False,
        no_verify: bool = False,
        push_tags: bool = False,
    ) -> None: ...

    def create_tag(self, name: str) -> None: ...


class SubprocessBackend:
    def __init__(self, repo: Path) -> None:
        self._repo = repo.resolve()

    def _run(self, *args: str, check: bool = True, capture: bool = True) -> subprocess.CompletedProcess[str]:

        return subprocess.run(["git", *args], cwd=self._repo, capture_output=capture, text=True, check=check)

    def current_branch(self) -> str | None:
        result = self._run("branch", "--show-current", check=False)
        name = result.stdout.strip()
        return name or None

    def has_changes(self) -> bool:
        result = self._run("status", "--porcelain")
        return bool(result.stdout.strip())

    def list_relevant_files(self) -> list[str]:
        tracked = self._run("ls-files", "-z").stdout.split("\0")
        untracked = self._run("ls-files", "--others", "--exclude-standard", "-z").stdout.split("\0")
        files = [p for p in tracked + untracked if p]
        return files

    def stage_all(self) -> None:
        self._run("add", "-A")

    def commit(
        self,
        message: str,
        *,
        allow_empty: bool = False,
        amend: bool = False,
        no_verify: bool = False,
        signoff: bool = False,
    ) -> str:
        cmd = ["commit", "-m", message]
        if allow_empty:
            cmd.append("--allow-empty")
        if amend:
            cmd.append("--amend")
        if no_verify:
            cmd.append("--no-verify")
        if signoff:
            cmd.append("--signoff")
        self._run(*cmd)
        return self._run("rev-parse", "HEAD").stdout.strip()

    def push(
        self,
        remote: str,
        branch: str | None,
        *,
        force_with_lease: bool = False,
        no_verify: bool = False,
        push_tags: bool = False,
    ) -> None:
        cmd = ["push", "-u"]
        if force_with_lease:
            cmd.append("--force-with-lease")
        if no_verify:
            cmd.append("--no-verify")
        if push_tags:
            cmd.append("--tags")
        cmd.append(remote)
        cmd.append(branch or "HEAD")
        self._run(*cmd)

    def create_tag(self, name: str) -> None:
        result = self._run("tag", name, check=False)
        if result.returncode != 0:
            msg = f"failed to create tag '{name}': {result.stderr.strip() or 'unknown error'}"
            raise RuntimeError(msg)


class GitPythonBackend:
    def __init__(self, repo: Path) -> None:
        if not HAS_GITPYTHON:
            msg = "GitPython is not installed"
            raise RuntimeError(msg)
        self._repo = gitpython.Repo(str(repo.resolve()))

    def current_branch(self) -> str | None:
        try:
            return self._repo.active_branch.name
        except TypeError:
            return None

    def has_changes(self) -> bool:
        return self._repo.is_dirty(untracked_files=True)

    def list_relevant_files(self) -> list[str]:
        tracked = [item.path for item in self._repo.index.entries.values()]
        untracked = list(self._repo.untracked_files)
        return sorted(str(item) for item in set(tracked) | set(untracked))

    def stage_all(self) -> None:
        self._repo.git.add(A=True)

    def commit(
        self,
        message: str,
        *,
        allow_empty: bool = False,
        amend: bool = False,
        no_verify: bool = False,
        signoff: bool = False,
    ) -> str:
        args = ["-m", message]
        if allow_empty:
            args.append("--allow-empty")
        if amend:
            args.append("--amend")
        if no_verify:
            args.append("--no-verify")
        if signoff:
            args.append("--signoff")
        self._repo.git.commit(*args)
        return self._repo.head.commit.hexsha

    def push(
        self,
        remote: str,
        branch: str | None,
        *,
        force_with_lease: bool = False,
        no_verify: bool = False,
        push_tags: bool = False,
    ) -> None:
        origin = self._repo.remote(name=remote)
        refspec = f"{branch}:{branch}" if branch else None
        kwargs: dict[str, Any] = {"set_upstream": True}
        if force_with_lease:
            kwargs["force_with_lease"] = True
        if no_verify:
            kwargs["no_verify"] = True
        if refspec:
            origin.push(refspec=refspec, **kwargs)
        else:
            origin.push(**kwargs)
        if push_tags:
            self._repo.git.push(remote, "--tags")

    def create_tag(self, name: str) -> None:
        self._repo.create_tag(name)


class Pygit2Backend:
    def __init__(self, repo: Path) -> None:
        if not HAS_PYGIT2:
            msg = "pygit2 is not installed"
            raise RuntimeError(msg)
        self._repo = pygit2.Repository(str(repo.resolve()))

    def current_branch(self) -> str | None:
        if self._repo.head_is_detached or self._repo.head_is_unborn:
            return None
        return self._repo.head.shorthand

    def has_changes(self) -> bool:
        return bool(self._repo.status())

    def list_relevant_files(self) -> list[str]:
        status = self._repo.status()
        files = list(status.keys())
        try:
            for entry in self._repo.index:
                files.append(entry.path)
        except Exception:
            pass
        return sorted(set(files))

    def stage_all(self) -> None:
        self._repo.index.add_all()
        self._repo.index.write()

    def _get_signature(self) -> "pygit2.Signature":
        config = self._repo.config
        try:
            name = config["user.name"] or "Unknown"
            email = config["user.email"] or "unknown@example.com"
        except KeyError:
            name, email = "Unknown", "unknown@example.com"
        return pygit2.Signature(name, email)

    def commit(
        self,
        message: str,
        *,
        allow_empty: bool = False,
        amend: bool = False,
        no_verify: bool = False,
        signoff: bool = False,
    ) -> str:
        # no_verify has no effect with pygit2 (hooks aren't run by the library).
        sig = self._get_signature()
        if signoff:
            message = f"{message}\n\nSigned-off-by: {sig.name} <{sig.email}>"

        tree = self._repo.index.write_tree()

        if amend:
            if self._repo.head_is_unborn:
                msg = "Cannot amend: no commits yet"
                raise RuntimeError(msg)
            head = self._repo.head.peel()
            parents = [p.id for p in head.parents]
            head_ref = self._repo.head.name
            sha = self._repo.create_commit(head_ref, sig, sig, message, tree, parents)
        else:
            parents = []
            if not self._repo.head_is_unborn:
                parents = [self._repo.head.target]
            sha = self._repo.create_commit("HEAD", sig, sig, message, tree, parents)
        return str(sha)

    def push(
        self,
        remote: str,
        branch: str | None,
        *,
        force_with_lease: bool = False,
        no_verify: bool = False,
        push_tags: bool = False,
    ) -> None:
        if force_with_lease:
            msg = "The pygit2 backend does not support --force-with-lease"
            raise RuntimeError(msg)
        # no_verify has no effect with pygit2.
        remote_obj = self._repo.remotes[remote]
        if branch is None:
            if self._repo.head_is_unborn:
                msg = "Cannot push an unborn HEAD"
                raise RuntimeError(msg)
            branch = self._repo.head.shorthand
        remote_obj.push([f"refs/heads/{branch}:refs/heads/{branch}"])
        if push_tags:
            tag_refs = [f"{ref}:{ref}" for ref in self._repo.listall_references() if ref.startswith("refs/tags/")]
            if tag_refs:
                remote_obj.push(tag_refs)

    def create_tag(self, name: str) -> None:
        if self._repo.head_is_unborn:
            msg = "Cannot tag: no commits yet"
            raise RuntimeError(msg)
        self._repo.references.create(f"refs/tags/{name}", self._repo.head.target)


class DulwichBackend:
    def __init__(self, repo: Path) -> None:
        if not HAS_DULWICH:
            msg = "dulwich is not installed"
            raise RuntimeError(msg)
        self._repo = DulwichRepo(str(repo.resolve()))

    def current_branch(self) -> str | None:
        from dulwich.refs import Ref as _Ref

        try:
            ref = self._repo.refs.read_ref(_Ref(b"HEAD"))
            if ref is not None and ref.startswith(b"ref: "):
                return ref[5:].decode().removeprefix("refs/heads/")
        except KeyError:
            pass
        return None

    def has_changes(self) -> bool:
        status = dulwich_porcelain.status(self._repo)
        return bool(
            status.staged["add"]
            or status.staged["delete"]
            or status.staged["modify"]
            or status.unstaged
            or status.untracked
        )

    def list_relevant_files(self) -> list[str]:
        status = dulwich_porcelain.status(self._repo)
        files: set[str] = set()
        for collection in (
            status.staged["add"],
            status.staged["delete"],
            status.staged["modify"],
            status.unstaged,
            status.untracked,
        ):
            for p in collection:
                if isinstance(p, bytes):
                    files.add(p.decode("utf-8", errors="replace"))
                else:
                    files.add(str(p))
        for entry in self._repo.open_index():
            files.add(entry.decode("utf-8", errors="replace") if isinstance(entry, bytes) else str(entry))
        return sorted(files)

    def stage_all(self) -> None:
        dulwich_porcelain.add(self._repo, paths=None)

    def commit(
        self,
        message: str,
        *,
        allow_empty: bool = False,
        amend: bool = False,
        no_verify: bool = False,
        signoff: bool = False,
    ) -> str:
        if amend:
            msg = "The dulwich backend does not support --amend"
            raise RuntimeError(msg)
        # no_verify has no effect with dulwich (porcelain.commit does not run hooks).
        config = self._repo.get_config()
        try:
            name = config.get((b"user",), b"name").decode()
            email = config.get((b"user",), b"email").decode()
        except KeyError:
            name, email = "Unknown", "unknown@example.com"

        if signoff:
            message = f"{message}\n\nSigned-off-by: {name} <{email}>"

        sha = dulwich_porcelain.commit(
            self._repo, message=message.encode("utf-8"), author=f"{name} <{email}>".encode("utf-8")
        )
        return sha.decode("ascii")

    def push(
        self,
        remote: str,
        branch: str | None,
        *,
        force_with_lease: bool = False,
        no_verify: bool = False,
        push_tags: bool = False,
    ) -> None:
        if force_with_lease:
            msg = "The dulwich backend does not support --force-with-lease"
            raise RuntimeError(msg)
        # no_verify has no effect with dulwich.
        if branch is None:
            branch = self.current_branch()
            if branch is None:
                msg = "detached HEAD – supply --branch"
                raise RuntimeError(msg)
        refspecs = [f"refs/heads/{branch}:refs/heads/{branch}"]
        if push_tags:
            for ref in self._repo.refs.keys():
                if ref.startswith(b"refs/tags/"):
                    ref_str = ref.decode()
                    refspecs.append(f"{ref_str}:{ref_str}")
        dulwich_porcelain.push(self._repo, remote_location=remote, refspecs=refspecs)

    def create_tag(self, name: str) -> None:
        head = self._repo.head()
        self._repo.refs[b"refs/tags/" + name.encode()] = head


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
        description="Stage all changes, commit with a datetime message, and push.",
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
    parser.add_argument("-r", "--remote", default="origin", help="Remote name to push to (default: origin)")
    parser.add_argument("-B", "--branch", default=None, help="Branch to push (default: current branch / HEAD)")
    parser.add_argument("-m", "--message", default=None, help="Override the automatic datetime commit message")
    parser.add_argument(
        "-M",
        "--prompt-message",
        action="store_true",
        help=(
            "Interactively prompt for the commit message "
            "(defaults to --message, previous commit message under --amend, "
            "or the automatic datetime string)"
        ),
    )
    parser.add_argument(
        "-a", "--allow-empty", action="store_true", help="Create a commit even when there are no changes"
    )
    parser.add_argument(
        "-f", "--force-with-lease", action="store_true", help="Use --force-with-lease when pushing (safer than --force)"
    )
    parser.add_argument("--amend", action="store_true", help="Amend the previous commit instead of creating a new one")
    parser.add_argument("--no-verify", action="store_true", help="Skip pre-commit / commit-msg / pre-push hooks")
    parser.add_argument("--signoff", action="store_true", help="Add a Signed-off-by trailer to the commit message")
    parser.add_argument("--tag", default=None, metavar="NAME", help="Create a lightweight tag NAME at the new commit")
    parser.add_argument("--push-tags", action="store_true", help="Also push tags to the remote")
    parser.add_argument("--show-diff-stat", action="store_true", help="Show diff --stat before committing")
    parser.add_argument("-q", "--quiet", action="store_true", help="Suppress non-essential output")
    parser.add_argument("--yes", "-y", action="store_true", help="Assume 'yes' for all confirmation prompts")
    parser.add_argument(
        "-d", "--dry-run", action="store_true", help="Show what would be done without actually committing or pushing"
    )
    parser.add_argument("-n", "--no-push", action="store_true", help="Commit only; do not push to the remote")
    parser.add_argument("-s", "--skip-empty-check", action="store_true", help="Do not warn about empty (0-byte) files")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:

    args = parse_args(argv)
    repo: Path = args.repo.resolve()
    quiet: bool = args.quiet

    def out(msg: str = "") -> None:
        if not quiet:
            print(msg)

    if not (repo / ".git").exists() and not (repo / "HEAD").exists():
        print(f"error: {repo} does not look like a Git repository", file=sys.stderr)
        return 1

    try:
        backend = create_backend(args.backend, repo)
    except Exception as exc:
        print(f"error: failed to initialise backend '{args.backend}': {exc}", file=sys.stderr)
        return 1

    # Determine default commit message.
    if args.message:
        message = args.message
    elif args.amend:
        message = get_last_commit_message(repo) or format_commit_message()
    else:
        message = format_commit_message()

    if args.prompt_message:
        message = prompt_commit_message(message)

    branch = backend.current_branch()

    out(f"Repository : {repo}")
    out(f"Backend    : {args.backend}")
    out(f"Branch     : {branch or '(detached HEAD)'}")
    out(f"Message    : {message}")
    out(f"Remote     : {args.remote}")
    if args.amend:
        out("Mode       : AMEND (replacing previous commit)")
    if args.signoff:
        out("Sign-off   : enabled")
    if args.no_verify:
        out("Verify     : hooks skipped (--no-verify)")
    if args.tag:
        out(f"Tag        : {args.tag}")
    out("-" * 60)

    if branch is not None and branch != "main":
        print(f"WARNING: You are on branch '{branch}', not 'main'.")
        if not args.yes and not args.dry_run:
            if not confirm("Continue with commit & push on this branch?", default=False):
                print("Aborted by user.")
                return 1
        elif args.dry_run:
            print("[dry-run] would ask for confirmation to continue on non-main branch")

    if not args.skip_empty_check:
        relevant = backend.list_relevant_files()
        empty_files = find_empty_files(repo, relevant)
        if empty_files:
            print("WARNING: The following empty (0-byte) files were found:")
            for p in empty_files:
                print(f"    • {p}")
            if not args.yes and not args.dry_run:
                if not confirm("Continue anyway?", default=False):
                    print("Aborted by user.")
                    return 1
            elif args.dry_run:
                print("[dry-run] would ask for confirmation because of empty files")

    if args.dry_run:
        dirty = backend.has_changes()
        out(f"[dry-run] working tree dirty          : {dirty}")
        if args.amend:
            out("[dry-run] would AMEND the previous commit")
        out("[dry-run] would stage all changes")
        if args.show_diff_stat:
            stat = get_diff_stat(repo)
            if stat:
                out(stat)
            else:
                out("[dry-run] (no diff to display)")
        out(f"[dry-run] would commit with message   : {message!r}")
        if args.signoff:
            out("[dry-run] would add Signed-off-by trailer")
        if args.no_verify:
            out("[dry-run] would skip git hooks (--no-verify)")
        if args.tag:
            out(f"[dry-run] would create tag            : {args.tag}")
        if not args.no_push:
            out(f"[dry-run] would push to {args.remote}" + (" (force-with-lease)" if args.force_with_lease else ""))
            if args.push_tags:
                out("[dry-run] would push tags")
        else:
            out("[dry-run] --no-push specified; would not push")
        return 0

    try:
        if not backend.has_changes() and not args.allow_empty and not args.amend:
            print("Nothing to commit – working tree is clean.")
            return 0

        out("Staging all changes …")
        backend.stage_all()

        if args.show_diff_stat:
            stat = get_diff_stat(repo)
            if stat:
                print(stat)
            else:
                out("(no diff to display)")

        out("Creating commit …")
        sha = backend.commit(
            message, allow_empty=args.allow_empty, amend=args.amend, no_verify=args.no_verify, signoff=args.signoff
        )
        out(f"Created commit {sha[:12]}")

        if args.tag:
            out(f"Creating tag {args.tag} …")
            backend.create_tag(args.tag)
            out(f"Created tag {args.tag}")

        if args.no_push:
            out("Skipping push (--no-push).")
        else:
            out(f"Pushing to {args.remote} …")
            backend.push(
                args.remote,
                args.branch or branch,
                force_with_lease=args.force_with_lease,
                no_verify=args.no_verify,
                push_tags=args.push_tags,
            )
            out("Push completed successfully.")
    except subprocess.CalledProcessError as exc:
        stderr = (exc.stderr or "").strip() or f"command failed: {exc.cmd}"
        print(f"error: {stderr}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
