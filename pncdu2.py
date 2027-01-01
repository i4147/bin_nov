#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement ncdu2, a Termux disk-usage analyzer that scans a path (walking inside tar and zip archives, nested up to a depth limit) with parallel worker processes, prints a size-sorted tree with human-readable sizes and bars, and can export ncdu-compatible JSON.

## Goal

ncdu2 reimplements ncdu for Termux/Android. Given a directory or file path (default "."), it measures disk usage (st_blocks * 512, du style) and apparent size, then renders a sorted, indented tree on stdout. It walks inside tar-family and zip-family archives found in the tree (nested up to a depth limit): uncompressed member sizes count toward apparent size while the archive itself counts as its compressed on-disk size toward disk usage. Independent subtrees are scanned by worker processes. Errors never abort a scan; they appear as inline error rows and a stderr summary. With -e FILE it also writes an ncdu -o compatible JSON export.

## Interface

Final constants: APP "ncdu2"; VERSION "1.0.0"; UNITS ("B","K","M","G","T","P","E"); BAR_WIDTH 10; COPY_CHUNK 1 MiB; MEM_ARCHIVE_LIMIT 64 MiB; EXPAND_FACTOR 64; MEMBER_LIMIT 2000000; EXPAND_LIMIT 256; DEFAULT_MAX_ARCHIVE_MB 550.0; DEFAULT_MAX_ARCHIVE_DEPTH 3. TAR_SUFFIXES: .tar .tar.gz .tgz .tar.bz2 .tbz2 .tbz .tar.xz .txz .tar.lzma .tlz .tar.zst .tzst; ZIP_SUFFIXES: .zip .jar .whl; ARCHIVE_SUFFIXES merges both, longest first. Kind(Enum), lowercase values FILE, DIR, LINK, ARCHIVE, VDIR, VFILE, VLINK, ERR; KINDS is that order; KIND_CODE maps each Kind to its index; CLOSE is a module-level Close singleton.

Data model (slots dataclasses, frozen where noted): Open(name: str, kind: Kind, own_size: int = 0, own_du: int = 0); Item(name: str, kind: Kind, size: int, du: int, link: str | None = None, err: str | None = None); Close (empty); Descend(gen: Iterator[Event]); Event = Open | Close | Item | Descend (TypeAlias). ChildInfo(kind: Kind, size: int, du: int, link: str | None, flavor: str, excluded: bool, err: str | None), frozen. VDir(kind: Kind = Kind.VDIR, children: dict[str, VDir | VFile] = dict factory); VFile(size: int, kind: Kind = Kind.VFILE, link: str | None = None). Node(name: str, kind: Kind, size: int = 0, du: int = 0, own_du: int = 0, link: str | None = None) uses __slots__, plus items = 0, errs = 0, children = []. Wire(depth, kind, value, alloc, names, links) slots: arrays "h", "b", "q", "q" plus two string lists, one record per Open or Item, depth encoding the nesting level. ScanOpts(one_fs: bool, dev: int, archives: bool, max_arch_size: int, max_arch_depth: int). RenderOpts(apparent: bool, by_name: bool, maxdepth: int), frozen. Task(path: str, flavor: str, parent: Node). ScanResult(node: Node, errors: list[str], elapsed: float, workers_used: int, subtrees: int).

Functions: fold(p: Node, c: Node) -> None; err_path(stack: list[Node], label: str, name: str) -> str; human(n: int) -> str; plural(n: int, word: str) -> str; archive_flavor(name: str) -> str | None; classify(child: Path, o: ScanOpts, seen: set[tuple[int, int]] | None = None) -> ChildInfo; drive(gen: Iterator[Event]) -> Iterator[Event]; build(events: Iterable[Event], label: str) -> tuple[Node, list[str]]; vpath(children: dict[str, VDir | VFile], parts: list[str]) -> dict[str, VDir | VFile]; member_parts(name: str) -> list[str]; load_nested(stream: IO[bytes] | None, fallback_size: int, flavor: str, base: str, label: str, parent: dict[str, VDir | VFile], o: ScanOpts, depth_arch: int, errors: list[str]) -> None; load_tar and load_zip share (src: IO[bytes], label: str, children: dict[str, VDir | VFile], o: ScanOpts, depth_arch: int, errors: list[str]) -> None; emit_vtree(children: dict[str, VDir | VFile]) -> Iterator[Event]; walk_archive(path: Path, size: int, on_disk_du: int, o: ScanOpts, depth_arch: int) -> Iterator[Event]; walk_dir(path: Path, o: ScanOpts, seen: set[tuple[int, int]], depth_arch: int, info: ChildInfo | None = None) -> Iterator[Event]; plan_split(root: Path, root_st: os.stat_result, o: ScanOpts, budget: int) -> tuple[Node, list[Task], list[str]]; err_wire(msg: str) -> Wire; serialize(events: Iterable[Event]) -> Wire; rehydrate(w: Wire, label: str) -> tuple[Node, list[str]]; run_task(path_str: str, flavor: str, o: ScanOpts) -> Wire; progress(done: int, total: int, items: int, label: str, quiet: bool) -> None; progress_end(quiet: bool) -> None; scan_single(root: Path, root_st: os.stat_result, o: ScanOpts) -> tuple[Node, list[str]]; scan(root: Path, root_st: os.stat_result, o: ScanOpts, workers: int, quiet: bool) -> ScanResult; metric(n: Node, o: RenderOpts) -> int; display_suffix(n: Node) -> str; extra(n: Node) -> str; rows(node: Node, depth: int, o: RenderOpts) -> Iterator[str]; render(res: ScanResult, label: str, o: RenderOpts) -> Iterator[str]; export_ncdu(root: Node, out: Path, label: str) -> None; build_parser() -> argparse.ArgumentParser; main(argv: list[str] | None = None) -> int.

CLI (prog ncdu2): positional root, nargs "?", default ".", type Path. -v/--version prints "ncdu2 1.0.0" and exits 0. -d/--depth N int default 1: print depth, 0 unlimited. -a/--apparent flag: apparent sizes instead of disk usage. -s/--sort size|name default size. -x/--one-file-system flag: skip directories on other devices. -p/--workers N int default 0: worker processes, values <= 0 auto, 1 forces in-process scanning. -e/--export FILE Path: JSON export target. -m/--max-archive-mb MB float default 550.0. -M/--max-archive-depth N int default 3. -n/--no-archives flag: never open archives. -q/--quiet flag: suppress stderr progress and error listing. Negative -m and -M clamp to 0 (disabling archive traversal); negative -d means unlimited. Exit codes: 0 success; 1 unscannable root ("ncdu2: cannot scan {root}: {reason}"), scan OSError ("ncdu2: {error}"), or export write failure ("ncdu2: export failed: {error}"); 130 KeyboardInterrupt ("ncdu2: interrupted"); 2 argparse usage errors.

## Behavior & Invariants

Metrics: lstat every path, never follow symlinks. Disk usage = st_blocks * 512; apparent size = st_size. With -x, child directories on another device become zero-size dir placeholders, not descended. Regular files with st_nlink > 1 deduplicate by (st_dev, st_ino) through a shared seen set: the first occurrence keeps sizes, duplicates report zero yet still count as items and are never re-walked as archives. The planner shares one set; each worker directory task starts fresh; archive members never deduplicate.

Archives: an entry is traversed when archives are enabled, it is a regular file whose lowercase name ends in an ARCHIVE_SUFFIXES entry, its size <= max_arch_size, and archive depth < max_arch_depth; the outermost archive is depth 1, each nesting level adds one, depth 0 disables traversal. Tar archives open in any-compression read mode. Member names normalize (backslash reads as slash; empty and "." parts dropped); members containing ".." are skipped. Directory members build VDir scaffolding; a non-directory at an intermediate component is replaced by a VDir. Symlinks become VLINK with target (tar: linkname; zip: detected via the high 16 bits of external_attr, target read from member content, first 256 bytes, utf-8 with replacement, NUL trimmed). Regular members become VFILE clamped to non-negative size. A qualifying nested member loads recursively: content up to MEM_ARCHIVE_LIMIT buffers in memory, larger spills in COPY_CHUNK pieces to a temp file (prefix "ncdu2-", suffix ".part") always closed and unlinked; failure degrades it to VFile(fallback_size) plus "{label}: nested archive unreadable: {reason}". Past MEMBER_LIMIT members, or cumulative uncompressed size above max_arch_size * EXPAND_FACTOR, stops enumeration with "{label}: member limit (2000000) reached, truncated" or "{label}: expansion limit reached, truncated". A top-level archive that cannot be opened or parsed degrades to a plain file row with its on-disk size.

Tree and errors: DIR nodes carry their own stat size and block usage; fold accumulates child size, du, items (non-error entries) and errs upward; an ERR child adds one error and no size. On close, an ARCHIVE node with own_du > 0 gets du = own_du: real archives report compressed on-disk usage, virtual nested archives the sum of their members. Every error message reads "path: reason", qualified from the user-given root (archive-internal errors use the archive file name); nameless error events carry their message verbatim. A lone top-level Item becomes the root; an empty scan raises ValueError("{label}: empty scan").

Parallelism: plan_split breadth-expands from the root in process: child errors record the full path, excluded dirs become placeholders, files fold in, archive candidates and unexpanded subdirectories become Tasks (path string, flavor or empty for dirs, parent Node); expansion stops at EXPAND_LIMIT directories or once tasks plus pending queue reach budget = max(8, workers * 4) after the first expansion. Invariant: every directory appears exactly once at its true depth, and a task's rehydrated subtree (rooted at the task path) folds into its parent directory's node. workers == 1 scans tasks sequentially in process; otherwise a ProcessPoolExecutor (fork start method when available) with min(workers, len(tasks)) workers runs run_task, which receives only (path, flavor, ScanOpts) and returns a Wire, so no tree is pickled. Worker failures fold err_wire("{path}: worker failed: {reason}") as an error node; run_task wraps everything so "{path}: scan failed: {reason}" is the fallback wire. On interruption, pending futures are cancelled before propagating.

Rendering: stdout gets "ncdu2 {VERSION} - {label}", a summary line "items: N  disk usage: H  apparent size: H  errors: N  time: T.TTs  workers: N  subtrees: N", a blank line, the root row with a full bar, then rows. rows sorts children by name or (-metric, name); each row shows the human metric right-aligned in 5 columns, a BAR_WIDTH bar of "#" scaled to the largest non-error sibling (rounded), two spaces per level, the name plus suffix ("/" dirs and VDIR, "@" links and VLINK, else none), " -> target" (48 chars) for links, then extras: dirs "(N files, M dirs)" (plural s unless the count is 1), or "(empty)" / "(N errors)", errors appended ", N errors"; archives "(archive: N items, SIZE inside, SIZE on disk)" with positive on-disk usage, else "(nested archive: N items, SIZE inside)". Error rows show "?", an empty bar, "! " plus the message truncated to 120 chars. maxdepth 0 is unlimited. human sizes step UNITS at 1024, one decimal below 10 else integer, 0B for zero. stdout is reconfigured with errors="replace" (best effort); every line is newline-terminated. Unless quiet or stderr is not a tty, a carriage-return progress line "ncdu2: scanning {label}: {done}/{total} subtrees, {items:,} items" runs while tasks execute, erased by progress_end. Afterward stderr lists the first 50 errors as "ncdu2: error: {message}" plus "... and N more errors" when truncated, unless quiet.

Export: before printing, export_ncdu writes [1, 2, {"progname": "ncdu2", "progver": "1.0.0", "timestamp": epoch}, tree]; containers (DIR, VDIR, ARCHIVE) are arrays [info, child, ...], files are dicts {"name": ..., "asize": size, "dsize": du} with "notreg": true for links and "read_error": true for errors; empty names become "[error]"; compact separators, ASCII-escaped; the root entry is named os.path.abspath(root). Write failure exits 1 without the listing; success notes "ncdu2: export written to {file}" on stderr unless quiet.

Edges: a non-directory root goes through scan_single: symlink root yields a LINK node with target; a qualifying archive root yields an archive tree; anything else (fifo, socket) yields a FILE node with its stat size. An empty directory renders "(empty)". stat and iterdir failures inside the tree degrade to error entries, never aborts.

## Constraints

Shebang exactly #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations; stdlib only. Top-level imports: argparse, array, collections.abc, contextlib, dataclasses, enum, io, json, os, pathlib, shutil, signal, stat, sys, tempfile, time, typing. tarfile and zipfile import lazily inside the loaders, concurrent.futures and multiprocessing lazily inside scan (fast startup on Android). Keep the streaming design: walk_dir and walk_archive emit events; drive flattens Descend chains with an explicit stack so deep trees cannot overflow the Python stack; build, serialize and rehydrate stay iterative; rows may recurse but main and run_task raise the recursion limit to 20000. Node uses __slots__. ScanOpts and Wire must stay picklable. Exactly one lstat per entry; file content is read only through tarfile/zipfile streams for archive members. main installs SIGPIPE as SIG_DFL when available.

## Known Issues

The source plan_split enqueued subdirectories with their grandparent node, so planner-expanded directories beyond the first level collapsed: contents attached to the wrong parent and intermediate levels vanished from the listing (totals stayed right, hierarchy did not). The invariant above is the corrected behavior. The source also dropped the failure reason for named error events (messages became path only); every error message must end with ": reason".
"""

from __future__ import annotations
import argparse
from array import array
from collections.abc import Callable, Iterable, Iterator
import contextlib
from dataclasses import dataclass, field
from enum import Enum
import io
import json
import os
from pathlib import Path
import shutil
import signal
import stat
import sys
import tempfile
import time
from typing import IO, TYPE_CHECKING, Any, Final, TypeAlias


APP: Final[str] = "ncdu2"
VERSION: Final[str] = "1.0.0"
UNITS: Final[tuple[str, ...]] = ("B", "K", "M", "G", "T", "P", "E")
BAR_WIDTH: Final[int] = 10
COPY_CHUNK: Final[int] = 1 << 20
MEM_ARCHIVE_LIMIT: Final[int] = 64 << 20
EXPAND_FACTOR: Final[int] = 64
MEMBER_LIMIT: Final[int] = 2_000_000
EXPAND_LIMIT: Final[int] = 256
DEFAULT_MAX_ARCHIVE_MB: Final[float] = 550.0
DEFAULT_MAX_ARCHIVE_DEPTH: Final[int] = 3
TAR_SUFFIXES: Final[tuple[str, ...]] = (
    ".tar",
    ".tar.gz",
    ".tgz",
    ".tar.bz2",
    ".tbz2",
    ".tbz",
    ".tar.xz",
    ".txz",
    ".tar.lzma",
    ".tlz",
    ".tar.zst",
    ".tzst",
)
ZIP_SUFFIXES: Final[tuple[str, ...]] = (".zip", ".jar", ".whl")
ARCHIVE_SUFFIXES: Final[tuple[str, ...]] = tuple(sorted(TAR_SUFFIXES + ZIP_SUFFIXES, key=len, reverse=True))


class Kind(Enum):
    FILE = "file"
    DIR = "dir"
    LINK = "link"
    ARCHIVE = "archive"
    VDIR = "vdir"
    VFILE = "vfile"
    VLINK = "vlink"
    ERR = "err"


@dataclass(slots=True, frozen=True)
class Open:
    name: str
    kind: Kind
    own_size: int = 0
    own_du: int = 0


@dataclass(slots=True, frozen=True)
class Close:
    pass


@dataclass(slots=True, frozen=True)
class Item:
    name: str
    kind: Kind
    size: int
    du: int
    link: str | None = None
    err: str | None = None


@dataclass(slots=True)
class Descend:
    gen: Iterator[Event]


CLOSE: Final[Close] = Close()
Event: TypeAlias = Open | Close | Item | Descend
KINDS: Final[tuple[Kind, ...]] = (
    Kind.FILE,
    Kind.DIR,
    Kind.LINK,
    Kind.ARCHIVE,
    Kind.VDIR,
    Kind.VFILE,
    Kind.VLINK,
    Kind.ERR,
)
KIND_CODE: Final[dict[Kind, int]] = {k: i for i, k in enumerate(KINDS)}


@dataclass(slots=True, frozen=True)
class ChildInfo:
    kind: Kind
    size: int
    du: int
    link: str | None
    flavor: str
    excluded: bool
    err: str | None


@dataclass(slots=True)
class VDir:
    kind: Kind = Kind.VDIR
    children: dict[str, VDir | VFile] = field(default_factory=dict)


@dataclass(slots=True)
class VFile:
    size: int
    kind: Kind = Kind.VFILE
    link: str | None = None


class Node:
    __slots__ = ("children", "du", "errs", "items", "kind", "link", "name", "own_du", "size")

    def __init__(
        self, name: str, kind: Kind, size: int = 0, du: int = 0, own_du: int = 0, link: str | None = None
    ) -> None:
        self.name: str = name
        self.kind: Kind = kind
        self.size: int = size
        self.du: int = du
        self.own_du: int = own_du
        self.items: int = 0
        self.errs: int = 0
        self.link: str | None = link
        self.children: list[Node] = []


@dataclass(slots=True)
class Wire:
    depth: array[int]
    kind: array[int]
    value: array[int]
    alloc: array[int]
    names: list[str]
    links: list[str]


@dataclass(slots=True)
class ScanOpts:
    one_fs: bool
    dev: int
    archives: bool
    max_arch_size: int
    max_arch_depth: int


@dataclass(slots=True, frozen=True)
class RenderOpts:
    apparent: bool
    by_name: bool
    maxdepth: int


@dataclass(slots=True)
class Task:
    path: str
    flavor: str
    parent: Node


@dataclass(slots=True)
class ScanResult:
    node: Node
    errors: list[str]
    elapsed: float
    workers_used: int
    subtrees: int


def fold(p: Node, c: Node) -> None:
    p.children.append(c)
    if c.kind is Kind.ERR:
        p.errs += c.errs or 1
        return
    p.size += c.size
    p.du += c.du
    p.items += 1 + c.items
    p.errs += c.errs


def err_path(stack: list[Node], label: str, name: str) -> str:
    parts: list[str] = [n.name for n in stack[1:]]
    parts.append(name)
    joined: str = "/".join(p for p in parts if p)
    return f"{label}/{joined}" if joined else label


def human(n: int) -> str:
    if n <= 0:
        return "0B"
    x: float = float(n)
    unit: str = "B"
    for unit in UNITS:
        if x < 1024:
            break
        x /= 1024
    if x < 10:
        return f"{x:.1f}{unit}"
    return f"{x:.0f}{unit}"


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def archive_flavor(name: str) -> str | None:
    low: str = name.lower()
    for suf in ARCHIVE_SUFFIXES:
        if low.endswith(suf):
            return "zip" if suf in ZIP_SUFFIXES else "tar"
    return None


def classify(child: Path, o: ScanOpts, seen: set[tuple[int, int]] | None = None) -> ChildInfo:

    try:
        st: os.stat_result = child.stat(follow_symlinks=False)
    except OSError as e:
        return ChildInfo(Kind.ERR, 0, 0, None, "", False, e.strerror or str(e))
    du: int = getattr(st, "st_blocks", 0) * 512
    mode: int = st.st_mode
    if stat.S_ISLNK(mode):
        target: str | None = None
        with contextlib.suppress(OSError):
            target = os.readlink(child)
        return ChildInfo(Kind.LINK, st.st_size, du, target, "", False, None)
    if stat.S_ISDIR(mode):
        excluded: bool = o.one_fs and st.st_dev != o.dev
        return ChildInfo(Kind.DIR, st.st_size, du, None, "", excluded, None)
    flavor: str = ""
    if o.archives and stat.S_ISREG(mode):
        flavor = archive_flavor(child.name) or ""
    if stat.S_ISREG(mode) and st.st_nlink > 1 and seen is not None:
        key: tuple[int, int] = (st.st_dev, st.st_ino)
        if key in seen:
            return ChildInfo(Kind.FILE, 0, 0, None, flavor, False, None)
        seen.add(key)
    return ChildInfo(Kind.FILE, st.st_size, du, None, flavor, False, None)


def drive(gen: Iterator[Event]) -> Iterator[Event]:
    stack: list[Iterator[Event]] = [gen]
    while stack:
        ev: Event | None = next(stack[-1], None)
        if ev is None:
            stack.pop()
        elif isinstance(ev, Descend):
            stack.append(ev.gen)
        else:
            yield ev


def build(events: Iterable[Event], label: str) -> tuple[Node, list[str]]:
    root: Node | None = None
    stack: list[Node] = []
    errors: list[str] = []
    for ev in events:
        if isinstance(ev, Open):
            node: Node = Node(ev.name, ev.kind, ev.own_size if ev.kind is Kind.DIR else 0, ev.own_du, ev.own_du)
            if not stack and root is None:
                root = node
            stack.append(node)
        elif isinstance(ev, Item):
            if not stack:
                if root is not None:
                    continue
                if ev.err is not None:
                    leaf: Node = Node(ev.name, Kind.ERR, link=ev.err)
                    errors.append(leaf.link or ev.err)
                else:
                    leaf = Node(ev.name, ev.kind, ev.size, ev.du, link=ev.link)
                root = leaf
                continue
            if ev.err is not None:
                full: str = err_path(stack, label, ev.name) if ev.name else ev.err
                leaf: Node = Node(ev.name, Kind.ERR, link=full)
                errors.append(full)
                fold(stack[-1], leaf)
            else:
                fold(stack[-1], Node(ev.name, ev.kind, ev.size, ev.du, link=ev.link))
        elif isinstance(ev, Close):
            if not stack:
                continue
            node = stack.pop()
            if node.kind is Kind.ARCHIVE and node.own_du > 0:
                node.du = node.own_du
            if stack:
                fold(stack[-1], node)
    if root is None:
        msg = f"{label}: empty scan"
        raise ValueError(msg)
    return root, errors


def vpath(children: dict[str, VDir | VFile], parts: list[str]) -> dict[str, VDir | VFile]:
    cur: dict[str, VDir | VFile] = children
    for part in parts:
        node: VDir | VFile | None = cur.get(part)
        if not isinstance(node, VDir):
            node = VDir()
            cur[part] = node
        cur = node.children
    return cur


def member_parts(name: str) -> list[str]:
    return [p for p in name.replace("\\", "/").split("/") if p not in ("", ".")]


def load_nested(
    stream: IO[bytes] | None,
    fallback_size: int,
    flavor: str,
    base: str,
    label: str,
    parent: dict[str, VDir | VFile],
    o: ScanOpts,
    depth_arch: int,
    errors: list[str],
) -> None:

    if stream is None:
        parent[base] = VFile(fallback_size)
        return
    loader: Callable[[IO[bytes], str, dict[str, VDir | VFile], ScanOpts, int, list[str]], None]
    loader = load_tar if flavor == "tar" else load_zip
    nd: VDir = VDir(kind=Kind.ARCHIVE)
    fh: IO[bytes] | None = None
    tmp: str | None = None
    try:
        if fallback_size <= MEM_ARCHIVE_LIMIT:
            buf: io.BytesIO = io.BytesIO()
            shutil.copyfileobj(stream, buf, COPY_CHUNK)
            buf.seek(0)
            fh = buf
        else:
            fd: int
            fd, tmp = tempfile.mkstemp(prefix=f"{APP}-", suffix=".part")
            with os.fdopen(fd, "wb") as dst:
                shutil.copyfileobj(stream, dst, COPY_CHUNK)
            fh = open(tmp, "rb")
        loader(fh, label, nd.children, o, depth_arch + 1, errors)
        parent[base] = nd
    except Exception as e:
        errors.append(f"{label}: nested archive unreadable: {e}")
        parent[base] = VFile(fallback_size)
    finally:
        if fh is not None:
            fh.close()
        if tmp is not None:
            with contextlib.suppress(OSError):
                os.unlink(tmp)


def load_tar(
    src: IO[bytes], label: str, children: dict[str, VDir | VFile], o: ScanOpts, depth_arch: int, errors: list[str]
) -> None:

    import tarfile

    count: int = 0
    total: int = 0
    with tarfile.open(fileobj=src, mode="r:*") as tf:
        for m in tf:
            count += 1
            if count > MEMBER_LIMIT:
                errors.append(f"{label}: member limit ({MEMBER_LIMIT}) reached, truncated")
                break
            parts: list[str] = member_parts(m.name)
            if not parts or ".." in parts:
                continue
            if m.isdir():
                vpath(children, parts)
                continue
            base: str = parts[-1]
            parent: dict[str, VDir | VFile] = vpath(children, parts[:-1])
            total += max(m.size, 0)
            if total > o.max_arch_size * EXPAND_FACTOR:
                errors.append(f"{label}: expansion limit reached, truncated")
                break
            if m.issym():
                parent[base] = VFile(m.size, Kind.VLINK, m.linkname)
                continue
            flavor: str = ""
            if o.archives and m.isreg():
                flavor = archive_flavor(base) or ""
            if flavor and depth_arch < o.max_arch_depth and 0 < m.size <= o.max_arch_size:
                stream: IO[bytes] | None = None
                if m.isreg():
                    try:
                        stream = tf.extractfile(m)
                    except Exception as e:
                        errors.append(f"{label}/{m.name}: {e}")
                load_nested(stream, m.size, flavor, base, f"{label}/{m.name}", parent, o, depth_arch, errors)
                continue
            parent[base] = VFile(max(m.size, 0))


def load_zip(
    src: IO[bytes], label: str, children: dict[str, VDir | VFile], o: ScanOpts, depth_arch: int, errors: list[str]
) -> None:

    import zipfile

    count: int = 0
    total: int = 0
    with zipfile.ZipFile(src) as zf:
        for info in zf.infolist():
            count += 1
            if count > MEMBER_LIMIT:
                errors.append(f"{label}: member limit ({MEMBER_LIMIT}) reached, truncated")
                break
            parts: list[str] = member_parts(info.filename)
            if not parts or ".." in parts:
                continue
            if info.is_dir():
                vpath(children, parts)
                continue
            base: str = parts[-1]
            parent: dict[str, VDir | VFile] = vpath(children, parts[:-1])
            size: int = max(info.file_size, 0)
            total += size
            if total > o.max_arch_size * EXPAND_FACTOR:
                errors.append(f"{label}: expansion limit reached, truncated")
                break
            mode: int = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                target: str | None = None
                with contextlib.suppress(Exception):
                    target = zf.read(info)[:256].decode("utf-8", "replace").rstrip("\x00")
                parent[base] = VFile(size, Kind.VLINK, target)
                continue
            flavor: str = ""
            if o.archives:
                flavor = archive_flavor(base) or ""
            if flavor and depth_arch < o.max_arch_depth and 0 < size <= o.max_arch_size:
                try:
                    with zf.open(info) as stream:
                        load_nested(
                            stream, size, flavor, base, f"{label}/{info.filename}", parent, o, depth_arch, errors
                        )
                except Exception as e:
                    errors.append(f"{label}/{info.filename}: {e}")
                    parent[base] = VFile(size)
                continue
            parent[base] = VFile(size)


def emit_vtree(children: dict[str, VDir | VFile]) -> Iterator[Event]:
    for name, v in children.items():
        if isinstance(v, VDir):
            yield Open(name, v.kind)
            yield Descend(emit_vtree(v.children))
            yield CLOSE
        else:
            yield Item(name, v.kind, v.size, v.size, link=v.link)


def walk_archive(path: Path, size: int, on_disk_du: int, o: ScanOpts, depth_arch: int) -> Iterator[Event]:
    flavor: str = archive_flavor(path.name or str(path)) or "tar"
    children: dict[str, VDir | VFile] = {}
    errors: list[str] = []
    try:
        with path.open("rb") as fh:
            if flavor == "tar":
                load_tar(fh, path.name or str(path), children, o, depth_arch, errors)
            else:
                load_zip(fh, path.name or str(path), children, o, depth_arch, errors)
    except Exception:
        yield Item(path.name or str(path), Kind.FILE, size, on_disk_du)
        return
    yield Open(path.name or str(path), Kind.ARCHIVE, 0, on_disk_du)
    for msg in errors:
        yield Item("", Kind.ERR, 0, 0, err=msg)
    yield Descend(emit_vtree(children))
    yield CLOSE


def walk_dir(
    path: Path, o: ScanOpts, seen: set[tuple[int, int]], depth_arch: int, info: ChildInfo | None = None
) -> Iterator[Event]:
    if info is None:
        info = classify(path, o)
    if info.err is not None:
        yield Item("", Kind.ERR, 0, 0, err=f"{path}: {info.err}")
        return
    yield Open(path.name or str(path), Kind.DIR, info.size, info.du)
    try:
        for child in path.iterdir():
            ci: ChildInfo = classify(child, o, seen)
            if ci.err is not None:
                yield Item(child.name, Kind.ERR, 0, 0, err=ci.err)
            elif ci.kind is Kind.DIR:
                if ci.excluded:
                    yield Item(child.name, Kind.DIR, 0, 0)
                else:
                    yield Descend(walk_dir(child, o, seen, depth_arch, ci))
            elif ci.kind is Kind.FILE and ci.flavor and depth_arch < o.max_arch_depth and ci.size <= o.max_arch_size:
                yield Descend(walk_archive(child, ci.size, ci.du, o, depth_arch + 1))
            else:
                yield Item(child.name, ci.kind, ci.size, ci.du, link=ci.link)
    except OSError as e:
        yield Item("", Kind.ERR, 0, 0, err=f"{path}: {e.strerror or e}")
    yield CLOSE


def plan_split(root: Path, root_st: os.stat_result, o: ScanOpts, budget: int) -> tuple[Node, list[Task], list[str]]:
    errors: list[str] = []
    seen: set[tuple[int, int]] = set()
    root_node: Node = Node(root.name or str(root), Kind.DIR, root_st.st_size, getattr(root_st, "st_blocks", 0) * 512)
    tasks: list[Task] = []
    queue: list[tuple[Node, Path]] = [(root_node, root)]
    expansions: int = 0
    while queue:
        if expansions >= EXPAND_LIMIT:
            break
        if expansions > 0 and len(tasks) + len(queue) >= budget:
            break
        parent, dpath = queue.pop(0)
        expansions += 1
        try:
            for child in dpath.iterdir():
                info: ChildInfo = classify(child, o, seen)
                if info.err is not None:
                    msg: str = f"{dpath / child.name}: {info.err}"
                    errors.append(msg)
                    fold(parent, Node(child.name, Kind.ERR, link=msg))
                elif info.kind is Kind.DIR and not info.excluded:
                    queue.append((parent, child))
                elif info.kind is Kind.DIR:
                    fold(parent, Node(child.name, Kind.DIR, 0, 0))
                elif info.kind is Kind.FILE and info.flavor and o.max_arch_depth >= 1 and info.size <= o.max_arch_size:
                    tasks.append(Task(str(child), info.flavor, parent))
                else:
                    fold(parent, Node(child.name, info.kind, info.size, info.du, link=info.link))
        except OSError as e:
            errors.append(f"{dpath}: {e.strerror or e}")
    for parent, dpath in queue:
        tasks.append(Task(str(dpath), "", parent))
    return root_node, tasks, errors


def err_wire(msg: str) -> Wire:
    w: Wire = Wire(array("h"), array("b"), array("q"), array("q"), [""], [msg])
    w.depth.append(1)
    w.kind.append(KIND_CODE[Kind.ERR])
    w.value.append(0)
    w.alloc.append(0)
    return w


def serialize(events: Iterable[Event]) -> Wire:
    w: Wire = Wire(array("h"), array("b"), array("q"), array("q"), [], [])
    cur: int = 0
    for ev in events:
        if isinstance(ev, Open):
            cur += 1
            w.depth.append(cur)
            w.kind.append(KIND_CODE[ev.kind])
            w.value.append(ev.own_size if ev.kind is Kind.DIR else 0)
            w.alloc.append(ev.own_du)
            w.names.append(ev.name)
            w.links.append("")
        elif isinstance(ev, Item):
            w.depth.append(cur + 1)
            w.names.append(ev.name)
            if ev.err is not None:
                w.kind.append(KIND_CODE[Kind.ERR])
                w.value.append(0)
                w.alloc.append(0)
                w.links.append(ev.err)
            else:
                w.kind.append(KIND_CODE[ev.kind])
                w.value.append(ev.size)
                w.alloc.append(ev.du)
                w.links.append(ev.link or "")
        elif isinstance(ev, Close):
            cur -= 1
    return w


def rehydrate(w: Wire, label: str) -> tuple[Node, list[str]]:
    root: Node | None = None
    stack: list[Node] = []
    errors: list[str] = []

    def close_top() -> None:
        node: Node = stack.pop()
        if node.kind is Kind.ARCHIVE and node.own_du > 0:
            node.du = node.own_du
        if stack:
            fold(stack[-1], node)

    for i in range(len(w.depth)):
        d: int = w.depth[i]
        while len(stack) >= d:
            close_top()
        kind: Kind = KINDS[w.kind[i]]
        value: int = w.value[i]
        alloc: int = w.alloc[i]
        name: str = w.names[i]
        link: str | None = w.links[i] or None
        if kind is Kind.ERR:
            full: str = err_path(stack, label, name) if name else (link or name)
            leaf: Node = Node(name, Kind.ERR, link=full)
            if not stack:
                return leaf, [full]
            errors.append(full)
            fold(stack[-1], leaf)
            continue
        if kind in (Kind.DIR, Kind.VDIR, Kind.ARCHIVE):
            node = Node(name, kind, value if kind is Kind.DIR else 0, alloc, alloc, link)
            if not stack and root is None:
                root = node
            stack.append(node)
        else:
            node = Node(name, kind, value, alloc, link=link)
            if not stack:
                return node, errors
            fold(stack[-1], node)
    while stack:
        close_top()
    if root is None:
        msg = f"{label}: empty scan"
        raise ValueError(msg)
    return root, errors


def run_task(path_str: str, flavor: str, o: ScanOpts) -> Wire:
    sys.setrecursionlimit(20000)
    path: Path = Path(path_str)
    try:
        if flavor:
            st: os.stat_result = path.stat(follow_symlinks=False)
            on_disk: int = getattr(st, "st_blocks", 0) * 512
            if st.st_size > o.max_arch_size:
                gen: Iterator[Event] = iter((Item(path.name or path_str, Kind.FILE, st.st_size, on_disk),))
            else:
                gen = walk_archive(path, st.st_size, on_disk, o, 1)
        else:
            gen = walk_dir(path, o, set(), 0)
        return serialize(drive(gen))
    except Exception as e:
        return err_wire(f"{path_str}: scan failed: {e}")


def progress(done: int, total: int, items: int, label: str, quiet: bool) -> None:
    if quiet:
        return
    print(f"\r{APP}: scanning {label}: {done}/{total} subtrees, {items:,} items", end="", file=sys.stderr, flush=True)


def progress_end(quiet: bool) -> None:
    if quiet:
        return
    print("\r" + " " * 100 + "\r", end="", file=sys.stderr, flush=True)


def scan_single(root: Path, root_st: os.stat_result, o: ScanOpts) -> tuple[Node, list[str]]:

    mode: int = root_st.st_mode
    du: int = getattr(root_st, "st_blocks", 0) * 512
    if stat.S_ISLNK(mode):
        target: str | None = None
        with contextlib.suppress(OSError):
            target = os.readlink(root)
        return Node(root.name or str(root), Kind.LINK, root_st.st_size, du, link=target), []
    flavor: str | None = archive_flavor(root.name)
    if (
        stat.S_ISREG(mode)
        and o.archives
        and flavor is not None
        and o.max_arch_depth >= 1
        and root_st.st_size <= o.max_arch_size
    ):
        return build(drive(walk_archive(root, root_st.st_size, du, o, 1)), str(root))
    return Node(root.name or str(root), Kind.FILE, root_st.st_size, du), []


def scan(root: Path, root_st: os.stat_result, o: ScanOpts, workers: int, quiet: bool) -> ScanResult:

    import concurrent.futures as cf
    import multiprocessing as mp

    t0: float = time.perf_counter()
    errors: list[str] = []
    subtrees: int = 0
    workers_used: int = 1
    label: str = str(root)
    if not stat.S_ISDIR(root_st.st_mode):
        node, errs = scan_single(root, root_st, o)
        return ScanResult(node, errs, time.perf_counter() - t0, 1, 0)
    budget: int = max(8, workers * 4)
    root_node, tasks, plan_errors = plan_split(root, root_st, o, budget)
    errors.extend(plan_errors)
    subtrees = len(tasks)
    if tasks:
        if workers == 1:
            done: int = 0
            for t in tasks:
                n, errs = rehydrate(run_task(t.path, t.flavor, o), t.path)
                errors.extend(errs)
                fold(t.parent, n)
                done += 1
                progress(done, len(tasks), root_node.items, label, quiet)
            progress_end(quiet)
        else:
            methods: list[str] = mp.get_all_start_methods()
            ctx: mp.context.BaseContext = mp.get_context("fork") if "fork" in methods else mp.get_context()
            workers_used = min(workers, len(tasks))
            ex: cf.ProcessPoolExecutor = cf.ProcessPoolExecutor(max_workers=workers_used, mp_context=ctx)
            try:
                fut_to_task: dict[cf.Future, Task] = {ex.submit(run_task, t.path, t.flavor, o): t for t in tasks}
                done = 0
                for fut in cf.as_completed(fut_to_task):
                    t: Task = fut_to_task[fut]
                    try:
                        wire: Wire = fut.result()
                    except Exception as e:
                        wire = err_wire(f"{t.path}: worker failed: {e}")
                    n, errs = rehydrate(wire, t.path)
                    errors.extend(errs)
                    fold(t.parent, n)
                    done += 1
                    progress(done, len(fut_to_task), root_node.items, label, quiet)
            except BaseException:
                ex.shutdown(wait=False, cancel_futures=True)
                raise
            ex.shutdown(wait=True)
            progress_end(quiet)
    return ScanResult(root_node, errors, time.perf_counter() - t0, workers_used, subtrees)


def metric(n: Node, o: RenderOpts) -> int:
    return n.size if o.apparent else n.du


def display_suffix(n: Node) -> str:
    if n.kind is Kind.DIR or n.kind is Kind.VDIR:
        return "/"
    if n.kind is Kind.LINK or n.kind is Kind.VLINK:
        return "@"
    return ""


def extra(n: Node) -> str:
    if n.kind is Kind.DIR or n.kind is Kind.VDIR:
        files: int = sum(
            1 for c in n.children if c.kind in (Kind.FILE, Kind.LINK, Kind.VFILE, Kind.VLINK, Kind.ARCHIVE)
        )
        dirs: int = sum(1 for c in n.children if c.kind in (Kind.DIR, Kind.VDIR))
        if files == 0 and dirs == 0:
            if n.errs:
                return f" ({plural(n.errs, 'error')})"
            return " (empty)"
        text: str = f" ({plural(files, 'file')}, {plural(dirs, 'dir')})"
        if n.errs:
            text += f", {plural(n.errs, 'error')}"
        return text
    if n.kind is Kind.ARCHIVE:
        inside: str = f"{n.items} items, {human(n.size)} inside"
        if n.own_du > 0:
            return f" (archive: {inside}, {human(n.own_du)} on disk)"
        return f" (nested archive: {inside})"
    return ""


def rows(node: Node, depth: int, o: RenderOpts) -> Iterator[str]:
    if o.maxdepth and depth > o.maxdepth:
        return
    order: list[Node] = sorted(
        node.children, key=(lambda c: c.name) if o.by_name else (lambda c: (-metric(c, o), c.name))
    )
    top: int = max((metric(c, o) for c in order if c.kind is not Kind.ERR), default=0)
    for c in order:
        m: int = metric(c, o)
        if c.kind is Kind.ERR:
            yield f"{'?':>5} [{' ' * BAR_WIDTH}]  {'  ' * (depth - 1)}! {(c.link or c.name)[:120]}"
            continue
        filled: int = 0 if top == 0 else round(BAR_WIDTH * m / top)
        bar: str = "#" * filled
        text: str = f"{human(m):>5} [{bar:<{BAR_WIDTH}}]  {'  ' * (depth - 1)}{c.name}{display_suffix(c)}"
        if c.link is not None and c.kind in (Kind.LINK, Kind.VLINK):
            text += f" -> {c.link[:48]}"
        text += extra(c)
        yield text
        if c.children and (not o.maxdepth or depth < o.maxdepth):
            yield from rows(c, depth + 1, o)


def render(res: ScanResult, label: str, o: RenderOpts) -> Iterator[str]:
    root: Node = res.node
    m: int = metric(root, o)
    yield f"{APP} {VERSION} - {label}"
    yield (
        f"items: {root.items:,}  disk usage: {human(root.du)}  apparent size: {human(root.size)}"
        f"  errors: {root.errs}  time: {res.elapsed:.2f}s  workers: {res.workers_used}"
        f"  subtrees: {res.subtrees}"
    )
    yield ""
    root_row: str = f"{human(m):>5} [{'#' * BAR_WIDTH}]  {label}{display_suffix(root)}"
    yield root_row + extra(root)
    if root.children:
        yield from rows(root, 1, o)


def export_ncdu(root: Node, out: Path, label: str) -> None:

    def info(n: Node, name: str) -> dict[str, Any]:
        d: dict[str, Any] = {"name": name or "[error]", "asize": n.size, "dsize": n.du}
        if n.kind is Kind.LINK or n.kind is Kind.VLINK:
            d["notreg"] = True
        if n.kind is Kind.ERR:
            d["read_error"] = True
        return d

    def entry(n: Node, name: str) -> Any:
        if n.kind in (Kind.DIR, Kind.VDIR, Kind.ARCHIVE):
            arr: list[Any] = [info(n, name)]
            for c in n.children:
                arr.append(entry(c, c.name))
            return arr
        return info(n, n.name)

    payload: list[Any] = [
        1,
        2,
        {"progname": APP, "progver": VERSION, "timestamp": int(time.time())},
        entry(root, label),
    ]
    with out.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=True, separators=(",", ":"))


def build_parser() -> argparse.ArgumentParser:
    p: argparse.ArgumentParser = argparse.ArgumentParser(
        prog=APP,
        description=(
            "disk usage analyzer with archive traversal (ncdu, reimagined):"
            " scans a directory tree with pathlib, walks inside tar/zip archives"
            " (nested up to a depth limit), and prints a size-sorted listing."
        ),
        epilog=(
            "sizes default to allocated disk blocks (like du); --apparent switches to file"
            " sizes. archive contents are virtual entries: they count as uncompressed sizes"
            " toward apparent size, while the archive itself still counts as its compressed"
            " on-disk size toward disk usage."
        ),
    )
    p.add_argument("-v", "--version", action="version", version=f"{APP} {VERSION}")
    p.add_argument("root", nargs="?", default=".", type=Path, help="directory or file to scan (default: .)")
    p.add_argument(
        "-d", "--depth", type=int, default=1, metavar="N", help="tree depth to print, 0 = unlimited (default: 1)"
    )
    p.add_argument(
        "-a", "--apparent", action="store_true", help="show apparent (uncompressed) sizes instead of disk usage"
    )
    p.add_argument("-s", "--sort", choices=("size", "name"), default="size", help="sort order (default: size)")
    p.add_argument("-x", "--one-file-system", action="store_true", help="skip directories on other filesystems")
    p.add_argument(
        "-p", "--workers", type=int, default=0, metavar="N", help="scan worker processes, 0 = auto (default: 0)"
    )
    p.add_argument(
        "-e", "--export", type=Path, metavar="FILE", help="also write an ncdu-compatible JSON export (ncdu -o format)"
    )
    p.add_argument(
        "-m",
        "--max-archive-mb",
        type=float,
        default=DEFAULT_MAX_ARCHIVE_MB,
        metavar="MB",
        help="maximum archive size in MB to walk inside (default: 550)",
    )
    p.add_argument(
        "-M",
        "--max-archive-depth",
        type=int,
        default=DEFAULT_MAX_ARCHIVE_DEPTH,
        metavar="N",
        help="maximum nested archive depth (default: 3)",
    )
    p.add_argument("-n", "--no-archives", action="store_true", help="never open archives, treat them as plain files")
    p.add_argument("-q", "--quiet", action="store_true", help="suppress progress and error listing on stderr")
    return p


def main(argv: list[str] | None = None) -> int:

    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    args: argparse.Namespace = build_parser().parse_args(argv)
    sys.setrecursionlimit(20000)
    root: Path = args.root
    try:
        root_st: os.stat_result = root.stat(follow_symlinks=False)
    except OSError as e:
        print(f"{APP}: cannot scan {root}: {e.strerror or e}", file=sys.stderr)
        return 1
    workers: int = max(1, args.workers if args.workers > 0 else (os.cpu_count() or 1))
    o: ScanOpts = ScanOpts(
        one_fs=args.one_file_system,
        dev=root_st.st_dev,
        archives=not args.no_archives,
        max_arch_size=max(0, round(args.max_archive_mb * 1024 * 1024)),
        max_arch_depth=max(0, args.max_archive_depth),
    )
    quiet: bool = args.quiet or not sys.stderr.isatty()
    try:
        res: ScanResult = scan(root, root_st, o, workers, quiet)
    except KeyboardInterrupt:
        print(f"{APP}: interrupted", file=sys.stderr)
        return 130
    except OSError as e:
        print(f"{APP}: {e}", file=sys.stderr)
        return 1
    ro: RenderOpts = RenderOpts(apparent=args.apparent, by_name=args.sort == "name", maxdepth=max(0, args.depth))
    try:
        sys.stdout.reconfigure(errors="replace")  # ty: ignore
    except (AttributeError, ValueError):
        pass
    if args.export is not None:
        try:
            export_ncdu(res.node, args.export, os.path.abspath(root))
        except OSError as e:
            print(f"{APP}: export failed: {e}", file=sys.stderr)
            return 1
        if not args.quiet:
            print(f"{APP}: export written to {args.export}", file=sys.stderr)
    sys.stdout.writelines(f"{line}\n" for line in render(res, str(root), ro))
    sys.stdout.flush()
    if not args.quiet:
        for msg in res.errors[:50]:
            print(f"{APP}: error: {msg}", file=sys.stderr)
        if len(res.errors) > 50:
            print(f"{APP}: ... and {len(res.errors) - 50} more errors", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
