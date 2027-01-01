#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI git squash utility that interactively rebases the last N commits into one, stamps the resulting commit with the current UTC date, and force-pushes with lease using a GITHUB_TOKEN read from the environment or a home .env file.

## Goal
One-shot history cleanup on Android/Termux: squash the last N (default 3) commits of the current branch into a single commit and push it with --force-with-lease. A GitHub token may live in ~/.env (KEY=value lines, optional export prefix, quotes stripped); it is injected into the push URL via a git -c url rewrite, never written to disk or ~/.gitconfig, and is redacted from any reported git stderr. Multiple pluggable backends perform the git reads; all fall back safely. Exit code 0 on success ("pushed, done."), 1 on any failure.

## Interface
- _load_env_file(path: Path | None = None) -> None - parse KEY=value lines from path or ~/.env into os.environ with setdefault (never overriding existing variables); blank lines, comments, and lines without an equals sign are skipped; an optional leading export keyword is stripped; values have surrounding single or double quotes stripped.
- class SubprocessBackend - reference backend over the git CLI: class attribute name = "subprocess"; methods _run(args: list[str], check: bool = True, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str] (runs git with captured text output), is_repo() -> bool, count_commits() -> int, rev_parse(ref: str) -> str, commit_subject(commit: str) -> str, commit_message(commit: str) -> str, rebase_interactive(count: int, todo_content: str) -> tuple[bool, str], amend_date(date_str: str) -> tuple[bool, str], push_force_with_lease() -> tuple[bool, str], abort_rebase() -> None.
- Subclasses GitPythonBackend (name "gitpython"), Libgit2Backend (name "libgit2"), DulwichBackend (name "dulwich"), PyGithubBackend (name "pygithub"): each overrides __init__ (lazily importing its library: git with Repo(os.getcwd(), search_parent_directories=True); pygit2 with discover_repository; dulwich.repo.Repo.discover; PyGithub does nothing extra) and the read-only methods (is_repo, count_commits, rev_parse, commit_subject, commit_message); rebase/amend/push/abort are inherited unchanged.
- _BACKEND_REGISTRY: dict mapping subprocess, gitpython, libgit2, dulwich, pygithub to the classes.
- build_backend(name: str) -> SubprocessBackend - case-insensitive; aliases typer to subprocess and dulwitch to dulwich; unknown names yield the subprocess backend; when a backend constructor raises, print "warning: backend <name!r> unavailable (<exc>); using subprocess." to stderr and use subprocess.
- squash_commits(backend: SubprocessBackend, count: int) -> bool; main(argv: list[str] | None = None) -> int.
CLI (description "Squash the last N commits into one and force-push."): positional count (nargs="?", type=int, default 3, "Number of commits to squash (default: 3)."); -b/--backend (choices subprocess, pygithub, gitpython, libgit2, dulwich, dulwitch, typer; default subprocess).

## Behavior & Invariants
- Validation order in squash_commits: count below 2 prints "error: need at least 2 commits to squash, got <n>" and fails; not being inside a repository (is_repo false) prints "error: not inside a git repository"; a count larger than the total commit count prints "error: only <total> commit(s) available, cannot squash <count>". Each failure returns False without touching the repo.
- Todo construction: oldest first - for i in 0..count-1 the hash of HEAD~(count-1-i) with its subject; line 1 uses pick, the rest squash; lines are "<action> <full-hash> <subject>" joined with newlines plus one trailing newline.
- rebase_interactive must not rely on a terminal editor: it writes a throwaway Python editor script (a NamedTemporaryFile with a .py suffix, delete disabled, UTF-8) whose whole job is to overwrite the todo file passed to it as argv[1] with the prepared todo content, points GIT_SEQUENCE_EDITOR at the quoted interpreter plus quoted script path, runs git rebase -i HEAD~<count> without check, and always deletes the editor script afterwards. Nonzero rebase exit yields (False, stderr).
- After a successful rebase the new commit is amended (--amend --no-edit --date) with a timestamp built from the current UTC time via a strftime pattern of abbreviated weekday, comma, two-digit day, abbreviated month, four-digit year, hour, minute, second, and numeric zone offset (no separators inside the date part). Failures of amend or push print "error: failed to amend commit date: <err>" / "error: push failed: <err>" respectively.
- push_force_with_lease: sets GIT_TERMINAL_PROMPT to 0 in the environment; when GITHUB_TOKEN is set, prepends a git config rewrite mapping https://github.com/ to an x-access-token HTTPS URL containing the token; runs push --force-with-lease without check; the returned stderr must have every occurrence of the token replaced with three asterisks.
- abort_rebase runs git rebase --abort without check and swallows all exceptions (best-effort cleanup, invoked when the rebase itself failed).
- All backend read methods return stripped strings except commit_message, which returns the raw full message. The subprocess backend's commit_subject uses log -1 with the subject format, commit_message the raw-body format; count_commits uses rev-list --count HEAD; is_repo probes rev-parse --git-dir and maps CalledProcessError to False.
- main loads the env file before anything else, parses args, builds the backend, runs the squash, prints "pushed, done." and returns 0 on success, else returns 1.

## Constraints
- ; `from __future__ import annotations` required.
- Stdlib as used: argparse, datetime (datetime, timezone), os, pathlib.Path, shlex, subprocess, sys, tempfile. Third-party as used: the backend libraries are optional and imported lazily inside constructors - git (GitPython Repo.iter_commits/commit with hexsha, summary, message), pygit2 (discover_repository, Repository, revparse_single, head walk), dulwich.repo.Repo (discover, get_walker, byte-keyed object access with errors-replaced message decode); PyGithub contributes nothing beyond backend selection. The github package must NOT be imported at module level.
- Keep the pluggable backend registry with subprocess as the always-works fallback, and the temp-editor-script interactive rebase technique (no dependency on a real $EDITOR).

## Known Issues
- The original imports the github package at module top unconditionally, so the script cannot even start without PyGithub installed even though that backend is optional; the corrected module must import it lazily (or not at all, since PyGithubBackend performs git operations via subprocess anyway).
- Each backend constructor wraps its lazy import in try/except ImportError but the import sits outside the try, so the intended RuntimeError("<library> not installed") never fires; build_backend still catches the resulting ImportError and falls back with its warning, but the corrected code should raise the RuntimeError so the fallback message is accurate.
"""

from __future__ import annotations
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

import github


def _load_env_file(path: Path | None = None) -> None:
    path = path or (Path.home() / ".env")
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, val)


class SubprocessBackend:
    name = "subprocess"

    def __init__(self) -> None:
        pass

    def _run(
        self, args: list[str], check: bool = True, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *args], capture_output=True, text=True, check=check, env=env)

    def is_repo(self) -> bool:
        try:
            self._run(["rev-parse", "--git-dir"])
            return True
        except subprocess.CalledProcessError:
            return False

    def count_commits(self) -> int:
        return int(self._run(["rev-list", "--count", "HEAD"]).stdout.strip())

    def rev_parse(self, ref: str) -> str:
        return self._run(["rev-parse", ref]).stdout.strip()

    def commit_subject(self, commit: str) -> str:
        return self._run(["log", "-1", "--format=%s", commit]).stdout.strip()

    def commit_message(self, commit: str) -> str:
        return self._run(["log", "-1", "--format=%B", commit]).stdout

    def rebase_interactive(self, count: int, todo_content: str) -> tuple[bool, str]:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False, encoding="utf-8") as fh:
            fh.write(f"import pathlib, sys\npathlib.Path(sys.argv[1]).write_text({todo_content!r}, encoding='utf-8')\n")
            editor_path = fh.name
        try:
            env = {**os.environ, "GIT_SEQUENCE_EDITOR": (f"{shlex.quote(sys.executable)} {shlex.quote(editor_path)}")}
            result = subprocess.run(["git", "rebase", "-i", f"HEAD~{count}"], capture_output=True, text=True, env=env)
            if result.returncode != 0:
                return False, result.stderr
            return True, ""
        finally:
            Path(editor_path).unlink(missing_ok=True)

    def amend_date(self, date_str: str) -> tuple[bool, str]:

        result = self._run(["commit", "--amend", "--no-edit", "--date", date_str], check=False)
        return result.returncode == 0, result.stderr

    def push_force_with_lease(self) -> tuple[bool, str]:
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        cmd: list[str] = ["git"]

        token = os.environ.get("GITHUB_TOKEN")
        if token:
            cmd += ["-c", f"url.https://x-access-token:{token}@github.com/.insteadOf=https://github.com/"]

        cmd += ["push", "--force-with-lease"]
        result = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)

        stderr = result.stderr
        if token:
            stderr = stderr.replace(token, "***")
        return result.returncode == 0, stderr

    def abort_rebase(self) -> None:
        try:
            self._run(["rebase", "--abort"], check=False)
        except Exception:
            pass


class GitPythonBackend(SubprocessBackend):
    name = "gitpython"

    def __init__(self) -> None:
        import git

        try:
            pass
        except ImportError as exc:
            raise RuntimeError("gitpython not installed") from exc
        self._git = git
        self._repo = git.Repo(os.getcwd(), search_parent_directories=True)

    def is_repo(self) -> bool:
        return True

    def count_commits(self) -> int:
        return sum(1 for _ in self._repo.iter_commits("HEAD"))

    def rev_parse(self, ref: str) -> str:
        return self._repo.commit(ref).hexsha

    def commit_subject(self, commit: str) -> str:
        return self._repo.commit(commit).summary

    def commit_message(self, commit: str) -> str:
        return self._repo.commit(commit).message


class Libgit2Backend(SubprocessBackend):
    name = "libgit2"

    def __init__(self) -> None:
        import pygit2

        try:
            pass
        except ImportError as exc:
            raise RuntimeError("pygit2 (libgit2 bindings) not installed") from exc
        discovered = pygit2.discover_repository(os.getcwd())
        if not discovered:
            raise RuntimeError("not inside a git repository")
        self._pygit2 = pygit2
        self._repo = pygit2.Repository(discovered)

    def is_repo(self) -> bool:
        return True

    def count_commits(self) -> int:
        return sum(1 for _ in self._repo.walk(self._repo.head.target))

    def rev_parse(self, ref: str) -> str:
        return str(self._repo.revparse_single(ref).id)

    def commit_subject(self, commit: str) -> str:
        c = self._repo.revparse_single(commit)
        return c.message.split("\n", 1)[0]

    def commit_message(self, commit: str) -> str:
        c = self._repo.revparse_single(commit)
        return c.message


class DulwichBackend(SubprocessBackend):
    name = "dulwich"

    def __init__(self) -> None:
        from dulwich.repo import Repo

        try:
            pass
        except ImportError as exc:
            raise RuntimeError("dulwich not installed") from exc
        self._Repo = Repo
        self._repo = Repo.discover(os.getcwd())

    def is_repo(self) -> bool:
        return True

    def count_commits(self) -> int:
        return sum(1 for _ in self._repo.get_walker())

    def rev_parse(self, ref: str) -> str:
        return self._repo[ref.encode()].id.decode()

    def commit_subject(self, commit: str) -> str:
        c = self._repo[commit.encode()]
        return c.message.decode(errors="replace").split("\n", 1)[0]

    def commit_message(self, commit: str) -> str:
        c = self._repo[commit.encode()]
        return c.message.decode(errors="replace")


class PyGithubBackend(SubprocessBackend):
    name = "pygithub"

    def __init__(self) -> None:
        try:
            pass
        except ImportError as exc:
            raise RuntimeError("PyGithub not installed") from exc


_BACKEND_REGISTRY: dict[str, type[SubprocessBackend]] = {
    "subprocess": SubprocessBackend,
    "gitpython": GitPythonBackend,
    "libgit2": Libgit2Backend,
    "dulwich": DulwichBackend,
    "pygithub": PyGithubBackend,
}


def build_backend(name: str) -> SubprocessBackend:
    norm = name.lower()

    if norm == "subprocess":
        return SubprocessBackend()

    if norm == "typer":
        norm = "subprocess"
    if norm == "dulwitch":
        norm = "dulwich"

    cls = _BACKEND_REGISTRY.get(norm)
    if cls is None:
        return SubprocessBackend()

    try:
        return cls()
    except Exception as exc:
        print(f"warning: backend {name!r} unavailable ({exc}); using subprocess.", file=sys.stderr)
        return SubprocessBackend()


def squash_commits(backend: SubprocessBackend, count: int) -> bool:
    if count < 2:
        print(f"error: need at least 2 commits to squash, got {count}", file=sys.stderr)
        return False

    if not backend.is_repo():
        print("error: not inside a git repository", file=sys.stderr)
        return False

    total = backend.count_commits()
    if count > total:
        print(f"error: only {total} commit(s) available, cannot squash {count}", file=sys.stderr)
        return False

    todo: list[str] = []
    for i in range(count):
        h = backend.rev_parse(f"HEAD~{count - 1 - i}")
        subject = backend.commit_subject(h)
        action = "pick" if i == 0 else "squash"
        todo.append(f"{action} {h} {subject}")
    todo_content = "\n".join(todo) + "\n"

    ok, err = backend.rebase_interactive(count, todo_content)
    if not ok:
        print(f"error: rebase failed: {err}", file=sys.stderr)
        backend.abort_rebase()
        return False

    formatted = datetime.now(timezone.utc).strftime("%a,%d%b%Y%H:%M:%S%z")
    ok, err = backend.amend_date(formatted)
    if not ok:
        print(f"error: failed to amend commit date: {err}", file=sys.stderr)
        return False

    ok, err = backend.push_force_with_lease()
    if not ok:
        print(f"error: push failed: {err}", file=sys.stderr)
        return False

    return True


def main(argv: list[str] | None = None) -> int:

    _load_env_file()

    parser = argparse.ArgumentParser(description="Squash the last N commits into one and force-push.")
    parser.add_argument("count", nargs="?", type=int, default=3, help="Number of commits to squash (default: 3).")
    parser.add_argument(
        "-b",
        "--backend",
        default="subprocess",
        choices=["subprocess", "pygithub", "gitpython", "libgit2", "dulwich", "dulwitch", "typer"],
        help="Git backend (default: subprocess).",
    )
    args = parser.parse_args(argv)

    backend = build_backend(args.backend)
    ok = squash_commits(backend, args.count)

    if ok:
        print("pushed, done.")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
