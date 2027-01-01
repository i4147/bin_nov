#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement pygsz.py, a Termux CLI that reports the size of a GitHub repo, a remote file, or a local path.

## Goal
One target argument: a github.com URL or owner/repo shorthand, any http(s) URL, or a local path. Prints the size and the method used; a JSON flag switches to machine-readable output. GITHUB_TOKEN is loaded from ~/.env or an env-file flag (python-dotenv) to support private repos and higher API rate limits.

## Interface
Flags: positional target; --json; --timeout SECONDS; --bytes (raw byte count); --verbose; --env-file PATH. Exit status: 0 success, 1 measurement failed, 2 usage error, 130 interrupted. Epilog text lists examples with %(prog)s placeholders plus environment and exit-status notes.
- SizeError(Exception).__init__(self, message: str, status: int | None = None): carries an optional HTTP status.
- Result: frozen dataclass with fields (target: str, kind: str, size_bytes: int, method: str, note: str = "").
- classify(raw: str) -> tuple[str, object]: strips input; empty raises SizeError("empty input"); an existing expanduser-resolved path returns ("local", Path); http(s) URLs whose netloc is github.com with an owner/repo path (optional www prefix, optional .git suffix, query/fragment ignored) and bare owner/repo shorthand classify as GitHub repos; other URLs are remote files.

## Behavior & Invariants
- Request helper takes method, headers, timeout, and a follow flag; a no-follow opener turns redirect codes 301, 302, 303, 307, 308 into an internal signal carrying the Location header, while HTTP errors raise SizeError("HTTP <code> from <url>", status=code) and URLError/OSError/HTTPException raise SizeError with the reason.
- URLs are displayed stripped of their query string so signed tokens never reach the terminal.
- Content-Length headers are trusted only when purely numeric digits.
- Repo validation: owner is alnum, up to 39 alnum/hyphen chars, starting alnum; repo is 1-100 chars of alnum, dot, hyphen, underscore, never "." or "..".
- Constants: GITHUB_API (api.github.com), USER_AGENT "input-size/1.0", a 1 MiB read chunk; every request sends USER_AGENT.

## Constraints
Termux shebang; from __future__ import annotations; stdlib only (argparse, dataclasses, json, os, pathlib, re, stat, sys, typing, urllib) plus python-dotenv.

## Spec Gaps
The reference source is truncated inside classify, so main(), flag wiring, per-kind size measurement (GitHub API call shape, HEAD/range requests for remote files, tree walk for local paths), and exact print formats are unspecified; implement versions consistent with the documented flags, Result shape, and exit codes.
"""

from __future__ import annotations
import argparse
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import stat
import sys
from typing import Optional, Tuple
import urllib.error
import urllib.parse
import urllib.request

from dotenv import load_dotenv


GITHUB_API = "https://api.github.com"
USER_AGENT = "input-size/1.0"
CHUNK_SIZE = 1024 * 1024  # 1 MiB read buffer keeps memory flat for large files
REDIRECT_CODES = frozenset({301, 302, 303, 307, 308})

OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
GITHUB_URL_RE = re.compile(r"^https?://(?:www\.)?github\.com/([^/\s?#]+)/([^/\s?#]+?)(?:\.git)?(?:[/?#].*)?$")
SHORT_RE = re.compile(r"^([^/\s:]+)/([^/\s]+?)(?:\.git)?/?$")

EPILOG = """\
examples:
  %(prog)s https://github.com/psf/requests
  %(prog)s psf/requests --json
  %(prog)s https://example.com/movie.mkv --timeout 60
  %(prog)s ~/Videos/movie.mkv --bytes
  %(prog)s ./my-project --verbose

environment:
  GITHUB_TOKEN   read from ~/.env (or --env-file). Required for private
                 repos and raises the GitHub API rate limit.

exit status:
  0 success, 1 measurement failed, 2 usage error, 130 interrupted
"""


class SizeError(Exception):
    """Raised when a size cannot be determined."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


class _Redirect(Exception):
    """Internal signal carrying a redirect Location header."""

    def __init__(self, location: Optional[str]) -> None:
        super().__init__(location)
        self.location = location


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Stop automatic redirects so the caller can decide where to send headers."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


_FOLLOW = urllib.request.build_opener()
_NO_FOLLOW = urllib.request.build_opener(_NoRedirect)


@dataclass(frozen=True)
class Result:
    target: str
    kind: str
    size_bytes: int
    method: str
    note: str = ""


def _safe(url: str) -> str:
    """Strip query strings so signed tokens never reach the terminal."""
    return url.split("?", 1)[0]


def _open(url: str, *, method: str = "GET", headers: Optional[dict] = None, timeout: float, follow: bool = True):
    import http.client

    req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT, **(headers or {})})
    opener = _FOLLOW if follow else _NO_FOLLOW
    try:
        return opener.open(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if not follow and exc.code in REDIRECT_CODES:
            raise _Redirect(exc.headers.get("Location")) from None
        raise SizeError(f"HTTP {exc.code} from {_safe(url)}", status=exc.code) from None
    except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:
        reason = getattr(exc, "reason", exc)
        raise SizeError(f"network error for {_safe(url)}: {reason}") from None


def _content_length(resp) -> Optional[int]:
    value = resp.headers.get("Content-Length")
    return int(value) if value and value.isdigit() else None


def _valid_repo(owner: str, repo: str) -> bool:
    return bool(OWNER_RE.match(owner) and REPO_RE.match(repo) and repo not in (".", ".."))


def classify(raw: str) -> Tuple[str, object]:
    """Decide whether the input is a local path, a GitHub repo, or a remote URL."""
    raw = raw.strip()
    if not raw:
        raise SizeError("empty input")

    try:
        local = Path(os.path.expanduser(raw))
        if local.exists():
            return "local", local
    except OSError:
        pass  # e.g. name too long: not a local path

    parsed = urllib.parse.urlsplit(raw)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        match = G
