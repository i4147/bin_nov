#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement ghrepo.py, a Termux CLI (prog ghrepo) that creates GitHub repositories and pushes the current directory to them, using the gh CLI when authenticated and falling back to the GitHub REST API with a token.

## Goal
Four subcommands: create (create a GitHub repo), push (init, commit and push the current directory), status (local repo state table), config (diagnostics table). gh-first with REST fallback. All user-facing output goes through rich; persistent logging goes to a loguru file sink.

## Interface
Constants: __version__ = "1.0.0"; DEFAULT_ENV_FILE = ~/.env; DEFAULT_GLOBAL_GITIGNORE = ~/.gitignore; DEFAULT_USERNAME = "i4147"; DEFAULT_GIT_USER = "i4147"; DEFAULT_GIT_EMAIL = "yesnacoc@gmail.com"; DEFAULT_BRANCH = "main"; DEFAULT_DESCRIPTION = "created with python"; LOG_DIR = ~/tmp/apps/ghrepo. Import-time side effects: LOG_DIR.mkdir(parents=True, exist_ok=True); logger.remove(); logger.add(LOG_DIR / "ghrepo.log", rotation="1 MB", retention="7 days", level="ERROR", format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {message}"); console = rich Console().

CLI: -V/--version action version printing "ghrepo {__version__}"; -v/--verbose store_true (adds a stderr DEBUG loguru sink). Subparsers dest "command", metavar COMMAND, required:
- create: positional name; -d/--description default DEFAULT_DESCRIPTION; mutually exclusive -p/--private (dest private, store_true) and --public (store_false), default private False; -a/--auto-init dest auto_init store_true; -t/--token default None; -e/--env-file dest env_file type Path default DEFAULT_ENV_FILE; -u/--username default DEFAULT_USERNAME.
- push: positional name nargs="?" default None; -b/--branch default DEFAULT_BRANCH; -m/--message default None; -r/--remote default "origin"; -P/--protocol choices (ssh, https) default "ssh"; mutually exclusive -R/--private and --public on dest private default False; -d/--description default None; -E/--existing choices (ask, merge, new, exit) default "merge"; -n/--no-gitignore; -N/--no-readme; -o/--no-commit; -O/--no-push (local-only); -U/--pull-rebase argparse.BooleanOptionalAction default True; -y/--yes; -t/--token; -e/--env-file; -u/--username; -g/--git-user default DEFAULT_GIT_USER; -G/--git-email default DEFAULT_GIT_EMAIL; -l/--global-gitignore type Path default DEFAULT_GLOBAL_GITIGNORE.
- status: no flags. - config: -e/--env-file.

Class GitHubClient: __init__(self, token: Optional[str], username: str) -> None; repo_exists(self, name: str) -> bool; create(self, name: str, description: str = "", private: bool = False, auto_init: bool = False) -> dict[str, Any]; _create_gh and _create_rest (same params as create); _default_payload(name: str) -> dict[str, Any]; _rest(method: str, path: str, payload: Optional[dict[str, Any]]) -> tuple[int, Any].

Functions: _run(cmd: list[str], cwd: Optional[Path] = None, check: bool = False) -> subprocess.CompletedProcess[str]; _git(args: list[str], cwd: Path, check: bool = False); _gh_available() -> bool; _gh_authed() -> bool; _is_git_repo(path: Path) -> bool; _init_repo(path: Path) -> None; _config_user(path: Path, user: str, email: str) -> None; _stage_all(path: Path) -> None; _commit(path: Path, message: str) -> bool; _current_branch(path: Path) -> str; _rename_branch(path: Path, new_name: str) -> None; _get_remote(path: Path, name: str) -> Optional[str]; _set_or_add_remote(path: Path, name: str, url: str) -> None; _push(path: Path, remote: str, branch: str) -> tuple[bool, str]; _pull_rebase(path: Path, remote: str, branch: str) -> None; _copy_gitignore(cwd: Path, source: Path) -> bool; _ensure_readme(cwd: Path, name: str) -> bool; _load_token_file(env_file: Path) -> Optional[str]; _prompt(text: str, default: Optional[str] = None) -> str; _build_client(token: Optional[str], env_file: Path, username: str) -> GitHubClient; _fail(msg: str, exc: Optional[Exception] = None) -> NoReturn; _cmd_create, _cmd_push, _cmd_status, _cmd_config (each (args) -> int); build_parser() -> argparse.ArgumentParser; main(argv: Optional[list[str]] = None) -> int.

## Behavior & Invariants
- Every git/gh call runs subprocess with text=True and capture_output=True. _is_git_repo checks for an existing .git entry. _commit returns False when git status --porcelain is empty, else commits and returns rc == 0. _current_branch falls back to "main" on empty output. _push returns (ok, stderr concatenated with stdout). _set_or_add_remote adds when missing, rewrites when different, no-op when equal. _pull_rebase runs git pull remote branch --rebase.
- _ensure_readme writes README.md via dh.atomic_write with content "# {name}" plus a "Repository initialized on {timestamp}" line, but only when the directory holds nothing besides .git and .gitignore entries and no README exists; returns whether it created one. _copy_gitignore copies only when the source exists and no target exists.
- _load_token_file parses KEY=VALUE lines, skipping blanks and hash comments, returning the GITHUB_TOKEN value stripped of surrounding quotes. _prompt appends " [default]" and a colon, strips input, and falls back to the default on empty input or EOFError. Token resolution order: --token, then the GITHUB_TOKEN env var, then the env file.
- GitHubClient.repo_exists: gh-authed means gh repo view user/name rc 0; otherwise a REST GET of /repos/{user}/{name} equal to 200 when a token exists; else False. create: when gh is authed, run gh repo create {name} --source . --remote origin --private or --public, plus --description when given and --add-readme when auto_init; nonzero rc raises RuntimeError with the stderr, and that failure falls back to REST when a token exists; with no auth at all raise RuntimeError "No GitHub auth available: run `gh auth login` or provide GITHUB_TOKEN". REST POST /user/repos: 201 returns the body; 422 (exists) returns a synthetic payload with name, html_url, clone_url, ssh_url built from the username and name; anything else raises RuntimeError "GitHub API {status}: {message}". _rest sends Authorization "token {token}", Accept application/vnd.github.v3+json, Content-Type only with payloads, and converts HTTPError bodies into (code, parsed json or message).
- _fail logs via loguru, prints a red cross line through rich, and raises SystemExit(1).
- push flow: git must be on PATH (else _fail). Default repo name is the cwd basename; default commit message "Auto-commit: %Y-%m-%d %H:%M:%S". Existing repo handling per --existing: exit returns 0 immediately; new requires a name (with --yes and no name this is a hard failure, otherwise an interactive prompt); ask prompts "1=merge 2=new 3=exit" only on a tty and without --yes. A fresh repo gets git init plus user.name/user.email config. The global .gitignore is copied unless disabled, README created unless disabled, and unless --no-commit everything is staged and committed ("Nothing to commit" when clean). The branch is renamed with branch -M when it differs from --branch. --no-push stops here with a local-only success. The GitHub repo is created when missing (auto_init always False during push). Remote URL git@github.com:{user}/{name}.git for ssh, https://github.com/{user}/{name}.git for https. Push -u; on rejection whose error mentions non-fast-forward, fetch first, rejected, or remote contains work, and when pull-rebase is enabled, pull --rebase then retry once; persistent failure calls _fail with the first 300 error characters. Success prints a rich Panel with the repo URL.
- status prints a rich Table with Path, Git (initialized or not), Branch, Remote origin, Dirty (porcelain). config prints a Table with Version, Env file, Token presence, gh CLI path, gh authed, git path, Log file path.
- main: handlers run via args.func(args); their int returns are ignored and main returns 0, with failures signaled only by _fail/SystemExit; unexpected exceptions log with logger.exception, print a red "Unexpected error" line, and exit 1; SystemExit propagates unchanged.

## Constraints

- Stdlib: argparse, datetime, json, os, pathlib, shutil, subprocess, sys, typing, urllib (error/request).
- Third-party as used: dh.atomic_write(path, data) writes the file (README creation); loguru logger (warning/error/exception, file sink); rich Console, Panel.fit, Table with markup strings.
"""

from __future__ import annotations
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, NoReturn, Optional
import urllib.error
import urllib.request

from dh import atomic_write
from loguru import logger
from rich.console import Console


__version__: str = "1.0.0"

DEFAULT_ENV_FILE = Path.home() / ".env"
DEFAULT_GLOBAL_GITIGNORE = Path.home() / ".gitignore"
DEFAULT_USERNAME: str = "i4147"
DEFAULT_GIT_USER: str = "i4147"
DEFAULT_GIT_EMAIL: str = "yesnacoc@gmail.com"
DEFAULT_BRANCH: str = "main"
DEFAULT_DESCRIPTION: str = "created with python"

LOG_DIR = Path.home() / "tmp" / "apps" / "ghrepo"
LOG_DIR.mkdir(parents=True, exist_ok=True)
logger.remove()
logger.add(
    LOG_DIR / "ghrepo.log",
    rotation="1 MB",
    retention="7 days",
    level="ERROR",
    format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {message}",
)

console = Console()


def _run(cmd: list[str], cwd: Optional[Path] = None, check: bool = False) -> subprocess.CompletedProcess[str]:

    return subprocess.run(cmd, cwd=str(cwd) if cwd else None, text=True, capture_output=True, check=check)


def _git(args: list[str], cwd: Path, check: bool = False) -> subprocess.CompletedProcess[str]:
    return _run(["git", *args], cwd=cwd, check=check)


def _gh_available() -> bool:

    return shutil.which("gh") is not None


def _gh_authed() -> bool:
    return _gh_available() and _run(["gh", "auth", "status"]).returncode == 0


def _is_git_repo(path: Path) -> bool:
    return (path / ".git").exists()


def _init_repo(path: Path) -> None:
    _git(["init"], path)


def _config_user(path: Path, user: str, email: str) -> None:
    _git(["config", "user.name", user], path)
    _git(["config", "user.email", email], path)


def _stage_all(path: Path) -> None:
    _git(["add", "-A"], path)


def _commit(path: Path, message: str) -> bool:
    if not _git(["status", "--porcelain"], path).stdout.strip():
        return False
    return _git(["commit", "-m", message], path).returncode == 0


def _current_branch(path: Path) -> str:
    return _git(["branch", "--show-current"], path).stdout.strip() or "main"


def _rename_branch(path: Path, new_name: str) -> None:
    _git(["branch", "-M", new_name], path)


def _get_remote(path: Path, name: str) -> Optional[str]:
    r = _git(["remote", "get-url", name], path)
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def _set_or_add_remote(path: Path, name: str, url: str) -> None:
    existing = _get_remote(path, name)
    if existing is None:
        _git(["remote", "add", name, url], path)
    elif existing != url:
        _git(["remote", "set-url", name, url], path)


def _push(path: Path, remote: str, branch: str) -> tuple[bool, str]:
    r = _git(["push", "-u", remote, branch], path)
    return r.returncode == 0, (r.stderr or "") + (r.stdout or "")


def _pull_rebase(path: Path, remote: str, branch: str) -> None:
    _git(["pull", remote, branch, "--rebase"], path)


def _copy_gitignore(cwd: Path, source: Path) -> bool:

    target = cwd / ".gitignore"
    if source.exists() and not target.exists():
        shutil.copy2(source, target)
        return True
    return False


def _ensure_readme(cwd: Path, name: str) -> bool:

    if any(p.name not in {".git", ".gitignore"} for p in cwd.iterdir()):
        return False
    readme = cwd / "README.md"
    if readme.exists():
        return False
    atomic_write(readme, f"# {name}\nRepository initialized on {datetime.now():%Y-%m-%d %H:%M:%S}\n")
    return True


def _load_token_file(env_file: Path) -> Optional[str]:
    if not env_file.exists():
        return None
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        if key.strip() == "GITHUB_TOKEN":
            return val.strip().strip('"').strip("'")
    return None


def _prompt(text: str, default: Optional[str] = None) -> str:

    suffix = f" [{default}]" if default is not None else ""
    try:
        raw = input(f"{text}{suffix}: ")
    except EOFError:
        return default if default is not None else ""
    return raw.strip() or (default if default is not None else "")


class GitHubClient:
    def __init__(self, token: Optional[str], username: str) -> None:
        self.token = token
        self.username = username

    def repo_exists(self, name: str) -> bool:
        if _gh_authed():
            return _run(["gh", "repo", "view", f"{self.username}/{name}"]).returncode == 0
        if self.token:
            status, _ = self._rest("GET", f"/repos/{self.username}/{name}", None)
            return status == 200
        return False

    def create(
        self, name: str, description: str = "", private: bool = False, auto_init: bool = False
    ) -> dict[str, Any]:
        if _gh_authed():
            try:
                return self._create_gh(name, description, private, auto_init)
            except RuntimeError as exc:
                logger.warning(f"gh create failed, falling back to REST: {exc}")
        if self.token:
            return self._create_rest(name, description, private, auto_init)
        msg = "No GitHub auth available: run `gh auth login` or provide GITHUB_TOKEN"
        raise RuntimeError(msg)

    def _create_gh(self, name: str, description: str, private: bool, auto_init: bool) -> dict[str, Any]:
        cmd = [
            "gh",
            "repo",
            "create",
            name,
            "--source",
            ".",
            "--remote",
            "origin",
            "--private" if private else "--public",
        ]
        if description:
            cmd.extend(["--description", description])
        if auto_init:
            cmd.append("--add-readme")
        r = _run(cmd)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip() or "gh repo create failed")
        return self._default_payload(name)

    def _create_rest(self, name: str, description: str, private: bool, auto_init: bool) -> dict[str, Any]:
        payload = {"name": name, "description": description, "private": private, "auto_init": auto_init}
        status, data = self._rest("POST", "/user/repos", payload)
        if status == 201:
            return data
        if status == 422:
            return self._default_payload(name)
        msg = f"GitHub API {status}: {data.get('message', 'unknown')}"
        raise RuntimeError(msg)

    def _default_payload(self, name: str) -> dict[str, Any]:
        base = f"https://github.com/{self.username}/{name}"
        return {
            "name": name,
            "html_url": base,
            "clone_url": f"{base}.git",
            "ssh_url": f"git@github.com:{self.username}/{name}.git",
        }

    def _rest(self, method: str, path: str, payload: Optional[dict[str, Any]]) -> tuple[int, Any]:

        url = f"https://api.github.com{path}"
        data = json.dumps(payload).encode() if payload else None
        req = urllib.request.Request(url, method=method, data=data)
        req.add_header("Authorization", f"token {self.token}")
        req.add_header("Accept", "application/vnd.github.v3+json")
        if payload:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            body = exc.read().decode()
            try:
                parsed = json.loads(body)
            except json.JSONDecodeError:
                parsed = {"message": body}
            return exc.code, parsed


def _build_client(token: Optional[str], env_file: Path, username: str) -> GitHubClient:

    resolved = token or os.environ.get("GITHUB_TOKEN") or _load_token_file(env_file)
    return GitHubClient(resolved, username)


def _fail(msg: str, exc: Optional[Exception] = None) -> NoReturn:
    logger.error(f"{msg}: {exc}" if exc is not None else msg)
    console.print(f"[red]✗ {msg}[/red]")
    raise SystemExit(1)


def _cmd_create(args: argparse.Namespace) -> int:

    from rich.panel import Panel

    client = _build_client(args.token, args.env_file, args.username)
    try:
        data = client.create(args.name, args.description, args.private, args.auto_init)
    except RuntimeError as exc:
        _fail("Failed to create repository", exc)
    console.print(
        Panel.fit(
            f"[bold]Name:[/bold]  {data['name']}\n"
            f"[bold]URL:[/bold]   {data.get('html_url', '')}\n"
            f"[bold]Clone:[/bold] {data.get('clone_url', data.get('ssh_url', ''))}",
            title="✓ Repository created",
            border_style="green",
        )
    )
    return 0


def _cmd_push(args: argparse.Namespace) -> int:

    from rich.panel import Panel

    name: Optional[str] = args.name
    branch: str = args.branch
    message: Optional[str] = args.message
    remote: str = args.remote
    protocol: str = args.protocol
    private: bool = args.private
    description: Optional[str] = args.description
    existing: str = args.existing
    no_gitignore: bool = args.no_gitignore
    no_readme: bool = args.no_readme
    no_commit: bool = args.no_commit
    no_push: bool = args.no_push
    pull_rebase: bool = args.pull_rebase
    yes: bool = args.yes
    token: Optional[str] = args.token
    env_file: Path = args.env_file
    username: str = args.username
    git_user: str = args.git_user
    git_email: str = args.git_email
    global_gitignore: Path = args.global_gitignore

    if not shutil.which("git"):
        _fail("git is not installed")

    cwd = Path.cwd()
    repo_name = name or cwd.name
    msg = message or datetime.now().strftime("Auto-commit: %Y-%m-%d %H:%M:%S")
    client = _build_client(token, env_file, username)

    console.rule(f"[bold]ghrepo push → {repo_name}[/bold]")

    if _is_git_repo(cwd):
        if existing == "exit":
            console.print("[yellow]• Repository exists (--existing=exit)[/yellow]")
            return 0
        if existing == "new":
            if not name and yes:
                _fail("--existing=new requires --name when --yes is set")
            if not name:
                new_name = _prompt("New repository name").strip()
                if not new_name:
                    _fail("Repository name cannot be empty")
                repo_name = new_name
        elif existing == "ask" and not yes and sys.stdin.isatty():
            console.print("[yellow]• Git repo already exists.[/yellow]")
            choice = _prompt("1=merge  2=new  3=exit", default="1")
            if choice == "3":
                return 0
            if choice == "2":
                new_name = _prompt("New repository name").strip()
                if not new_name:
                    _fail("Repository name cannot be empty")
                repo_name = new_name
        console.print(f"[dim]• Using existing git repo ({repo_name})[/dim]")
    else:
        _init_repo(cwd)
        _config_user(cwd, git_user, git_email)
        console.print("[green]✓ Initialized git repository[/green]")

    if not no_gitignore and _copy_gitignore(cwd, global_gitignore.expanduser()):
        console.print("[green]✓ Copied .gitignore[/green]")

    if not no_readme and _ensure_readme(cwd, repo_name):
        console.print("[green]✓ Created README.md[/green]")

    if not no_commit:
        _stage_all(cwd)
        if _commit(cwd, msg):
            console.print(f"[green]✓ Committed: {msg}[/green]")
        else:
            console.print("[yellow]• Nothing to commit[/yellow]")

    current = _current_branch(cwd)
    if current and current != branch:
        _rename_branch(cwd, branch)
        console.print(f"[green]✓ Renamed branch {current} → {branch}[/green]")

    if no_push:
        console.print("[green]✓ Local-only mode (--no-push)[/green]")
        return 0

    try:
        if not client.repo_exists(repo_name):
            client.create(repo_name, description or DEFAULT_DESCRIPTION, private, auto_init=False)
            console.print(f"[green]✓ Created GitHub repo {username}/{repo_name}[/green]")
        else:
            console.print(f"[green]✓ Repo exists: {username}/{repo_name}[/green]")
    except RuntimeError as exc:
        _fail("Failed to create GitHub repository", exc)

    url = (
        f"git@github.com:{username}/{repo_name}.git"
        if protocol == "ssh"
        else f"https://github.com/{username}/{repo_name}.git"
    )
    _set_or_add_remote(cwd, remote, url)
    console.print(f"[green]✓ Remote {remote}: {url}[/green]")

    console.print(f"[dim]• Pushing {branch} → {remote}...[/dim]")
    ok, err = _push(cwd, remote, branch)
    if (
        not ok
        and pull_rebase
        and any(s in err for s in ("non-fast-forward", "fetch first", "rejected", "remote contains work"))
    ):
        console.print("[yellow]• Pulling with rebase...[/yellow]")
        _pull_rebase(cwd, remote, branch)
        ok, err = _push(cwd, remote, branch)
    if not ok:
        _fail(f"Push failed: {err.strip()[:300]}")

    console.print(
        Panel.fit(
            f"[bold]https://github.com/{username}/{repo_name}[/bold]", title="✓ Pushed to GitHub", border_style="green"
        )
    )
    return 0


def _cmd_status(args: argparse.Namespace) -> int:

    from rich.table import Table

    cwd = Path.cwd()
    table = Table(title="Repository status")
    table.add_column("Key", style="cyan")
    table.add_column("Value")
    table.add_row("Path", str(cwd))
    if not _is_git_repo(cwd):
        table.add_row("Git", "[red]not initialized[/red]")
        console.print(table)
        return 0
    table.add_row("Git", "[green]initialized[/green]")
    table.add_row("Branch", _current_branch(cwd))
    table.add_row("Remote origin", _get_remote(cwd, "origin") or "[dim](none)[/dim]")
    dirty = bool(_git(["status", "--porcelain"], cwd).stdout.strip())
    table.add_row("Dirty", "[yellow]yes[/yellow]" if dirty else "[green]no[/green]")
    console.print(table)
    return 0


def _cmd_config(args: argparse.Namespace) -> int:

    from rich.table import Table

    env_file: Path = args.env_file
    git_bin = shutil.which("git")
    gh_bin = shutil.which("gh")
    token = _load_token_file(env_file) or os.environ.get("GITHUB_TOKEN")
    table = Table(title="Configuration")
    table.add_column("Key", style="cyan")
    table.add_column("Value")
    table.add_row("Version", __version__)
    table.add_row("Env file", str(env_file))
    table.add_row("Token", "[green]✓ set[/green]" if token else "[red]✗ missing[/red]")
    table.add_row("gh CLI", f"[green]✓ {gh_bin}[/green]" if gh_bin else "[red]✗ not found[/red]")
    table.add_row("gh authed", "[green]✓[/green]" if _gh_authed() else "[red]✗[/red]")
    table.add_row("git", f"[green]✓ {git_bin}[/green]" if git_bin else "[red]✗ not found[/red]")
    table.add_row("Log file", str(LOG_DIR / "ghrepo.log"))
    console.print(table)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ghrepo",
        description=(
            "Create, push and maintain GitHub repositories from the command line. "
            "Uses the gh CLI when available and falls back to the REST API with a token "
            "from --token or an env file."
        ),
    )
    parser.add_argument("-V", "--version", action="version", version=f"ghrepo {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging to stderr")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    sub.required = True

    p = sub.add_parser("create", help="Create a new GitHub repository")
    p.add_argument("name", help="Repository name")
    p.add_argument("-d", "--description", default=DEFAULT_DESCRIPTION, help="Repo description")
    vis = p.add_mutually_exclusive_group()
    vis.add_argument("-p", "--private", dest="private", action="store_true", help="Visibility: private")
    vis.add_argument("--public", dest="private", action="store_false", help="Visibility: public")
    p.set_defaults(private=False)
    p.add_argument("-a", "--auto-init", dest="auto_init", action="store_true", help="Initialize with README")
    p.add_argument("-t", "--token", default=None, help="GitHub API token (or GITHUB_TOKEN env var)")
    p.add_argument("-e", "--env-file", dest="env_file", type=Path, default=DEFAULT_ENV_FILE, help="Env file path")
    p.add_argument("-u", "--username", default=DEFAULT_USERNAME, help="GitHub username")
    p.set_defaults(func=_cmd_create)

    p = sub.add_parser("push", help="Init, commit and push the current directory to GitHub")
    p.add_argument("name", nargs="?", default=None, help="Repo name (default: cwd basename)")
    p.add_argument("-b", "--branch", default=DEFAULT_BRANCH, help="Branch name")
    p.add_argument("-m", "--message", default=None, help="Commit message")
    p.add_argument("-r", "--remote", default="origin", help="Remote name")
    p.add_argument("-P", "--protocol", choices=("ssh", "https"), default="ssh", help="URL protocol")
    vis = p.add_mutually_exclusive_group()
    vis.add_argument("-R", "--private", dest="private", action="store_true", help="Visibility: private")
    vis.add_argument("--public", dest="private", action="store_false", help="Visibility: public")
    p.set_defaults(private=False)
    p.add_argument("-d", "--description", default=None, help="Repo description")
    p.add_argument(
        "-E",
        "--existing",
        choices=("ask", "merge", "new", "exit"),
        default="merge",
        help="Behavior when a git repo already exists",
    )
    p.add_argument("-n", "--no-gitignore", dest="no_gitignore", action="store_true", help="Skip copying ~/.gitignore")
    p.add_argument("-N", "--no-readme", dest="no_readme", action="store_true", help="Skip auto README creation")
    p.add_argument("-o", "--no-commit", dest="no_commit", action="store_true", help="Skip commit step")
    p.add_argument(
        "-O", "--no-push", dest="no_push", action="store_true", help="Local-only: skip remote creation and push"
    )
    p.add_argument(
        "-U",
        "--pull-rebase",
        dest="pull_rebase",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Auto-rebase on push rejection",
    )
    p.add_argument("-y", "--yes", action="store_true", help="Non-interactive mode")
    p.add_argument("-t", "--token", default=None, help="GitHub API token (or GITHUB_TOKEN env var)")
    p.add_argument("-e", "--env-file", dest="env_file", type=Path, default=DEFAULT_ENV_FILE, help="Env file path")
    p.add_argument("-u", "--username", default=DEFAULT_USERNAME, help="GitHub username")
    p.add_argument("-g", "--git-user", dest="git_user", default=DEFAULT_GIT_USER, help="git user.name")
    p.add_argument("-G", "--git-email", dest="git_email", default=DEFAULT_GIT_EMAIL, help="git user.email")
    p.add_argument(
        "-l",
        "--global-gitignore",
        dest="global_gitignore",
        type=Path,
        default=DEFAULT_GLOBAL_GITIGNORE,
        help="Path to global .gitignore",
    )
    p.set_defaults(func=_cmd_push)

    p = sub.add_parser("status", help="Show local repository status")
    p.set_defaults(func=_cmd_status)

    p = sub.add_parser("config", help="Show configuration")
    p.add_argument("-e", "--env-file", dest="env_file", type=Path, default=DEFAULT_ENV_FILE, help="Env file path")
    p.set_defaults(func=_cmd_config)

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.verbose:
            logger.add(sys.stderr, level="DEBUG", format="<level>{level}</level> | {message}")
        args.func(args)
        return 0
    except SystemExit:
        raise
    except Exception as exc:
        logger.exception("Unexpected failure")
        console.print(f"[red]✗ Unexpected error: {exc}[/red]")
        raise SystemExit(1) from exc


if __name__ == "__main__":
    raise SystemExit(main())
