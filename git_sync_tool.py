#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux/Android CLI tool that bulk-pulls, rebase-syncs, and publishes every Git repository under a directory tree, driving the git binary purely through subprocess calls.

## Goal
A single-file Python 3 CLI (Termux; typical roots are /sdcard or home project dirs) with three subcommands over a tree of git repositories:
- pull-all: run git pull --ff-only (or git restore . with --restore) in every repository found below ROOT.
- sync-branch: rebase the current branch of one repo onto the remote's main/master and push with --force-with-lease.
- publish: for every remote-less repo below ROOT, create a GitHub repository via the REST API and push it.
Non-destructive work needs no confirmation; anything that discards changes or rewrites history requires an explicit --yes (or --dry-run, which only reports). Exit 0 on success, 1 when repos failed/skipped or a step failed, 2 when a confirmation or token guard rejects the invocation.

## Interface
Module-level API (fully typed; from __future__ import annotations):
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive fnmatch walk built on os.scandir; skips symlinked entries, never follows symlinks, prunes skip_dirs (default _RGLIB_SKIP_DIRS); patterns containing a slash delegate to Path.rglob; unreadable directories are silently skipped.
- _RGLIB_SKIP_DIRS: the standard heavy-dir skip set (.git, .hg, .svn, __pycache__, tool caches, venvs, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).
- GITHUB_API: str = "https://api.github.com".
- run_git(repo: Path, *git_args: str, check: bool = True) -> subprocess.CompletedProcess[str]: run [git, -C, repo, ...args] capturing stdout/stderr as text; when check and returncode != 0 raise RuntimeError(stderr.strip() or "git <args> failed").
- git_out(repo: Path, *git_args: str) -> str | None: stripped stdout, or None on nonzero exit.
- find_repos(root: Path) -> list[Path]: [root] when root/.git exists, else the sorted unique parent directories of every .git found by rglob.
- is_clean(repo: Path) -> bool: git status --porcelain output is empty.
- cmd_pull_all / cmd_sync_branch / cmd_publish(args: argparse.Namespace) -> int: subcommand handlers registered as parser defaults under the attribute name "handler".
- read_dotenv_token() -> str | None: read ./.env; return the value of the GITHUB_TOKEN line (strip whitespace and surrounding double or single quotes), else None.
- github_request(token: str, method: str, url: str, payload: dict[str, object] | None = None) -> dict[str, object]: urllib.request call with headers Authorization: token, Accept: application/vnd.github+json, Content-Type: application/json; body json.dumps(payload) when payload given; 30 second timeout; parse the JSON response body (empty body yields an empty dict).
- build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int; entry raise SystemExit(main()).
CLI (default prog, description "Bulk git pull / sync / publish.", required subparsers with dest "command"):
- pull-all [root] (root type=Path, default current directory) with -r/--restore, -y/--yes, -n/--dry-run, all store_true.
- sync-branch [repo] (type=Path, default current directory) with -R/--remote (default "origin"), -Y/--yes, -n/--dry-run.
- publish [root] (type=Path, default current directory) with -p/--private, -n/--dry-run.

## Behavior & Invariants
pull-all: find repos under root; none prints "No git repositories found." and exits 0. Print "Found {n} repo(s); action: git pull" (or "git restore ."). --restore without --yes and without --dry-run prints an error to stderr and exits 2. Per repo: the label is the path relative to root when root is a parent, else the path itself; branch from rev-parse --abbrev-ref HEAD or "?". --dry-run prints "  would run in {label} [{branch}]: git {action}" and counts the repo as ok. Without --restore, a repo with no remote is skipped and counted as failed ("no remote configured"). Runs git pull --ff-only, or git restore . for --restore, with check=False; success prints the last stdout line (or "done"); failure records and prints the first 200 characters of stderr as FAILED. Ends with "Summary: {x} ok, {y} failed/skipped"; exits 1 if any failed/skipped else 0.
sync-branch: branch from rev-parse; failure means "Error: not a git repository." exit 1; dirty tree without --dry-run means "Error: working tree is dirty; commit or stash first." exit 1. Planned steps: fetch REMOTE; rebase --onto UPSTREAM HEAD HEAD --allow-unrelated-histories; push --force-with-lease REMOTE BRANCH:BRANCH. --dry-run prints "Would sync branch {branch!r} in {repo}:" plus each planned step (upstream shown as REMOTE/main|master) and exits 0 without needing --yes. Without --yes: "Error: sync-branch rewrites history; add --yes." exit 2. Real run: fetch; upstream is the first of REMOTE/master, REMOTE/main accepted by rev-parse --verify (neither exists -> error, exit 1); then rebase and push. On RuntimeError print "Sync failed: ..." plus a hint to run git rebase --abort, attempt rebase --abort best-effort, exit 1. Success prints "Synced {branch} onto {upstream} and pushed."
publish: token = env GITHUB_TOKEN, else read_dotenv_token(). Candidates are find_repos(root) filtered to repos with no remote; none prints "Every repo already has a remote; nothing to publish." exit 0. Missing token outside --dry-run: "Error: set GITHUB_TOKEN (env or .env)." exit 2. Username comes from GET /user (login field) when a token exists and not dry-run; otherwise the placeholder "?" appears in the printed URLs. Per repo (name = resolved directory name): --dry-run prints "  would create github repo {name!r} for {repo} and push to {url}" and continues; else POST /user/repos with {"name": name, "private": args.private}, git remote add origin https://github.com/{user}/{name}.git, push -u origin with the current branch (default "main"), print "  published {repo} -> {url} ({branch})". Per-repo RuntimeError/OSError prints "  failed {repo}: {exc}" to stderr; publish always exits 0.

## Constraints
Stdlib only: argparse, collections.abc, fnmatch, json, os, pathlib, subprocess, sys, typing, urllib.request (may be imported inside github_request). Keep the scandir-based rglob walker and the sorted-unique repo discovery. All git access flows through run_git/git_out; no third-party git library; github_request stays a thin stdlib REST helper. Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required; main guarded by if __name__ == "__main__".
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import TYPE_CHECKING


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


GITHUB_API: str = "https://api.github.com"


def run_git(repo: Path, *git_args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    """Run ``git -C repo ...`` capturing output."""

    proc = subprocess.run(["git", "-C", str(repo), *git_args], capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"git {' '.join(git_args)} failed")
    return proc


def git_out(repo: Path, *git_args: str) -> str | None:
    """Stripped stdout of a git command, or None on failure."""

    proc: subprocess.CompletedProcess[str] = run_git(repo, *git_args, check=False)
    return proc.stdout.strip() if proc.returncode == 0 else None


def find_repos(root: Path) -> list[Path]:
    """Every repo below *root* (the root itself included if it is one)."""
    if (root / ".git").exists():
        return [root]
    return sorted({p.parent for p in rglob(root, ".git")})


def is_clean(repo: Path) -> bool:
    """True when the working tree has no changes."""
    return (git_out(repo, "status", "--porcelain") or "") == ""


# -------------------------------------------------------------- pull-all
def cmd_pull_all(args: argparse.Namespace) -> int:
    """Pull (or restore) every repository below a root."""

    root: Path = args.root
    repos: list[Path] = find_repos(root)
    if not repos:
        print("No git repositories found.")
        return 0
    action: str = "restore ." if args.restore else "pull"
    if args.restore and not args.yes and not args.dry_run:
        print("Error: --restore discards local changes; add --yes (or --dry-run).", file=sys.stderr)
        return 2
    print(f"Found {len(repos)} repo(s); action: git {action}")
    ok: list[Path] = []
    failed: list[tuple[Path, str]] = []
    for repo in repos:
        label: object = repo.relative_to(root) if root in repo.parents else repo
        branch: str = git_out(repo, "rev-parse", "--abbrev-ref", "HEAD") or "?"
        if args.dry_run:
            print(f"  would run in {label} [{branch}]: git {action}")
            ok.append(repo)
            continue
        if not args.restore and git_out(repo, "remote") in (None, ""):
            failed.append((repo, "no remote configured"))
            print(f"  {label} [{branch}]: skipped (no remote)")
            continue
        command: list[str] = ["restore", "."] if args.restore else ["pull", "--ff-only"]
        proc: subprocess.CompletedProcess[str] = run_git(repo, *command, check=False)
        if proc.returncode == 0:
            ok.append(repo)
            note: str = (proc.stdout.strip().splitlines() or ["done"])[-1]
            print(f"  {label} [{branch}]: {note}")
        else:
            failed.append((repo, proc.stderr.strip()[:200]))
            print(f"  {label} [{branch}]: FAILED {proc.stderr.strip()[:200]}")
    print(f"\nSummary: {len(ok)} ok, {len(failed)} failed/skipped")
    return 1 if failed else 0


# ------------------------------------------------------------ sync-branch
def cmd_sync_branch(args: argparse.Namespace) -> int:
    """Rebase the current branch onto origin's main/master and push."""

    repo: Path = args.repo
    branch: str | None = git_out(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if branch is None:
        print("Error: not a git repository.", file=sys.stderr)
        return 1
    if not is_clean(repo) and not args.dry_run:
        print("Error: working tree is dirty; commit or stash first.", file=sys.stderr)
        return 1
    steps: list[list[str]] = [
        ["fetch", args.remote],
        ["rebase", "--onto", "@{upstream-target}", "@{head}", "HEAD", "--allow-unrelated-histories"],
        ["push", "--force-with-lease", args.remote, f"{branch}:{branch}"],
    ]
    if args.dry_run:
        print(f"Would sync branch {branch!r} in {repo}:")
        for step in steps:
            print(
                f"  git {' '.join(step)}".replace("@{upstream-target}", f"{args.remote}/main|master").replace(
                    "@{head}", "HEAD"
                )
            )
        return 0
    if not args.yes:
        print("Error: sync-branch rewrites history; add --yes.", file=sys.stderr)
        return 2
    try:
        run_git(repo, "fetch", args.remote)
        upstream: str | None = next(
            (
                ref
                for ref in (f"{args.remote}/master", f"{args.remote}/main")
                if git_out(repo, "rev-parse", "--verify", ref)
            ),
            None,
        )
        if upstream is None:
            print(f"Error: neither {args.remote}/master nor {args.remote}/main exists.", file=sys.stderr)
            return 1
        run_git(repo, "rebase", "--onto", upstream, "HEAD", "HEAD", "--allow-unrelated-histories")
        run_git(repo, "push", "--force-with-lease", args.remote, f"{branch}:{branch}")
    except RuntimeError as exc:
        print(f"Sync failed: {exc}\n(If a rebase is in progress: git -C {repo} rebase --abort)", file=sys.stderr)
        run_git(repo, "rebase", "--abort", check=False)
        return 1
    print(f"Synced {branch} onto {upstream} and pushed.")
    return 0


# ---------------------------------------------------------------- publish
def read_dotenv_token() -> str | None:
    """Minimal .env reader for GITHUB_TOKEN (no python-dotenv needed)."""

    env_path: Path = Path(".env")
    if not env_path.is_file():
        return None
    for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() == "GITHUB_TOKEN":
            return value.strip().strip('"').strip("'")
    return None


def github_request(token: str, method: str, url: str, payload: dict[str, object] | None = None) -> dict[str, object]:
    """Small GitHub REST helper returning the parsed JSON body."""

    import urllib.request

    data: bytes | None = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Authorization", f"token {token}")
    request.add_header("Accept", "application/vnd.github+json")
    request.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(request, timeout=30) as response:
        body: bytes = response.read()
        return json.loads(body.decode()) if body else {}


def cmd_publish(args: argparse.Namespace) -> int:
    """Create GitHub repos for local repos that lack a remote, then push."""

    token: str | None = os.environ.get("GITHUB_TOKEN") or read_dotenv_token()
    repos: list[Path] = [r for r in find_repos(args.root) if git_out(r, "remote") in (None, "")]
    if not repos:
        print("Every repo already has a remote; nothing to publish.")
        return 0
    if token is None and not args.dry_run:
        print("Error: set GITHUB_TOKEN (env or .env).", file=sys.stderr)
        return 2
    username: str = "?"
    if token is not None and not args.dry_run:
        me: dict[str, object] = github_request(token, "GET", f"{GITHUB_API}/user")
        username = str(me.get("login", "?"))
    for repo in repos:
        name: str = repo.resolve().name
        remote_url: str = f"https://github.com/{username}/{name}.git"
        if args.dry_run:
            print(f"  would create github repo {name!r} for {repo} and push to {remote_url}")
            continue
        try:
            github_request(token or "", "POST", f"{GITHUB_API}/user/repos", {"name": name, "private": args.private})
            run_git(repo, "remote", "add", "origin", remote_url)
            branch: str = git_out(repo, "rev-parse", "--abbrev-ref", "HEAD") or "main"
            run_git(repo, "push", "-u", "origin", branch)
            print(f"  published {repo} -> {remote_url} ({branch})")
        except (RuntimeError, OSError) as exc:
            print(f"  failed {repo}: {exc}", file=sys.stderr)
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="Bulk git pull / sync / publish.")
    sub = parser.add_subparsers(dest="command", required=True)
    pa = sub.add_parser("pull-all", help="git pull --ff-only in every repo below ROOT")
    pa.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    pa.add_argument("-r", "--restore", action="store_true", help="git restore . instead of pull")
    pa.add_argument("-y", "--yes", action="store_true", help="Confirm --restore")
    pa.add_argument("-n", "--dry-run", action="store_true")
    pa.set_defaults(handler=cmd_pull_all)
    sb = sub.add_parser("sync-branch", help="Rebase onto upstream main/master + force-with-lease")
    sb.add_argument("repo", nargs="?", type=Path, default=Path.cwd())
    sb.add_argument("-R", "--remote", default="origin")
    sb.add_argument("-Y", "--yes", action="store_true", help="Confirm the history rewrite")
    sb.add_argument("-n", "--dry-run", action="store_true")
    sb.set_defaults(handler=cmd_sync_branch)
    pu = sub.add_parser("publish", help="Create GitHub repos for remote-less local repos")
    pu.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    pu.add_argument("-p", "--private", action="store_true", help="Create private repos")
    pu.add_argument("-n", "--dry-run", action="store_true")
    pu.set_defaults(handler=cmd_publish)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
