#!/data/data/com.termux/files/usr/bin/env python
"""
Clone a GitHub repository with a selectable backend: subprocess,
dulwich, pygit2, gitpython, pygithub Warns if repo size is bigger than
a threshold (default 10MB).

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
