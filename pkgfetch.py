#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement pkgfetch.py, a Termux CLI that resolves PEP 508 requirements against PEP 503/691 simple indexes and find-links, ranks candidates, and downloads the chosen artifacts with hash and archive-integrity verification plus chunked or parallel ranged transfers.

## Goal
A pip-like fetcher for Android/Termux: query simple-index pages (JSON preferred, HTML fallback) from configurable indexes (default PyPI, Tsinghua, Yandex in order) and find-links, filter artifacts by name, version, wheel-tag compatibility, Requires-Python, and binary/source policy, then download the best candidate (or all with -a) to a destination directory. Cached, hash-verified artifacts are reused; downloads land via a .part file renamed atomically; file:// artifacts are validated in place. __all__ = Link, Package, TargetPython, PackageFinder, download, main.

## Interface
Constants: PYPI_SIMPLE_URL, TSINGHUA_SIMPLE_URL, YANDEX_SIMPLE_URL, DEFAULT_INDEXES (that tuple, in order); HASH_ALGORITHMS frozenset (sha256, sha512, sha384, sha224, sha1, md5); SOURCE_SUFFIXES tuple covering tar.gz/bz2/bz/xz/lz/lzma/zst, tgz/tbz/tbz2/txz/tlz, zip, tar; HASH_PREFERENCE (sha512 highest through md5 lowest); CHUNK_SIZE = 1 MiB; PARALLEL_DOWNLOAD_THRESHOLD = 5 MiB; DEFAULT_PARALLEL_WORKERS = min(8, max(2, cpu count)); SIMPLE_ACCEPT_HEADER (simple-JSON strongly preferred, simple-HTML, then text/html); JSON_SIMPLE_CONTENT_TYPES and HTML_SIMPLE_CONTENT_TYPES frozensets.
@dataclass(frozen, slots) Link(url, comes_from=None, requires_python=None, yanked=None, hashes default empty): post-init merges hash fragments (algorithm=value in the URL fragment) into hashes; properties url_without_fragment, parsed_url, filename (unquoted final path segment), is_wheel (.whl), is_source_archive (SOURCE_SUFFIXES), is_file (file scheme), file_path (ValueError when not a file), repr "<Link url>".
@dataclass(frozen, slots) Package(name, version, link): parsed_version property; as_json() -> dict with name, version, link url, filename, requires_python, yanked, hashes.
@dataclass(slots) TargetPython(py_version=None, abis=None, implementation=None, platforms=None): supported_tags() -> list[Tag] cached; python_version_str() -> first two components of py_version or the running interpreter; _compute_tags uses cpython_tags for "cp" else generic_tags, extended with compatible_tags.
class SimpleHTMLParser(HTMLParser): collects the base href and anchor attribute dicts.
Functions: parse_html_simple_page(response) -> Iterator[Link] (urljoin against the base tag or response url; data-requires-python; data-yanked keeps empty strings); parse_json_simple_page(response) -> Iterator[Link] (PEP 691 files list; yanked True becomes the string "yanked", strings preserved, otherwise None; hashes dict); fetch_simple_page(client, url) -> list[Link] (GET with the Accept header, raise_for_status, dispatch on the pre-semicolon lowered content type, ValueError on unsupported types); source_filename_without_extension(filename) -> str (longest matching suffix stripped); requires_python_matches(requires_python, target_python) -> bool (invalid specifier warns and matches); wheel_tag_priority(link, priorities) -> int (non-wheel or unparsable gets len(priorities)+1, else best tag priority); candidate_from_link(link, requirement, target_python, tag_priorities, *, allow_prereleases, no_binary, only_binary) -> Package | None (wheels rejected under no_binary, name-canonicalized match, specifier contains with the prereleases policy, at least one supported tag; sources rejected under only_binary or non-archive suffix, name-version split at the last dash, canonical match, valid Version; Requires-Python filter applies to both); source_artifact_priority(link) -> int (tar.gz/tgz 30, tar.bz2/bz 29, zip 28, other source archive 27, else 0); choose_hash(hashes) -> tuple or None (best preferred algorithm); calculate_file_hash(path, algorithm) -> str (chunked); verify_hashes(path, hashes) -> bool (no published hash warns and passes; mismatch errors and fails); verify_archive_integrity(path) -> bool (zip/whl testzip; tar read-through, unreadable-as-tar passes with a debug note; non-archives pass); remote_file_size(client, url) -> int | None; server_supports_ranges(client, url) -> bool; download_httpx_single(client, url, destination); download_httpx_parallel(url, destination, size, workers=DEFAULT_PARALLEL_WORKERS); download_requests(url, destination); download_pycurl(url, destination); download_aria2c(url, destination); download(link, destination_dir, *, backend="httpx", client=None) -> Path; parse_python_version(value) -> tuple[int, ...] (argparse type rejecting non-numeric parts); build_parser() -> argparse.ArgumentParser; configure_logging(verbose); main(argv: list[str] | None = None) -> int.
class PackageFinder: __init__(self, index_urls: Iterable[str] = (), find_links: Iterable[str] = (), target_python: TargetPython | None = None, client: httpx.Client | None = None) building sources as ("index", url) then ("find_links", url) pairs, defaulting to DEFAULT_INDEXES; client property lazily creating an httpx.Client with redirects followed and 30s/10s-connect timeouts; close() and context-manager support; find_matches(requirement, *, allow_prereleases=None, no_binary=False, only_binary=False) -> list[Package] (per-source failures warn and continue; dedupe by fragment-less URL; descending sort: not yanked, higher Version, artifact preference, better tag priority, lower filename); _collect_links (index URLs joined with the canonicalized project name; find-links resolve bare paths to file URIs; file:// lists the directory or takes a single file; missing path raises FileNotFoundError); _sort_key(package) -> tuple.
CLI: prog "pkgfetch"; positional requirement (argparse type Requirement, PEP 508); -i/--index-url append; -f/--find-link append; -d/--dest Path default "."; -b/--backend (httpx|requests|pycurl|aria2c, default httpx); --py-version X.Y; --platform append; --abi append; --impl; mutually exclusive --no-binary / --only-binary; --pre; -a/--all; -j/--json; --no-download; -v/--verbose. Exit codes: 0 success; 1 no matching distributions; 2 download failure.

## Behavior & Invariants
Resolution walks sources in order; any source error is logged as a warning and skipped, never fatal. Ordering prefers non-yanked, then highest version, then source archives over wheels (tar.gz best), then wheel-tag fit, then filename; only the best candidate is kept unless -a. Downloads: a destination file is reused only when hash (when published) and archive integrity both pass, else deleted and refetched; transfers write to name.part and os.replace into place; any failure removes the part file and propagates. httpx backend probes size and range support via HEAD; files above 5 MiB on range-capable servers download in parallel: a sibling name.parts directory holds numbered parts fetched with explicit Range requests (each must return 206 and match its expected byte length; non-206 errors), parts concatenate in order and the final size is verified; the parts directory is always cleaned up. Worker count is capped by the 1 MiB chunk count. requests and pycurl backends stream with documented timeouts (requests (15, 90); pycurl connect 15, total 120, HTTP status 400+ raises); aria2c requires the binary on PATH, run with overwrite allowed, auto-renaming off, resume on, no file allocation, 8 connections, 5M min split size. Unknown backend raises ValueError. file:// links skip downloading: hashes and integrity are verified on the local path (missing file raises FileNotFoundError), which is returned. JSON output (--json or --no-download) prints one object for one candidate, a list for several, indent 2, ensure_ascii False; plain mode prints one local path per line; --no-download never touches the network beyond index queries. main builds the TargetPython from --py-version/--abi/--impl/--platform (empty lists become None), passes allow_prereleases True only with --pre, shares the finder's client with the httpx backend only, reports download failures with a logged traceback and exit 2.

## Constraints
Stdlib: argparse, dataclasses, hashlib, html.parser, json, os, pathlib, shutil, subprocess, sys, typing, urllib.parse; lazily tarfile, zipfile, concurrent.futures. Third-party: httpx imported at module top (Client follow_redirects, Timeout, head, stream GET, iter_bytes, Response.text/.json/.headers/.status_code); packaging (Requirement; Tag with cpython_tags/generic_tags/compatible_tags/interpreter_name/interpreter_version; Version/InvalidVersion; SpecifierSet/InvalidSpecifier; canonicalize_name/parse_wheel_filename/InvalidWheelFilename); loguru for all logging (stderr sink, DEBUG with -v else INFO, level-padded format). requests and pycurl are optional per-backend imports; aria2c is an external binary. ; from __future__ import annotations; __main__ guard raising SystemExit(main()).

## Known Issues
download_requests and download_pycurl guarded a pass statement placed after the import, so a missing backend dependency escaped as ImportError instead of the intended RuntimeError with a pip-install hint; the specified behavior wraps the import and raises that RuntimeError.
"""

from __future__ import annotations
import argparse
from dataclasses import dataclass, field
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Iterable, Iterator
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import httpx
from packaging.requirements import Requirement
from packaging.tags import Tag, compatible_tags, cpython_tags, generic_tags, interpreter_name, interpreter_version
from packaging.version import InvalidVersion, Version


__all__ = ["Link", "Package", "TargetPython", "PackageFinder", "download", "main"]

PYPI_SIMPLE_URL = "https://pypi.org/simple/"
TSINGHUA_SIMPLE_URL = "https://pypi.tuna.tsinghua.edu.cn/simple/"
YANDEX_SIMPLE_URL = "https://pypi.yandex.ru/simple/"

DEFAULT_INDEXES = (PYPI_SIMPLE_URL, TSINGHUA_SIMPLE_URL, YANDEX_SIMPLE_URL)

HASH_ALGORITHMS = frozenset({"sha256", "sha512", "sha384", "sha224", "sha1", "md5"})

SOURCE_SUFFIXES = (
    ".tar.gz",
    ".tar.bz2",
    ".tar.bz",
    ".tar.xz",
    ".tar.lz",
    ".tar.lzma",
    ".tar.zst",
    ".tgz",
    ".tbz",
    ".tbz2",
    ".txz",
    ".tlz",
    ".zip",
    ".tar",
)

HASH_PREFERENCE = {"sha512": 6, "sha384": 5, "sha256": 4, "sha224": 3, "sha1": 2, "md5": 1}

CHUNK_SIZE = 1024 * 1024
PARALLEL_DOWNLOAD_THRESHOLD = 5 * 1024 * 1024
DEFAULT_PARALLEL_WORKERS = min(8, max(2, os.cpu_count() or 2))

SIMPLE_ACCEPT_HEADER = ", ".join((
    "application/vnd.pypi.simple.v1+json",
    "application/vnd.pypi.simple.v1+html; q=0.1",
    "text/html; q=0.01",
))

JSON_SIMPLE_CONTENT_TYPES = frozenset({"application/vnd.pypi.simple.v1+json"})

HTML_SIMPLE_CONTENT_TYPES = frozenset({"application/vnd.pypi.simple.v1+html", "text/html"})


@dataclass(frozen=True, slots=True)
class Link:
    url: str
    comes_from: str | None = None
    requires_python: str | None = None
    yanked: str | None = None
    hashes: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        fragment = urlparse(self.url).fragment
        if not fragment:
            return

        hashes = dict(self.hashes)

        for algorithm, values in parse_qs(fragment).items():
            if algorithm in HASH_ALGORITHMS and values:
                hashes.setdefault(algorithm, values[0])

        if hashes != self.hashes:
            object.__setattr__(self, "hashes", hashes)

    @property
    def url_without_fragment(self) -> str:
        return self.url.split("#", 1)[0]

    @property
    def parsed_url(self):
        return urlparse(self.url_without_fragment)

    @property
    def filename(self) -> str:
        return unquote(self.parsed_url.path.rsplit("/", 1)[-1])

    @property
    def is_wheel(self) -> bool:
        return self.filename.endswith(".whl")

    @property
    def is_source_archive(self) -> bool:
        return self.filename.lower().endswith(SOURCE_SUFFIXES)

    @property
    def is_file(self) -> bool:
        return self.parsed_url.scheme == "file"

    @property
    def file_path(self) -> Path:
        if not self.is_file:
            raise ValueError(f"not a file URL: {self.url}")

        return Path(unquote(self.parsed_url.path))

    def __repr__(self) -> str:
        return f"<Link {self.url}>"


@dataclass(frozen=True, slots=True)
class Package:
    name: str
    version: str
    link: Link

    @property
    def parsed_version(self) -> Version:
        return Version(self.version)

    def as_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "link": self.link.url,
            "filename": self.link.filename,
            "requires_python": self.link.requires_python,
            "yanked": self.link.yanked,
            "hashes": self.link.hashes,
        }


@dataclass(slots=True)
class TargetPython:
    py_version: tuple[int, ...] | None = None
    abis: list[str] | None = None
    implementation: str | None = None
    platforms: list[str] | None = None
    _tags: list[Tag] | None = field(default=None, init=False, repr=False)

    def supported_tags(self) -> list[Tag]:
        if self._tags is None:
            self._tags = self._compute_tags()
        return self._tags

    def python_version_str(self) -> str:
        version = self.py_version or sys.version_info[:2]
        return ".".join(str(value) for value in version[:2])

    def _compute_tags(self) -> list[Tag]:
        implementation = self.implementation or interpreter_name()
        python_version = self.py_version[:2] if self.py_version else None

        version_digits = "".join(map(str, python_version)) if python_version else interpreter_version()

        interpreter = f"{implementation}{version_digits}"
        tags: list[Tag] = []

        if implementation == "cp":
            tags.extend(cpython_tags(python_version, self.abis, self.platforms))
        else:
            tags.extend(generic_tags(interpreter, self.abis, self.platforms))

        tags.extend(compatible_tags(python_version, interpreter, self.platforms))
        return tags


class SimpleHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url: str | None = None
        self.anchors: list[dict[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "base" and self.base_url is None:
            self.base_url = dict(attrs).get("href")
        elif tag == "a":
            self.anchors.append(dict(attrs))


def parse_html_simple_page(response: httpx.Response) -> Iterator[Link]:
    parser = SimpleHTMLParser()
    parser.feed(response.text)

    base_url = parser.base_url or str(response.url)

    for attrs in parser.anchors:
        href = attrs.get("href")
        if not href:
            continue

        yanked = attrs.get("data-yanked")

        yield Link(
            url=urljoin(base_url, href),
            comes_from=base_url,
            requires_python=attrs.get("data-requires-python"),
            yanked="" if yanked == "" else yanked,
        )


def parse_json_simple_page(response: httpx.Response) -> Iterator[Link]:
    data = response.json()
    base_url = str(response.url)

    for file_data in data.get("files", ()):
        artifact_url = file_data.get("url")
        if not artifact_url:
            continue

        yanked = file_data.get("yanked")

        yield Link(
            url=urljoin(base_url, artifact_url),
            comes_from=base_url,
            requires_python=file_data.get("requires-python"),
            yanked=(yanked if isinstance(yanked, str) else "yanked" if yanked else None),
            hashes=file_data.get("hashes") or {},
        )


def fetch_simple_page(client: httpx.Client, url: str) -> list[Link]:
    response = client.get(url, headers={"Accept": SIMPLE_ACCEPT_HEADER})
    response.raise_for_status()

    content_type = response.headers.get("content-type", "")
    content_type = content_type.split(";", 1)[0].strip().lower()

    if content_type in JSON_SIMPLE_CONTENT_TYPES:
        return list(parse_json_simple_page(response))

    if content_type in HTML_SIMPLE_CONTENT_TYPES:
        return list(parse_html_simple_page(response))

    raise ValueError(f"unsupported simple-index content type {content_type!r} from {url}")


def source_filename_without_extension(filename: str) -> str:
    lower_filename = filename.lower()

    for suffix in sorted(SOURCE_SUFFIXES, key=len, reverse=True):
        if lower_filename.endswith(suffix):
            return filename[: -len(suffix)]

    return filename


def requires_python_matches(requires_python: str, target_python: TargetPython) -> bool:
    from loguru import logger
    from packaging.specifiers import InvalidSpecifier, SpecifierSet

    try:
        specifier = SpecifierSet(requires_python)
    except InvalidSpecifier:
        logger.warning("Ignoring invalid Requires-Python specifier: {}", requires_python)
        return True

    return specifier.contains(target_python.python_version_str(), prereleases=True)


def wheel_tag_priority(link: Link, priorities: dict[Tag, int]) -> int:
    from packaging.utils import InvalidWheelFilename, parse_wheel_filename

    unsupported = len(priorities) + 1

    if not link.is_wheel:
        return unsupported

    try:
        _, _, _, wheel_tags = parse_wheel_filename(link.filename)
    except (InvalidWheelFilename, InvalidVersion):
        return unsupported

    return min((priorities.get(tag, unsupported) for tag in wheel_tags), default=unsupported)


def candidate_from_link(
    link: Link,
    requirement: Requirement,
    target_python: TargetPython,
    tag_priorities: dict[Tag, int],
    *,
    allow_prereleases: bool | None,
    no_binary: bool,
    only_binary: bool,
) -> Package | None:
    from packaging.utils import InvalidWheelFilename, canonicalize_name, parse_wheel_filename

    if link.is_wheel:
        if no_binary:
            return None

        try:
            project_name, version, _, wheel_tags = parse_wheel_filename(link.filename)
        except (InvalidWheelFilename, InvalidVersion):
            return None

        if canonicalize_name(project_name) != canonicalize_name(requirement.name):
            return None

        if not requirement.specifier.contains(version, prereleases=allow_prereleases):
            return None

        if not any(tag in tag_priorities for tag in wheel_tags):
            return None

    else:
        if only_binary or not link.is_source_archive:
            return None

        source_name = source_filename_without_extension(link.filename)
        project_name, separator, version_string = source_name.rpartition("-")

        if not separator or not project_name or not version_string:
            return None

        if canonicalize_name(project_name) != canonicalize_name(requirement.name):
            return None

        try:
            version = Version(version_string)
        except InvalidVersion:
            return None

        if not requirement.specifier.contains(version, prereleases=allow_prereleases):
            return None

    if link.requires_python and not requires_python_matches(link.requires_python, target_python):
        return None

    return Package(name=requirement.name, version=str(version), link=link)


class PackageFinder:
    def __init__(
        self,
        index_urls: Iterable[str] = (),
        find_links: Iterable[str] = (),
        target_python: TargetPython | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.sources: list[tuple[str, str]] = []

        indexes = list(index_urls)
        if not indexes:
            indexes = list(DEFAULT_INDEXES)

        self.sources.extend(("index", url) for url in indexes)
        self.sources.extend(("find_links", url) for url in find_links)

        self.target_python = target_python or TargetPython()
        self._client = client

        self._tag_priorities = {tag: priority for priority, tag in enumerate(self.target_python.supported_tags())}

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(follow_redirects=True, timeout=httpx.Timeout(30.0, connect=10.0))

        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def __enter__(self) -> "PackageFinder":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def find_matches(
        self,
        requirement: Requirement,
        *,
        allow_prereleases: bool | None = None,
        no_binary: bool = False,
        only_binary: bool = False,
    ) -> list[Package]:
        from loguru import logger

        candidates: list[Package] = []
        seen_urls: set[str] = set()

        for source_type, source_url in self.sources:
            try:
                links = self._collect_links(source_type, source_url, requirement)
            except (httpx.HTTPError, OSError, ValueError) as exc:
                logger.warning("Could not query {} source {}: {}", source_type, source_url, exc)
                continue

            for link in links:
                package = candidate_from_link(
                    link,
                    requirement,
                    self.target_python,
                    self._tag_priorities,
                    allow_prereleases=allow_prereleases,
                    no_binary=no_binary,
                    only_binary=only_binary,
                )

                if package is None:
                    continue

                normalized_url = package.link.url_without_fragment
                if normalized_url in seen_urls:
                    continue

                seen_urls.add(normalized_url)
                candidates.append(package)

        candidates.sort(key=self._sort_key, reverse=True)
        return candidates

    def _collect_links(self, source_type: str, source_url: str, requirement: Requirement) -> list[Link]:
        from packaging.utils import canonicalize_name

        if source_type == "index":
            package_url = urljoin(source_url.rstrip("/") + "/", canonicalize_name(requirement.name) + "/")
        else:
            package_url = source_url

            if not package_url.startswith(("http://", "https://", "file://")):
                package_url = Path(package_url).expanduser().resolve().as_uri()

        if package_url.startswith("file://"):
            return self._collect_file_links(package_url)

        return fetch_simple_page(self.client, package_url)

    @staticmethod
    def _collect_file_links(url: str) -> list[Link]:
        path = Path(unquote(urlparse(url).path))

        if path.is_file():
            return [Link(url=path.resolve().as_uri())]

        if not path.is_dir():
            raise FileNotFoundError(path)

        return [Link(url=item.resolve().as_uri()) for item in path.iterdir() if item.is_file()]

    def _sort_key(self, package: Package) -> tuple[int, Version, int, int, str]:
        link = package.link
        is_yanked = link.yanked is not None

        artifact_preference = source_artifact_priority(link)
        tag_priority = wheel_tag_priority(link, self._tag_priorities)

        return (-int(is_yanked), package.parsed_version, artifact_preference, -tag_priority, link.filename.lower())


def source_artifact_priority(link: Link) -> int:
    filename = link.filename.lower()

    if filename.endswith(".tar.gz") or filename.endswith(".tgz"):
        return 30

    if filename.endswith(".tar.bz2") or filename.endswith(".tar.bz"):
        return 29

    if filename.endswith(".zip"):
        return 28

    if link.is_source_archive:
        return 27

    return 0


def choose_hash(hashes: dict[str, str]) -> tuple[str, str] | None:
    valid_hashes = [
        (algorithm.lower(), digest.lower())
        for algorithm, digest in hashes.items()
        if algorithm.lower() in HASH_ALGORITHMS
    ]

    if not valid_hashes:
        return None

    return max(valid_hashes, key=lambda item: HASH_PREFERENCE.get(item[0], 0))


def calculate_file_hash(path: Path, algorithm: str) -> str:
    digest = hashlib.new(algorithm)

    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(CHUNK_SIZE), b""):
            digest.update(chunk)

    return digest.hexdigest()


def verify_hashes(path: Path, hashes: dict[str, str]) -> bool:
    from loguru import logger

    selected_hash = choose_hash(hashes)

    if selected_hash is None:
        logger.warning("No published hash for {}; only archive readability will be checked", path.name)
        return True

    algorithm, expected = selected_hash
    actual = calculate_file_hash(path, algorithm)

    if actual.lower() != expected.lower():
        logger.error("Hash mismatch for {} using {}: expected {}, got {}", path, algorithm, expected, actual)
        return False

    logger.debug("Verified {} checksum for {}", algorithm, path.name)
    return True


def verify_archive_integrity(path: Path) -> bool:
    import tarfile
    import zipfile
    from loguru import logger

    filename = path.name.lower()

    try:
        if filename.endswith(".whl") or filename.endswith(".zip"):
            with zipfile.ZipFile(path) as archive:
                corrupt_member = archive.testzip()

            if corrupt_member is not None:
                logger.error("Corrupt ZIP member {} in {}", corrupt_member, path)
                return False

            return True

        if any(filename.endswith(suffix) for suffix in SOURCE_SUFFIXES):
            try:
                with tarfile.open(path, mode="r:*") as archive:
                    for _ in archive:
                        pass
                return True
            except tarfile.ReadError:
                logger.debug("Could not inspect {} as a tar archive; skipping tar read check", path.name)
                return True

    except (OSError, tarfile.TarError, zipfile.BadZipFile) as exc:
        logger.error("Archive integrity check failed for {}: {}", path, exc)
        return False

    return True


def remote_file_size(client: httpx.Client, url: str) -> int | None:
    try:
        response = client.head(url, follow_redirects=True)
        response.raise_for_status()

        value = response.headers.get("content-length")
        return int(value) if value and value.isdigit() else None
    except (httpx.HTTPError, ValueError):
        return None


def server_supports_ranges(client: httpx.Client, url: str) -> bool:
    try:
        response = client.head(url, follow_redirects=True)
        response.raise_for_status()

        return response.headers.get("accept-ranges", "").lower() == "bytes"
    except httpx.HTTPError:
        return False


def download_httpx_single(client: httpx.Client, url: str, destination: Path) -> None:
    with client.stream("GET", url) as response:
        response.raise_for_status()

        with destination.open("wb") as file:
            for chunk in response.iter_bytes(CHUNK_SIZE):
                file.write(chunk)


def download_httpx_parallel(url: str, destination: Path, size: int, workers: int = DEFAULT_PARALLEL_WORKERS) -> None:
    from concurrent.futures import ThreadPoolExecutor, as_completed

    workers = min(workers, max(2, (size + CHUNK_SIZE - 1) // CHUNK_SIZE))
    part_dir = destination.with_name(destination.name + ".parts")

    if part_dir.exists():
        shutil.rmtree(part_dir)

    part_dir.mkdir(parents=True, exist_ok=True)

    chunk_span = (size + workers - 1) // workers
    ranges: list[tuple[int, int, Path]] = []

    for index in range(workers):
        start = index * chunk_span
        end = min(size - 1, start + chunk_span - 1)

        if start > end:
            continue

        ranges.append((start, end, part_dir / f"{index:03d}.part"))

    def download_range(start: int, end: int, part_path: Path) -> None:
        headers = {"Range": f"bytes={start}-{end}"}

        with httpx.Client(follow_redirects=True, timeout=httpx.Timeout(90.0, connect=15.0)) as client:
            with client.stream("GET", url, headers=headers) as response:
                if response.status_code != 206:
                    raise httpx.HTTPStatusError(
                        f"Server ignored byte range {start}-{end}", request=response.request, response=response
                    )

                with part_path.open("wb") as file:
                    for chunk in response.iter_bytes(CHUNK_SIZE):
                        file.write(chunk)

        expected_size = end - start + 1
        actual_size = part_path.stat().st_size

        if actual_size != expected_size:
            raise OSError(f"incomplete range {start}-{end}: expected {expected_size}, received {actual_size}")

    try:
        with ThreadPoolExecutor(max_workers=len(ranges)) as executor:
            futures = [executor.submit(download_range, start, end, part_path) for start, end, part_path in ranges]

            for future in as_completed(futures):
                future.result()

        with destination.open("wb") as output:
            for _, _, part_path in ranges:
                with part_path.open("rb") as part:
                    shutil.copyfileobj(part, output, length=CHUNK_SIZE)

        if destination.stat().st_size != size:
            raise OSError(f"download size mismatch: expected {size}, got {destination.stat().st_size}")

    finally:
        shutil.rmtree(part_dir, ignore_errors=True)


def download_requests(url: str, destination: Path) -> None:
    import requests

    try:
        pass
    except ImportError as exc:
        raise RuntimeError("The requests backend requires: pip install requests") from exc

    with requests.get(url, stream=True, timeout=(15, 90)) as response:
        response.raise_for_status()

        with destination.open("wb") as file:
            for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                if chunk:
                    file.write(chunk)


def download_pycurl(url: str, destination: Path) -> None:
    import pycurl

    try:
        pass
    except ImportError as exc:
        raise RuntimeError("The pycurl backend requires: pip install pycurl") from exc

    curl = pycurl.Curl()

    try:
        with destination.open("wb") as file:
            curl.setopt(curl.URL, url)
            curl.setopt(curl.FOLLOWLOCATION, True)
            curl.setopt(curl.CONNECTTIMEOUT, 15)
            curl.setopt(curl.TIMEOUT, 120)
            curl.setopt(curl.WRITEDATA, file)
            curl.perform()

            status = curl.getinfo(curl.RESPONSE_CODE)
            if status >= 400:
                raise OSError(f"HTTP status {status} while downloading {url}")
    finally:
        curl.close()


def download_aria2c(url: str, destination: Path) -> None:
    aria2c = shutil.which("aria2c")

    if aria2c is None:
        raise RuntimeError("aria2c backend selected, but aria2c is not installed or not in PATH")

    command = [
        aria2c,
        "--allow-overwrite=true",
        "--auto-file-renaming=false",
        "--continue=true",
        "--file-allocation=none",
        "--max-connection-per-server=8",
        "--min-split-size=5M",
        "--split=8",
        "--summary-interval=0",
        "--dir",
        str(destination.parent),
        "--out",
        destination.name,
        url,
    ]

    subprocess.run(command, check=True)


def download(link: Link, destination_dir: Path, *, backend: str = "httpx", client: httpx.Client | None = None) -> Path:
    from loguru import logger

    destination_dir.mkdir(parents=True, exist_ok=True)

    if link.is_file:
        source_path = link.file_path

        if not source_path.is_file():
            raise FileNotFoundError(source_path)

        if not verify_hashes(source_path, link.hashes):
            raise ValueError(f"hash mismatch for local artifact: {source_path}")

        if not verify_archive_integrity(source_path):
            raise ValueError(f"invalid archive: {source_path}")

        return source_path

    filename = link.filename or "download.bin"
    destination = destination_dir / filename

    if destination.exists():
        if verify_hashes(destination, link.hashes) and verify_archive_integrity(destination):
            logger.info("Using cached artifact: {}", destination)
            return destination

        logger.warning("Removing invalid cached artifact: {}", destination)
        destination.unlink(missing_ok=True)

    temporary_destination = destination.with_name(destination.name + ".part")
    temporary_destination.unlink(missing_ok=True)

    logger.info("Downloading {} via {}", link.url_without_fragment, backend)

    try:
        if backend == "httpx":
            owns_client = client is None
            active_client = client or httpx.Client(follow_redirects=True, timeout=httpx.Timeout(90.0, connect=15.0))

            try:
                file_size = remote_file_size(active_client, link.url_without_fragment)
                range_supported = server_supports_ranges(active_client, link.url_without_fragment)

                if file_size is not None and file_size > PARALLEL_DOWNLOAD_THRESHOLD and range_supported:
                    logger.info("Using parallel ranged download ({} MiB)", round(file_size / 1024 / 1024, 2))
                    download_httpx_parallel(link.url_without_fragment, temporary_destination, file_size)
                else:
                    download_httpx_single(active_client, link.url_without_fragment, temporary_destination)
            finally:
                if owns_client:
                    active_client.close()

        elif backend == "requests":
            download_requests(link.url_without_fragment, temporary_destination)

        elif backend == "pycurl":
            download_pycurl(link.url_without_fragment, temporary_destination)

        elif backend == "aria2c":
            download_aria2c(link.url_without_fragment, temporary_destination)

        else:
            raise ValueError(f"unsupported backend: {backend}")

        temporary_destination.replace(destination)

        if not verify_hashes(destination, link.hashes):
            destination.unlink(missing_ok=True)
            raise ValueError(f"hash mismatch for {link.url_without_fragment}")

        if not verify_archive_integrity(destination):
            destination.unlink(missing_ok=True)
            raise ValueError(f"archive integrity verification failed: {destination}")

        logger.success("Downloaded {}", destination)
        return destination

    except Exception:
        temporary_destination.unlink(missing_ok=True)
        raise


def parse_python_version(value: str) -> tuple[int, ...]:
    parts = value.split(".")

    if not parts or any(not part.isdigit() for part in parts):
        raise argparse.ArgumentTypeError(f"invalid Python version: {value!r}; expected X.Y")

    return tuple(int(part) for part in parts)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pkgfetch", description=("Find and download Python distributions from PEP 503/691 indexes.")
    )

    parser.add_argument("requirement", type=Requirement, help="PEP 508 requirement, for example: requests>=2.28")

    parser.add_argument(
        "-i",
        "--index-url",
        action="append",
        default=[],
        metavar="URL",
        help=("Simple index URL, repeatable. If omitted: PyPI, Tsinghua, and Yandex are tried in order."),
    )

    parser.add_argument(
        "-f",
        "--find-link",
        action="append",
        default=[],
        metavar="DIR_OR_URL",
        help="Additional find-links source, repeatable.",
    )

    parser.add_argument(
        "-d",
        "--dest",
        type=Path,
        default=Path("."),
        metavar="DIR",
        help="Download destination directory, default: current directory.",
    )

    parser.add_argument(
        "-b",
        "--backend",
        choices=("httpx", "requests", "pycurl", "aria2c"),
        default="httpx",
        help=(
            "Download backend. httpx supports internal parallel range downloads; "
            "aria2c uses external parallel downloading."
        ),
    )

    parser.add_argument(
        "--py-version", type=parse_python_version, default=None, metavar="X.Y", help="Override target Python version."
    )

    parser.add_argument(
        "--platform", action="append", default=[], metavar="TAG", help="Override target platform tag, repeatable."
    )

    parser.add_argument("--abi", action="append", default=[], metavar="TAG", help="Override ABI tag, repeatable.")

    parser.add_argument(
        "--impl", default=None, metavar="IMPL", help="Override Python implementation, for example cp or pp."
    )

    binary_group = parser.add_mutually_exclusive_group()

    binary_group.add_argument(
        "--no-binary", action="store_true", help="Exclude wheels and select source archives only."
    )

    binary_group.add_argument("--only-binary", action="store_true", help="Select wheels only.")

    parser.add_argument("--pre", action="store_true", help="Allow pre-release versions.")

    parser.add_argument(
        "-a", "--all", action="store_true", help="Download every matching candidate, rather than only the best."
    )

    parser.add_argument("-j", "--json", action="store_true", help="Print JSON metadata.")

    parser.add_argument(
        "--no-download", action="store_true", help="Resolve candidates and print metadata without downloading."
    )

    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging.")

    return parser


def configure_logging(verbose: bool) -> None:
    from loguru import logger

    logger.remove()
    logger.add(sys.stderr, level="DEBUG" if verbose else "INFO", format="<level>{level: <8}</level> {message}")


def main(argv: list[str] | None = None) -> int:
    from loguru import logger

    args = build_parser().parse_args(argv)
    configure_logging(args.verbose)

    target_python = TargetPython(
        py_version=args.py_version, abis=args.abi or None, implementation=args.impl, platforms=args.platform or None
    )

    with PackageFinder(index_urls=args.index_url, find_links=args.find_link, target_python=target_python) as finder:
        matches = finder.find_matches(
            args.requirement,
            allow_prereleases=True if args.pre else None,
            no_binary=args.no_binary,
            only_binary=args.only_binary,
        )

        if not matches:
            logger.error("No matching distributions found for {}", args.requirement)
            return 1

        if not args.all:
            matches = matches[:1]

        results: list[dict[str, Any]] = []

        for package in matches:
            metadata = package.as_json()

            if not args.no_download:
                try:
                    local_path = download(
                        package.link,
                        args.dest.expanduser().resolve(),
                        backend=args.backend,
                        client=finder.client if args.backend == "httpx" else None,
                    )
                except (httpx.HTTPError, OSError, RuntimeError, subprocess.CalledProcessError, ValueError) as exc:
                    logger.exception("Download failed for {}: {}", package.link.url_without_fragment, exc)
                    return 2

                metadata["local_path"] = str(local_path)

            results.append(metadata)

    if args.json or args.no_download:
        output: dict[str, Any] | list[dict[str, Any]]
        output = results[0] if len(results) == 1 else results
        print(json.dumps(output, indent=2, ensure_ascii=False))
    else:
        for result in results:
            print(result["local_path"])

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
