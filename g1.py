#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a GitHub clone CLI with five selectable backends (subprocess git, dulwich, pygit2, GitPython, PyGitHub tarball), repository-size warnings, branch fallback, and submodule initialization.

## Goal
Clone a GitHub repository given a full URL or an owner/name shorthand, using the requested backend, with a pre-clone size check against the GitHub API, an overwrite prompt for an existing destination, automatic retry on the "master" branch when "main" is not found, and optional recursive submodule update. Designed for Termux where the git binary and Python git libraries may or may not be present.

## Interface
Functions:
- normalize_repo(repo: str, ssh: bool = False) -> str: URLs already starting with http://, https://, or git@ pass through unchanged; otherwise owner/name becomes "git@github.com:<owner/name>.git" when ssh else "https://github.com/<owner/name>".
- api_url_for(repo: str) -> str: convert any repo reference to the API form: strip a leading "git@github.com:" to "https://github.com/", strip a trailing ".git", then replace the first "github.com" occurrence with "api.github.com/repos".
- get_repo_size(repo_url: str, token: str | None = None) -> float: GET the API URL with optional "Authorization: token <t>" header and a 10-second timeout, return the JSON "size" field (kilobytes) divided by 1024 (MB); on any error print "[WARN] Could not fetch repo size: <e>" and return 0.0.
- default_branch(repo_url: str, token: str | None = None) -> str | None: same request returning the JSON "default_branch" value, or None on any error (silent).
- stream_progress(process) -> None: read the subprocess stderr line by line; lines containing "Receiving objects" or "Resolving deltas" drive a tqdm bar (total 100, unit "%", desc "Cloning", ncols 80) fed by a regex extracting percent and (current/total) counts; every other non-empty line is echoed through tqdm.write prefixed "[GIT] "; the bar is closed at EOF.
- Backend clone functions, each with signature (repo, branch, dest, depth, extra) where depth is None for full clones and extra is a list of extra git arguments:
  - clone_subprocess: runs ["git", "clone", "--progress", (depth: "--depth N"), (branch: "--branch B --single-branch"), *extra, repo, dest] with stderr piped and parsed by stream_progress; nonzero exit raises RuntimeError("git clone failed").
  - clone_dulwich: dulwich.porcelain.clone(repo, dest, depth=depth, branch=branch encoded to bytes or None).
  - clone_pygit2: pygit2.clone_repository(repo, dest, checkout_branch=branch, callbacks=...) where callbacks attach UserPass("x-access-token", GITHUB_TOKEN) only when the GITHUB_TOKEN env var is set (depth is not supported by this backend).
  - clone_gitpython: git.Repo.clone_from(repo, dest, multi_options=["--progress"], depth=depth when set, branch=branch when set).
  - clone_pygithub: cannot clone; downloads a tarball. Authenticated Github(token) when GITHUB_TOKEN is set, else anonymous; get_repo on the owner/name portion of the API URL; print "[INFO] PyGitHub backend downloads a tarball (not a git clone)."; fetch get_archive("tarball", ref=branch or "main"), create dest, extract the gz tarball bytes into it.
- BACKENDS: dict mapping "subprocess", "dulwich", "pygit2", "gitpython", "pygithub" to those functions; it is the source of the -b choices.
- parse_args() and main(); __main__ guard: raise SystemExit(main()).

CLI (description "Clone GitHub repos with a selectable backend."):
- positional repo; -b/--backend (choices from BACKENDS, default "subprocess"); -B/--branch (default None); -d/--dest (default None); --depth (int, default 1); --full (store_true); --ssh (store_true); --size-limit (float, default 10.0, 0 disables); --token (default from GITHUB_TOKEN env); --submodules (store_true); -y/--yes (store_true); -v/--verbose (store_true).

## Behavior & Invariants
- Backend availability: for any non-subprocess backend, probe the backend entry first; on ImportError print "[ERROR] Backend '<name>' not installed: <e>" plus "Install with: pip install <package>" using the mapping dulwich to dulwich, pygit2 to pygit2, gitpython to GitPython, pygithub to PyGithub, and exit 1. For the subprocess backend require the git binary on PATH, else print "[ERROR] git not found in PATH." and exit 1.
- Informational sequence: "[INFO] Repo: <url>", "[INFO] Backend: <name>", "[INFO] Size: X.XX MB" (only when size is nonzero). If --size-limit is nonzero and the size exceeds it, prompt "[WARN] Repo is X.XX MB (> LIMIT MB). Continue? (y/n) " unless -y; any non-y answer prints "[INFO] Aborted." and exits 0.
- Branch resolution: an explicit -B wins; otherwise the subprocess backend omits the branch (git uses the repo default); other backends fall back to the API default branch or "main".
- Destination: args.dest, or the last path segment of the API URL (repo name). If it exists, prompt "[WARN] '<dest>' exists. Overwrite? (y/n) " unless -y; non-y exits 0; otherwise rmtree it first.
- Clone attempts run over the branch list [branch] (or [None] when branch is None) plus "master" when the resolved branch is "main". Success prints "[OK] Cloned into '<dest>'" and stops. A failure whose message contains "not found" while attempting "main" prints "[WARN] 'main' not found, trying 'master' ..." and retries; any other failure prints "[ERROR] <message>" and exits 1.
- Submodules: when <dest>/.gitmodules exists and (--submodules given or interactive y to "[INFO] Submodules found. Init/update? (y/n) "), run git -C <dest> submodule update --init --recursive with check=True and print "[OK] Submodules updated".
- Exit codes: 0 success/abort, 1 on errors; the __main__ guard propagates main's return through SystemExit.

## Constraints
- Shebang exactly: #!/data/data/com.termux/files/usr/bin/env python. No from __future__ import.
- Third-party pinned deps: dulwich (porcelain.clone), GitPython (imported as git, Repo.clone_from), pygit2 (clone_repository, RemoteCallbacks, UserPass) — these three are imported at module scope, so importing the module requires them; requests (used lazily for the two API helpers), tqdm (lazily, in stream_progress), PyGithub (lazily, from github import Github), tarfile and io from stdlib for the tarball path. Stdlib also: argparse, os, re, shutil, subprocess, sys.
- Keep the backend dispatch through the BACKENDS dict and the lazy-import probe pattern for PyGitHub; keep API timeouts at 10 seconds.

## Known Issues
- -v/--verbose is parsed but has no effect anywhere; accept it as a no-op flag.
- The pygit2 backend contains an unreachable `if False` wrapper around clone_repository; the required behavior is simply the clone_repository call shown above.
"""

import argparse
import io
import os
import re
import shutil
import subprocess
import sys

from dulwich import porcelain
import git
import pygit2


# ---------- optional backends (imported lazily) ----------
def _import_dulwich():

    return porcelain


def _import_pygit2():

    return pygit2


def _import_gitpython():

    return git


def _import_pygithub():

    from github import Github

    return Github


# ---------- helpers ----------


def normalize_repo(repo: str, ssh: bool = False) -> str:
    """Return a cloneable URL for the repo."""
    if repo.startswith(("http://", "https://", "git@")):
        return repo
    if ssh:
        return f"git@github.com:{repo}.git"
    return f"https://github.com/{repo}"


def api_url_for(repo: str) -> str:
    if repo.startswith("git@"):
        repo = repo.replace("git@github.com:", "https://github.com/").removesuffix(".git")
    repo = repo.removesuffix(".git")
    return repo.replace("github.com", "api.github.com/repos", 1)


def get_repo_size(repo_url: str, token: str | None = None) -> float:
    """Repository size in MB via GitHub API."""
    import requests

    headers = {"Authorization": f"token {token}"} if token else {}
    try:
        r = requests.get(api_url_for(repo_url), headers=headers, timeout=10)
        r.raise_for_status()
        return r.json().get("size", 0) / 1024  # KB -> MB
    except Exception as e:
        print(f"[WARN] Could not fetch repo size: {e}")
        return 0.0


def default_branch(repo_url: str, token: str | None = None) -> str | None:
    import requests

    headers = {"Authorization": f"token {token}"} if token else {}
    try:
        r = requests.get(api_url_for(repo_url), headers=headers, timeout=10)
        r.raise_for_status()
        return r.json().get("default_branch")
    except Exception:
        return None


# ---------- progress parsing (subprocess backend) ----------


def stream_progress(process) -> None:
    """Parse git --progress output into a tqdm bar."""
    from tqdm import tqdm

    bar = None
    for line in process.stderr:
        line = line.strip()
        if "Receiving objects" in line or "Resolving deltas" in line:
            m = re.search(r"(\d+)% \((\d+)/(\d+)\)", line)
            total_mb = re.search(r"([\d.]+) [KM]iB", line)
            if m:
                pct, cur, tot = int(m.group(1)), int(m.group(2)), int(m.group(3))
                if bar is None:
                    bar = tqdm(total=100, unit="%", desc="Cloning", ncols=80)
                bar.n = pct
                bar.refresh()
        elif line:
            tqdm.write(f"[GIT] {line}")
    if bar:
        bar.close()


# ---------- backends ----------


def clone_subprocess(repo, branch, dest, depth, extra):
    cmd = ["git", "clone", "--progress"]
    if depth:
        cmd += ["--depth", str(depth)]
    if branch:
        cmd += ["--branch", branch, "--single-branch"]
    cmd += extra + [repo, dest]
    p = subprocess.Popen(cmd, stderr=subprocess.PIPE, universal_newlines=True)
    stream_progress(p)
    if p.wait() != 0:
        raise RuntimeError("git clone failed")


def clone_dulwich(repo, branch, dest, depth, extra):
    porcelain = _import_dulwich()
    porcelain.clone(repo, dest, depth=depth, branch=branch.encode() if branch else None)


def clone_pygit2(repo, branch, dest, depth, extra):
    pygit2 = _import_pygit2()
    callbacks = (
        pygit2.RemoteCallbacks(pygit2.UserPass("x-access-token", os.environ.get("GITHUB_TOKEN", "")))
        if os.environ.get("GITHUB_TOKEN")
        else pygit2.RemoteCallbacks()
    )
    repo_obj = (
        pygit2.Repository(pygit2.clone_repository(repo, dest, checkout_branch=branch, callbacks=callbacks))
        if False
        else pygit2.clone_repository(repo, dest, checkout_branch=branch, callbacks=callbacks)
    )


def clone_gitpython(repo, branch, dest, depth, extra):
    git = _import_gitpython()
    kwargs = {"depth": depth} if depth else {}
    if branch:
        kwargs["branch"] = branch
    git.Repo.clone_from(repo, dest, multi_options=["--progress"], **kwargs)


def clone_pygithub(repo, branch, dest, depth, extra):
    """PyGitHub cannot clone; it downloads a zip archive instead."""
    import tarfile

    gh = _import_pygithub()(os.environ["GITHUB_TOKEN"]) if os.environ.get("GITHUB_TOKEN") else _import_pygithub__()
    gh_repo = gh.get_repo(api_url_for(repo).split("repos/")[-1])
    print("[INFO] PyGitHub backend downloads a tarball (not a git clone).")

    tar_bytes = gh_repo.get_archive("tarball", ref=branch or "main")
    os.makedirs(dest, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz") as tar:
        tar.extractall(dest)


BACKENDS = {
    "subprocess": clone_subprocess,
    "dulwich": clone_dulwich,
    "pygit2": clone_pygit2,
    "gitpython": clone_gitpython,
    "pygithub": clone_pygithub,
}

# ---------- CLI ----------


def parse_args():
    p = argparse.ArgumentParser(description="Clone GitHub repos with a selectable backend.")
    p.add_argument("repo", help="Repo URL, or 'owner/name' shorthand")
    p.add_argument(
        "-b", "--backend", choices=BACKENDS, default="subprocess", help="Clone backend (default: subprocess)"
    )
    p.add_argument("-B", "--branch", default=None, help="Branch to clone (default: repo default)")
    p.add_argument("-d", "--dest", default=None, help="Destination directory")
    p.add_argument("--depth", type=int, default=1, help="Shallow clone depth (default: 1)")
    p.add_argument("--full", action="store_true", help="Full clone (ignore --depth)")
    p.add_argument("--ssh", action="store_true", help="Use SSH URL for owner/name shorthand")
    p.add_argument("--size-limit", type=float, default=10.0, help="Warn above this size in MB (0=off)")
    p.add_argument("--token", default=os.environ.get("GITHUB_TOKEN"), help="GitHub token (or GITHUB_TOKEN env)")
    p.add_argument("--submodules", action="store_true", help="Auto init/update submodules after clone")
    p.add_argument("-y", "--yes", action="store_true", help="Assume yes for prompts")
    p.add_argument("-v", "--verbose", action="store_true", help="Verbose output")
    return p.parse_args()


def main():
    args = parse_args()
    if args.backend != "subprocess":
        try:
            BACKENDS[args.backend]  # probe import once
        except ImportError as e:
            print(f"[ERROR] Backend '{args.backend}' not installed: {e}")
            print(
                "Install with: pip install "
                + {"dulwich": "dulwich", "pygit2": "pygit2", "gitpython": "GitPython", "pygithub": "PyGithub"}[
                    args.backend
                ]
            )
            return 1

    if args.backend == "subprocess" and shutil.which("git") is None:
        print("[ERROR] git not found in PATH.")
        return 1

    repo = normalize_repo(args.repo, ssh=args.ssh)
    print(f"[INFO] Repo: {repo}")
    print(f"[INFO] Backend: {args.backend}")

    size_mb = get_repo_size(repo, args.token)
    if size_mb:
        print(f"[INFO] Size: {size_mb:.2f} MB")
    if args.size_limit and size_mb > args.size_limit:
        if not args.yes:
            ans = input(f"[WARN] Repo is {size_mb:.2f} MB (> {args.size_limit} MB). Continue? (y/n) ")
            if ans.lower() != "y":
                print("[INFO] Aborted.")
                return 0

    branch = args.branch
    if branch is None and args.backend == "subprocess":
        # git handles missing default branch automatically if omitted
        pass
    elif branch is None:
        branch = default_branch(repo, args.token) or "main"

    depth = None if args.full else args.depth
    dest = args.dest or os.path.basename(api_url_for(repo).split("/")[-1])
    if os.path.exists(dest):
        if not args.yes and input(f"[WARN] '{dest}' exists. Overwrite? (y/n) ").lower() != "y":
            return 0
        shutil.rmtree(dest)

    for attempt_branch in ([branch] if branch else [None]) + (["master"] if branch == "main" else []):
        try:
            print(f"[INFO] Cloning (branch: {attempt_branch or 'default'}) ...")
            BACKENDS[args.backend](repo, attempt_branch, dest, depth, extra=[])
            print(f"[OK] Cloned into '{dest}'")
            break
        except Exception as e:
            msg = str(e)
            if "not found" in msg and attempt_branch == "main":
                print("[WARN] 'main' not found, trying 'master' ...")
                continue
            print(f"[ERROR] {msg}")
            return 1

    if os.path.exists(os.path.join(dest, ".gitmodules")):
        if args.submodules or (not args.yes and input("[INFO] Submodules found. Init/update? (y/n) ").lower() == "y"):
            subprocess.run(["git", "-C", dest, "submodule", "update", "--init", "--recursive"], check=True)
            print("[OK] Submodules updated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
