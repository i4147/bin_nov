#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI that turns the current folder into a GitHub repository: it loads the token from the environment or the home .env file, validates the folder, creates the repo through the GitHub REST API when needed, wires the git remote, commits everything and pushes the main branch.

## Goal
From any project directory run nr to publish it under your GitHub account: token discovery, repo-name validation, repo creation (public by default, private with -p), ~/.gitignore seeding, git initialization with branch main, initial commit and push. Existing repos are reused; an existing remote pointing at another account triggers a confirmation.

## Interface
Constants: ENV_FILE is the .env file in the home directory; GITHUB_API_BASE is https://api.github.com; GIT_LOCAL_TIMEOUT 30; GIT_NETWORK_TIMEOUT 600; HTTP_TIMEOUT 15; DEFAULT_BRANCH main; DEFAULT_COMMIT_MSG "Initial commit". SESSION is a module-level requests.Session built by _build_session: a urllib3 Retry with total 3, backoff factor 0.5, status_forcelist (500, 502, 503, 504, 429), allowed methods GET and POST, raise_on_status False, mounted on https via HTTPAdapter. Module-global _CURRENT_USER_CACHE caches the authenticated login. Logging is loguru configured at import time: default sink removed, a stderr sink added with a level-padded format and level taken from the LOG_LEVEL environment variable uppercased, defaulting to INFO.

Functions:
- _build_session() -> requests.Session (as above; adapters imported lazily).
- _gh_headers(token: str) -> dict: Authorization "token X", Accept "application/vnd.github.v3+json", User-Agent "gh-create-repo/1.0".
- load_github_token() -> str. Non-empty GITHUB_TOKEN environment variable wins; otherwise the .env file must exist (FileNotFoundError explaining how to create it); UTF-8 read failure becomes RuntimeError; scan lines skipping blanks and hash comments, drop a leading export keyword, match lines starting with GITHUB_TOKEN=, strip whitespace and surrounding single or double quotes from the value; empty value raises ValueError; no match raises ValueError "GITHUB_TOKEN not found in ~/.env".
- get_current_user_login(token: str) -> str. GET /user with a 15 second timeout; connection failure becomes RuntimeError; status 401 raises ValueError about an invalid or expired token; any other non-200 raises requests.RequestException "GitHub API error {code}: {body truncated to 200 chars}"; a missing login raises ValueError; success logs the login, caches it and returns it.
- create_github_repo(repo_name: str, token: str, user_login: str, private: bool = False, description: Optional[str] = None) -> str. POST /user/repos with name, private and optional description; 201 returns the ssh_url falling back to clone_url; 422 logs a warning that the repo already exists and returns the ssh URL git@github.com:user/repo.git; 401 and 403 raise ValueError with explanatory text (token invalid; rate limit or insufficient scopes); other statuses raise RequestException with the truncated body.
- run_git_command(cmd: list, cwd: Optional[Path] = None, check: bool = True, timeout: Optional[int] = None) -> tuple[str, int]. subprocess.run capturing text output with GIT_LOCAL_TIMEOUT default; missing git binary raises RuntimeError "Command not found: git (is git installed and on PATH?)"; expiry raises RuntimeError naming the timeout and command; with check enabled a nonzero return code raises RuntimeError embedding the command and stderr (or stdout, or the text "(no output)"); returns stripped stdout and the return code.
- is_git_repo(cwd: Path) -> bool: a .git entry exists.
- get_remote_url(cwd: Path, remote: str = "origin") -> Optional[str]: git config --get remote.origin.url without check; None when it fails or is empty.
- parse_github_url(url: str) -> tuple[str, str]: accepts ssh form git@github.com:owner/repo with optional .git or trailing slash, and http or https form with optional user@ prefix; otherwise ValueError "Not a GitHub remote URL: X".
- validate_repo_name(name: str) -> None: rejects empty, longer than 100 characters, dot and dotdot, leading dot, trailing .git and anything outside letters, digits, dot, hyphen, underscore, each with a specific ValueError message.
- copy_gitignore(cwd: Path) -> None: missing ~/.gitignore logs a warning and skips; an existing local .gitignore is preserved; otherwise copy2 and log success; OSError becomes RuntimeError.
- _warn_if_missing_identity(cwd: Path) -> None: warns with fix instructions when git user.name or user.email is unset.
- initialize_git_repo(cwd: Path, remote_url: str) -> None: init with -b main when not a repo, falling back to plain init plus symbolic-ref HEAD to refs/heads/main; identity warning; then remote add origin, or remote set-url when a different URL exists, or an already-set notice when identical.
- commit_and_push(cwd: Path, commit_message: str = DEFAULT_COMMIT_MSG) -> None: seed HEAD to refs/heads/main when unborn; git add -A; porcelain status; an empty status with no HEAD raises RuntimeError about an empty repository; commit only when there are staged changes; rename the current branch to main via branch -M when needed; push -u origin main with the network timeout, logging troubleshoot advice (registered SSH key or gh auth login) and re-raising on failure.
- _sanity_check_environment(cwd: Path) -> Optional[int]: returns 1 with an error log when git is not on PATH, when cwd is the home directory, when cwd is the filesystem root, or when cwd is not writable; None otherwise.
- main() -> int.

## Behavior & Invariants
CLI: description "Create and push a new GitHub repo from current folder contents.", RawDescriptionHelpFormatter, epilog listing four example invocations with the literal placeholder for prog. Flags: -n/--name (default None, meaning the current directory name); -p/--private store_true; -d/--description default None; -m/--message default "Initial commit"; -y/--yes store_true; -f/--force store_true (both skip confirmation prompts); -N/--no-gitignore store_true. Non-interactive mode is -y, or -f, or stdin not attached to a tty. Flow: sanity checks first; token and login lookup; name validation; gitignore copy unless -N; if a git repo already exists, its origin decides: a GitHub remote owned by the current user (case-insensitive) proceeds unchanged; a foreign owner warns and, interactively, asks "Remove remote and create a new repo in your account? [y/N]:" where anything other than y aborts with exit 1 (non-interactive keeps the remote); a non-GitHub remote is left alone and no new repo is created. Without a usable remote the repo is created via the API and git is initialized against the returned URL. Finally commit and push, then log the https URL parsed from the remote (falling back to user plus repo name). Exit codes: 0 success, 1 for every handled failure class (configuration, network, runtime, unexpected) with distinct error labels, 130 on KeyboardInterrupt.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python" with from __future__ import annotations. Third-party: loguru (module-level stderr sink, brace formatting with color tags), requests with urllib3 Retry semantics as described. Stdlib: argparse, os, pathlib, re, shutil, subprocess, sys, typing. Keep the session-level retry policy, the module-level user cache, and the timeouts as constants; all git interaction must go through run_git_command.

## Spec Gaps
The exact wording of every log line is representative, not byte-for-byte; preserve message intent (each failure class prints its own prefix such as Configuration error, Network/GitHub API error, Unexpected error) rather than exact text.
"""

from __future__ import annotations
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import TYPE_CHECKING, Optional

from loguru import logger
import requests


ENV_FILE = Path.home() / ".env"
GITHUB_API_BASE: str = "https://api.github.com"
GIT_LOCAL_TIMEOUT: int = 30
GIT_NETWORK_TIMEOUT: int = 600
HTTP_TIMEOUT: int = 15
DEFAULT_BRANCH: str = "main"
DEFAULT_COMMIT_MSG: str = "Initial commit"
logger.remove()
logger.add(
    sys.stderr,
    format="<level>{level: <8}</level> | <level>{message}</level>",
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
)


def _build_session() -> requests.Session:

    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry

    session = requests.Session()
    retries = Retry(
        total=3,
        backoff_factor=0.5,
        status_forcelist=(500, 502, 503, 504, 429),
        allowed_methods=frozenset(["GET", "POST"]),
        raise_on_status=False,
    )
    session.mount("https://", HTTPAdapter(max_retries=retries))
    return session


SESSION = _build_session()


def _gh_headers(token: str) -> dict:
    return {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github.v3+json",
        "User-Agent": "gh-create-repo/1.0",
    }


def load_github_token() -> str:

    env_token = os.environ.get("GITHUB_TOKEN", "").strip()
    if env_token:
        logger.info("Using GITHUB_TOKEN from environment")
        return env_token
    if not ENV_FILE.exists():
        msg = f"~/.env not found at {ENV_FILE}. Create it with GITHUB_TOKEN=<token>, or export GITHUB_TOKEN."
        raise FileNotFoundError(msg)
    try:
        content = ENV_FILE.read_text(encoding="utf-8")
    except OSError as e:
        msg = f"Could not read {ENV_FILE}: {e}"
        raise RuntimeError(msg) from e
    for raw in content.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        if line.startswith("GITHUB_TOKEN="):
            token = line.split("=", 1)[1].strip().strip("\"'")
            if not token:
                msg = "GITHUB_TOKEN is empty in ~/.env"
                raise ValueError(msg)
            logger.info("Loaded GITHUB_TOKEN from ~/.env")
            return token
    msg = "GITHUB_TOKEN not found in ~/.env"
    raise ValueError(msg)


_CURRENT_USER_CACHE: Optional[str] = None


def get_current_user_login(token: str) -> str:

    global _CURRENT_USER_CACHE
    if _CURRENT_USER_CACHE:
        return _CURRENT_USER_CACHE
    try:
        r = SESSION.get(f"{GITHUB_API_BASE}/user", headers=_gh_headers(token), timeout=HTTP_TIMEOUT)
    except requests.RequestException as e:
        msg = f"Could not reach GitHub API: {e}"
        raise RuntimeError(msg) from e
    if r.status_code == 401:
        msg = "GitHub token is invalid or expired (401)."
        raise ValueError(msg)
    if r.status_code != 200:
        msg = f"GitHub API error {r.status_code}: {r.text[:200]}"
        raise requests.RequestException(msg)
    login = r.json().get("login")
    if not login:
        msg = "Could not determine GitHub login from /user"
        raise ValueError(msg)
    logger.info(f"Authenticated as GitHub user: {login}")
    _CURRENT_USER_CACHE = login
    return login


def create_github_repo(
    repo_name: str, token: str, user_login: str, private: bool = False, description: Optional[str] = None
) -> str:

    payload: dict = {"name": repo_name, "private": private}
    if description:
        payload["description"] = description
    r = SESSION.post(f"{GITHUB_API_BASE}/user/repos", headers=_gh_headers(token), json=payload, timeout=HTTP_TIMEOUT)
    if r.status_code == 201:
        data = r.json()
        logger.info(f"✓ Created GitHub repo: {data['full_name']}")
        return data.get("ssh_url") or data["clone_url"]
    if r.status_code == 422:
        logger.warning(f"Repo '{user_login}/{repo_name}' already exists on GitHub — reusing it.")
        return f"git@github.com:{user_login}/{repo_name}.git"
    if r.status_code == 401:
        msg = "Invalid GitHub token (401 Unauthorized)."
        raise ValueError(msg)
    if r.status_code == 403:
        msg = f"GitHub API forbidden (rate limit or insufficient scopes): {r.text[:200]}"
        raise ValueError(msg)
    msg = f"GitHub API error {r.status_code}: {r.text[:200]}"
    raise requests.RequestException(msg)


def run_git_command(
    cmd: list, cwd: Optional[Path] = None, check: bool = True, timeout: Optional[int] = None
) -> tuple[str, int]:

    timeout = timeout or GIT_LOCAL_TIMEOUT
    try:
        result = subprocess.run(cmd, cwd=cwd or Path.cwd(), capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as e:
        msg = f"Command not found: {cmd[0]} (is git installed and on PATH?)"
        raise RuntimeError(msg) from e
    except subprocess.TimeoutExpired as e:
        msg = f"Command timed out after {timeout}s: {' '.join(cmd)}"
        raise RuntimeError(msg) from e
    stdout = (result.stdout or "").strip()
    stderr = (result.stderr or "").strip()
    if check and result.returncode != 0:
        detail = stderr or stdout or "(no output)"
        msg = f"Command failed ({result.returncode}): {' '.join(cmd)}\n{detail}"
        raise RuntimeError(msg)
    return stdout, result.returncode


def is_git_repo(cwd: Path) -> bool:
    return (cwd / ".git").exists()


def get_remote_url(cwd: Path, remote: str = "origin") -> Optional[str]:
    url, rc = run_git_command(["git", "config", "--get", f"remote.{remote}.url"], cwd, check=False)
    return url if rc == 0 and url else None


_GH_SSH_RE = re.compile(r"^git@github\.com:([^/]+)/(.+?)(?:\.git)?/?$")
_GH_HTTPS_RE = re.compile(r"^https?://(?:[^@/]+@)?github\.com/([^/]+)/(.+?)(?:\.git)?/?$")


def parse_github_url(url: str) -> tuple[str, str]:
    for rx in (_GH_SSH_RE, _GH_HTTPS_RE):
        m = rx.match(url)
        if m:
            return m.group(1), m.group(2)
    msg = f"Not a GitHub remote URL: {url}"
    raise ValueError(msg)


def validate_repo_name(name: str) -> None:
    if not name:
        msg = "Repository name is empty"
        raise ValueError(msg)
    if len(name) > 100:
        msg = f"Repository name too long ({len(name)} > 100)"
        raise ValueError(msg)
    if name in (".", ".."):
        msg = "Repository name cannot be '.' or '..'"
        raise ValueError(msg)
    if name.startswith("."):
        msg = "Repository name cannot start with '.'"
        raise ValueError(msg)
    if name.endswith(".git"):
        msg = "Repository name cannot end with '.git'"
        raise ValueError(msg)
    if not re.fullmatch(r"[A-Za-z0-9._-]+", name):
        msg = f"Invalid repo name '{name}': use only letters, digits, '.', '-', '_'"
        raise ValueError(msg)


def copy_gitignore(cwd: Path) -> None:

    source = Path.home() / ".gitignore"
    target = cwd / ".gitignore"
    if not source.exists():
        logger.warning("~/.gitignore not found, skipping copy")
        return
    if target.exists():
        logger.info(".gitignore already exists locally, preserving")
        return
    try:
        shutil.copy2(source, target)
        logger.info(f"✓ Copied .gitignore from ~ → {cwd}")
    except OSError as e:
        msg = f"Failed to copy .gitignore: {e}"
        raise RuntimeError(msg) from e


def _warn_if_missing_identity(cwd: Path) -> None:
    _, rc_name = run_git_command(["git", "config", "user.name"], cwd, check=False)
    _, rc_mail = run_git_command(["git", "config", "user.email"], cwd, check=False)
    if rc_name != 0 or rc_mail != 0:
        logger.warning(
            "git user.name/user.email not configured — commit may fail.\n"
            "Fix with:\n"
            "  git config --global user.name  'Your Name'\n"
            "  git config --global user.email 'you@example.com'"
        )


def initialize_git_repo(cwd: Path, remote_url: str) -> None:
    if not is_git_repo(cwd):
        logger.info("Initializing git repository...")
        _, rc = run_git_command(["git", "init", "-b", DEFAULT_BRANCH], cwd, check=False)
        if rc != 0:
            run_git_command(["git", "init"], cwd)
            run_git_command(["git", "symbolic-ref", "HEAD", f"refs/heads/{DEFAULT_BRANCH}"], cwd)
    _warn_if_missing_identity(cwd)
    existing = get_remote_url(cwd)
    if existing == remote_url:
        logger.info(f"Remote already set to {remote_url}")
    elif existing:
        logger.info(f"Updating remote: {existing} → {remote_url}")
        run_git_command(["git", "remote", "set-url", "origin", remote_url], cwd)
    else:
        run_git_command(["git", "remote", "add", "origin", remote_url], cwd)
    logger.info(f"✓ Remote configured: {remote_url}")


def commit_and_push(cwd: Path, commit_message: str = DEFAULT_COMMIT_MSG) -> None:
    _, has_head = run_git_command(["git", "rev-parse", "--verify", "HEAD"], cwd, check=False)
    if has_head != 0:
        run_git_command(["git", "symbolic-ref", "HEAD", f"refs/heads/{DEFAULT_BRANCH}"], cwd, check=False)
    logger.info("Staging files...")
    run_git_command(["git", "add", "-A"], cwd)
    status, _ = run_git_command(["git", "status", "--porcelain"], cwd)
    _, has_head = run_git_command(["git", "rev-parse", "--verify", "HEAD"], cwd, check=False)
    if not status and has_head != 0:
        msg = "Nothing to commit and no prior commit exists (empty repository)."
        raise RuntimeError(msg)
    if status:
        logger.info("Creating commit...")
        run_git_command(["git", "commit", "-m", commit_message], cwd)
    else:
        logger.info("No changes to commit (working tree clean)")
    current, _ = run_git_command(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd)
    if current != DEFAULT_BRANCH:
        logger.info(f"Renaming branch '{current}' → '{DEFAULT_BRANCH}'")
        run_git_command(["git", "branch", "-M", DEFAULT_BRANCH], cwd)
    logger.info("Pushing to origin...")
    try:
        run_git_command(["git", "push", "-u", "origin", DEFAULT_BRANCH], cwd, timeout=GIT_NETWORK_TIMEOUT)
    except RuntimeError as e:
        logger.error(f"Push failed: {e}")
        logger.info("Troubleshoot: ensure your SSH key is registered on GitHub, or run 'gh auth login'.")
        raise
    logger.info(f"✓ Pushed to origin/{DEFAULT_BRANCH}")


def _sanity_check_environment(cwd: Path) -> Optional[int]:

    if shutil.which("git") is None:
        logger.error("`git` not found on PATH. Install git and retry.")
        return 1
    if cwd == Path.home():
        logger.error("Refusing to run in home directory. cd into your project first.")
        return 1
    if cwd == Path(cwd.anchor):
        logger.error("Refusing to run at filesystem root.")
        return 1
    if not os.access(cwd, os.W_OK):
        logger.error(f"No write permission in {cwd}")
        return 1
    return None


def main() -> int:

    parser = argparse.ArgumentParser(
        description="Create and push a new GitHub repo from current folder contents.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s                          # repo name = current folder name
  %(prog)s -n my-project            # repo name = my-project
  %(prog)s -n my-project --private  # create private repo
  %(prog)s -y                       # non-interactive (assume yes)
""",
    )
    parser.add_argument("-n", "--name", default=None, help="Repository name (default: current directory name)")
    parser.add_argument("-p", "--private", action="store_true", help="Create as private repo (default: public)")
    parser.add_argument("-d", "--description", default=None, help="Repository description")
    parser.add_argument(
        "-m", "--message", default=DEFAULT_COMMIT_MSG, help=f"Initial commit message (default: '{DEFAULT_COMMIT_MSG}')"
    )
    parser.add_argument("-y", "--yes", action="store_true", help="Assume yes to prompts (non-interactive).")
    parser.add_argument("-f", "--force", action="store_true", help="Skip confirmation prompts (same as --yes).")
    parser.add_argument("-N", "--no-gitignore", action="store_true", help="Do not copy ~/.gitignore.")
    args = parser.parse_args()
    non_interactive = args.yes or args.force or not sys.stdin.isatty()
    cwd = Path.cwd().resolve()
    rc = _sanity_check_environment(cwd)
    if rc is not None:
        return rc
    try:
        token = load_github_token()
        current_user = get_current_user_login(token)
        repo_name = args.name or cwd.name
        validate_repo_name(repo_name)
        logger.info(f"Target repo name: {repo_name}")
        if not args.no_gitignore:
            copy_gitignore(cwd)
        remote_url: Optional[str] = None
        if is_git_repo(cwd):
            logger.info("Existing git repo detected")
            remote_url = get_remote_url(cwd)
            if remote_url:
                logger.info(f"Remote URL: {remote_url}")
                try:
                    owner, _ = parse_github_url(remote_url)
                except ValueError:
                    logger.warning(f"Remote is not a GitHub URL; leaving it alone: {remote_url}")
                    owner = None
                if owner and owner.lower() == current_user.lower():
                    logger.info("✓ You own this remote — proceeding")
                elif owner:
                    logger.warning(f"Remote belongs to '{owner}', not you ('{current_user}')")
                    if non_interactive:
                        logger.info("Non-interactive mode: keeping existing remote.")
                    else:
                        resp = input("Remove remote and create a new repo in your account? [y/N]: ").strip().lower()
                        if resp != "y":
                            logger.info("Aborted")
                            return 1
                        run_git_command(["git", "remote", "remove", "origin"], cwd)
                        remote_url = None
            else:
                logger.info("Git repo exists but no remote configured")
        if not remote_url:
            logger.info(f"Creating GitHub repo: {current_user}/{repo_name}")
            remote_url = create_github_repo(
                repo_name, token, current_user, private=args.private, description=args.description
            )
            initialize_git_repo(cwd, remote_url)
        commit_and_push(cwd, args.message)
        try:
            owner, repo = parse_github_url(remote_url)
        except ValueError:
            owner, repo = current_user, repo_name
        logger.info(f"✅ Success! https://github.com/{owner}/{repo}")
        return 0
    except KeyboardInterrupt:
        logger.warning("Interrupted by user")
        return 130
    except (FileNotFoundError, ValueError) as e:
        logger.error(f"Configuration error: {e}")
        return 1
    except requests.RequestException as e:
        logger.error(f"Network/GitHub API error: {e}")
        return 1
    except RuntimeError as e:
        logger.error(str(e))
        return 1
    except Exception as e:
        logger.error(f"Unexpected error: {type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
