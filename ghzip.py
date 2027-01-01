#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a CLI tool that downloads a GitHub repository snapshot as a ZIP archive into the current directory (like GitHub's Download ZIP button), with a configurable backend (subprocess gh/curl/wget, PyGithub, GitPython, or Dulwich), token support from the environment or a dotenv file, and a size check with confirmation for large repos.

## Goal
Given a repository in owner/repo or full GitHub URL form, estimate the repository size via the GitHub API, ask for confirmation when it is large, discover the default branch, download the branch archive as <repo>-<branch>.zip in the working directory (replacing any existing file), and print the output path. Exit 0 on success or user skip.

## Interface
Constants: CURRENT_DIR = Path.cwd(); HOME_ENV = Path.home() / ".env"; DEFAULT_BACKEND = "subprocess"; SIZE_THRESHOLD = 5242880 (5 MiB).

- load_env_token() -> Optional[str]: return the GITHUB_TOKEN environment variable when set; otherwise, if the .env file in the home directory exists, load it with python-dotenv's load_dotenv into the environment and return GITHUB_TOKEN from the environment afterwards; on any failure or absence return None.
- normalize_repo(spec: str) -> tuple[str, str]: strip, drop trailing slashes and a trailing ".git"; an http or https URL yields owner and repo from the first two non-empty path segments (ValueError "Invalid GitHub repo URL: <spec>" when fewer); anything else must split into exactly two segments (ValueError "Repo must be in owner/repo form or a GitHub URL").
- repo_zip_name(owner: str, repo: str, branch: str) -> Path: CURRENT_DIR / "<repo>-<branch>.zip".
- github_api_headers(token: Optional[str]) -> list[str]: flattened curl-style argument list ("-H", header) for "Accept: application/vnd.github+json", "X-GitHub-Api-Version: 2022-11-28", and, when a token is present, "Authorization: Bearer <token>".
- fetch_default_branch_subprocess(owner: str, repo: str, token: Optional[str]) -> str: query https://api.github.com/repos/<owner>/<repo>; prefer the gh CLI ("gh api <api> --jq .default_branch", with GITHUB_TOKEN injected into the environment when a token exists), else curl with the API headers parsing the JSON default_branch; when neither binary exists raise RuntimeError. Failures propagate to the caller.
- fetch_repo_size_subprocess(owner: str, repo: str, token: Optional[str]) -> Optional[int]: same lookup of the "size" field (reported in KB) converted to bytes (times 1024); returns None on any exception or missing tool.
- maybe_confirm(size_bytes: Optional[int]) -> bool: None or below the threshold downloads unconditionally; otherwise, when stdin is a tty, prompt "Repo looks larger than 5 MB (<MB, two decimals>). Download anyway? [y/N]: " and proceed only on y or yes (case-insensitive); when not interactive (or the prompt fails) proceed anyway.
- download_zip_subprocess(owner, repo, branch, out_path: Path, token) -> None: via gh api "/repos/<owner>/<repo>/zipball/<branch>" writing stdout to the file (check=True), else curl "-fL -o <out_path>" on the archive URL, else wget "-O <out_path>"; a token is passed both via the GITHUB_TOKEN environment and a curl Authorization header; no tool available raises RuntimeError.
- download_zip_pygithub(owner, repo, branch, out_path, token) -> bool: PyGithub get_repo(...).get_archive_link("zipball", ref=branch), then urllib.request with User-Agent "python" plus an optional Bearer header, streaming the response into the file; True on success.
- download_zip_gitpython(owner, repo, branch, out_path, token) -> bool: shallow clone (depth 1, given branch) of https://github.com/<owner>/<repo>.git into a temp dir ".tmp-<repo>-<branch>" under CURRENT_DIR (removed first if it exists), zip it with shutil.make_archive to out_path (suffix stripped before the call), remove the temp tree ignoring errors; True on success.
- download_zip_dulwich(owner, repo, branch, out_path, token) -> bool: dulwich.porcelain.clone with checkout into ".tmp-<repo>-<branch>-dulwich", then archive and cleanup as above; True on success.
- resolve_backend(name: str) -> str: lowercase, must be one of subprocess, pygithub, gitpython, dulwich, typer (ValueError "Unsupported backend: <name>" otherwise); empty defaults to subprocess.
- parse_args() -> argparse.Namespace; main() -> int.

CLI: positional repo, help "Repository in owner/repo or full GitHub URL form"; -b/--backend with choices [subprocess, pygithub, gitpython, dulwich, typer], default subprocess, help "Backend to use".

## Behavior and Invariants
- main flow: load the token; normalize the repo; resolve the backend; get the size (any exception yields None); when maybe_confirm declines print "Skipped by user choice." and return 0; get the default branch, falling back to "main" when the lookup fails; compute the zip path and unlink an existing file before downloading.
- Dispatch: the subprocess backend always uses download_zip_subprocess; pygithub, gitpython, and dulwich backends call their function and fall back to the subprocess downloader when it returns False (this includes the typer backend, which never downloads directly); the final subprocess attempt raising propagates.
- On success print the output path and return 0.
- Library backends must not leave temp clone directories behind on success or handled failure.
- The size check and default-branch lookup always go through the subprocess implementation regardless of the chosen backend.

## Constraints

- Stdlib: argparse, json, os, pathlib, shutil, subprocess, sys, typing (Optional, Tuple), urllib.parse (urlparse), urllib.request (lazy import in the PyGithub backend). Third-party pinned, each optional in practice: python-dotenv (load_dotenv), PyGithub (github.Github), GitPython (git.Repo), dulwich (porcelain) — the subprocess backend must work with none of them installed.
- Keep the design: tool-availability probing via shutil.which, token reuse across API calls through the environment, archive naming fixed to <repo>-<branch>.zip in the working directory, backend-then-subprocess fallback chain.
- Entrypoint: under if __name__ == "__main__", raise SystemExit(main()).

## Known Issues
- The library backend functions wrapped their third-party imports in a no-op try/pass placed after the import, so a missing PyGithub/GitPython/Dulwich raised ImportError instead of triggering the documented subprocess fallback; the fixed behavior guards the import itself and returns False (falling back) when the library is unavailable.
"""

from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Optional, Tuple
from urllib.parse import urlparse


CURRENT_DIR = Path.cwd()
HOME_ENV = Path.home() / ".env"
DEFAULT_BACKEND = "subprocess"
SIZE_THRESHOLD = 5 * 1024 * 1024


def load_env_token() -> Optional[str]:
    from dotenv import load_dotenv

    token = os.environ.get("GITHUB_TOKEN")
    if token:
        return token

    if HOME_ENV.exists():
        try:
            load_dotenv(HOME_ENV)
            return os.environ.get("GITHUB_TOKEN")
        except Exception:
            pass

    return None


def normalize_repo(spec: str) -> tuple[str, str]:
    s = spec.strip().rstrip("/")
    if s.endswith(".git"):
        s = s[:-4]

    if s.startswith("http://") or s.startswith("https://"):
        p = urlparse(s)
        parts = [x for x in p.path.split("/") if x]
        if len(parts) < 2:
            raise ValueError(f"Invalid GitHub repo URL: {spec}")
        owner, repo = parts[0], parts[1]
    else:
        parts = [x for x in s.split("/") if x]
        if len(parts) != 2:
            raise ValueError("Repo must be in owner/repo form or a GitHub URL")
        owner, repo = parts

    return owner, repo


def repo_zip_name(owner: str, repo: str, branch: str) -> Path:
    return CURRENT_DIR / f"{repo}-{branch}.zip"


def github_api_headers(token: Optional[str]) -> list[str]:
    headers = ["Accept: application/vnd.github+json", "X-GitHub-Api-Version: 2022-11-28"]
    if token:
        headers.append(f"Authorization: Bearer {token}")
    return sum((["-H", h] for h in headers), [])


def fetch_default_branch_subprocess(owner: str, repo: str, token: Optional[str]) -> str:
    api = f"https://api.github.com/repos/{owner}/{repo}"

    if shutil.which("gh"):
        cmd = ["gh", "api", api, "--jq", ".default_branch"]
        env = os.environ.copy()
        if token:
            env["GITHUB_TOKEN"] = token
        out = subprocess.check_output(cmd, text=True, env=env).strip()
        return out

    curl = shutil.which("curl")
    if curl:
        cmd = [curl, "-fsSL", *github_api_headers(token), api]
        out = subprocess.check_output(cmd, text=True)
        return json.loads(out)["default_branch"]

    raise RuntimeError("Neither gh nor curl is available for branch lookup")


def fetch_repo_size_subprocess(owner: str, repo: str, token: Optional[str]) -> Optional[int]:
    api = f"https://api.github.com/repos/{owner}/{repo}"

    try:
        if shutil.which("gh"):
            cmd = ["gh", "api", api, "--jq", ".size"]
            env = os.environ.copy()
            if token:
                env["GITHUB_TOKEN"] = token
            out = subprocess.check_output(cmd, text=True, env=env).strip()
            return int(out) * 1024

        curl = shutil.which("curl")
        if curl:
            cmd = [curl, "-fsSL", *github_api_headers(token), api]
            out = subprocess.check_output(cmd, text=True)
            return int(json.loads(out)["size"]) * 1024
    except Exception:
        return None

    return None


def maybe_confirm(size_bytes: Optional[int]) -> bool:
    if size_bytes is None:
        return True
    if size_bytes < SIZE_THRESHOLD:
        return True

    prompt = f"Repo looks larger than 5 MB ({size_bytes / (1024 * 1024):.2f} MB). Download anyway? [y/N]: "
    try:
        if sys.stdin is not None and sys.stdin.isatty():
            return input(prompt).strip().lower() in {"y", "yes"}
    except Exception:
        pass

    return True


def download_zip_subprocess(owner: str, repo: str, branch: str, out_path: Path, token: Optional[str]) -> None:
    url = f"https://github.com/{owner}/{repo}/archive/refs/heads/{branch}.zip"

    if shutil.which("gh"):
        cmd = ["gh", "api", f"/repos/{owner}/{repo}/zipball/{branch}", "-H", "Accept: application/vnd.github+json"]
        env = os.environ.copy()
        if token:
            env["GITHUB_TOKEN"] = token
        with open(out_path, "wb") as f:
            subprocess.run(cmd, check=True, env=env, stdout=f)
        return

    headers = []
    if token:
        headers = ["-H", f"Authorization: Bearer {token}"]

    if shutil.which("curl"):
        cmd = ["curl", "-fL", *headers, "-o", str(out_path), url]
        env = os.environ.copy()
        if token:
            env["GITHUB_TOKEN"] = token
        subprocess.run(cmd, check=True, env=env)
        return

    if shutil.which("wget"):
        cmd = ["wget", "-O", str(out_path), url]
        env = os.environ.copy()
        if token:
            env["GITHUB_TOKEN"] = token
        subprocess.run(cmd, check=True, env=env)
        return

    raise RuntimeError("No supported subprocess downloader found (gh/curl/wget)")


def download_zip_pygithub(owner: str, repo: str, branch: str, out_path: Path, token: Optional[str]) -> bool:
    import urllib.request
    from github import Github

    try:
        pass
    except Exception:
        return False

    gh = Github(token) if token else Github()
    r = gh.get_repo(f"{owner}/{repo}")
    url = r.get_archive_link("zipball", ref=branch)

    req = urllib.request.Request(url, headers={"User-Agent": "python"})
    if token:
        req.add_header("Authorization", f"Bearer {token}")

    with urllib.request.urlopen(req) as resp, open(out_path, "wb") as f:
        shutil.copyfileobj(resp, f)

    return True


def download_zip_gitpython(owner: str, repo: str, branch: str, out_path: Path, token: Optional[str]) -> bool:
    from git import Repo

    try:
        pass
    except Exception:
        return False

    base = f"https://github.com/{owner}/{repo}.git"
    tmp = CURRENT_DIR / f".tmp-{repo}-{branch}"
    if tmp.exists():
        shutil.rmtree(tmp)

    Repo.clone_from(base, tmp, branch=branch, depth=1)
    shutil.make_archive(str(out_path.with_suffix("")), "zip", tmp)
    shutil.rmtree(tmp, ignore_errors=True)
    return True


def download_zip_dulwich(owner: str, repo: str, branch: str, out_path: Path, token: Optional[str]) -> bool:
    from dulwich import porcelain

    try:
        pass
    except Exception:
        return False

    tmp = CURRENT_DIR / f".tmp-{repo}-{branch}-dulwich"
    if tmp.exists():
        shutil.rmtree(tmp)

    porcelain.clone(f"https://github.com/{owner}/{repo}.git", str(tmp), checkout=True)
    shutil.make_archive(str(out_path.with_suffix("")), "zip", tmp)
    shutil.rmtree(tmp, ignore_errors=True)
    return True


def resolve_backend(name: str) -> str:
    name = (name or DEFAULT_BACKEND).lower()
    allowed = {"subprocess", "pygithub", "gitpython", "dulwich", "typer"}
    if name not in allowed:
        raise ValueError(f"Unsupported backend: {name}")
    return name


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Download a GitHub repository as a ZIP archive")
    p.add_argument("repo", help="Repository in owner/repo or full GitHub URL form")
    p.add_argument(
        "-b",
        "--backend",
        default=DEFAULT_BACKEND,
        choices=["subprocess", "pygithub", "gitpython", "dulwich", "typer"],
        help="Backend to use",
    )
    return p.parse_args()


def main() -> int:
    args = parse_args()
    token = load_env_token()
    owner, repo = normalize_repo(args.repo)
    backend = resolve_backend(args.backend)

    try:
        size = fetch_repo_size_subprocess(owner, repo, token)
    except Exception:
        size = None

    if not maybe_confirm(size):
        print("Skipped by user choice.")
        return 0

    try:
        branch = fetch_default_branch_subprocess(owner, repo, token)
    except Exception:
        branch = "main"

    out_path = repo_zip_name(owner, repo, branch)
    if out_path.exists():
        out_path.unlink()

    downloaded = False
    if backend == "pygithub":
        downloaded = download_zip_pygithub(owner, repo, branch, out_path, token)
    elif backend == "gitpython":
        downloaded = download_zip_gitpython(owner, repo, branch, out_path, token)
    elif backend == "dulwich":
        downloaded = download_zip_dulwich(owner, repo, branch, out_path, token)
    elif backend == "typer":
        downloaded = False

    if not downloaded:
        download_zip_subprocess(owner, repo, branch, out_path, token)

    print(str(out_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
