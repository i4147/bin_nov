#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement furls, a Termux CLI that recursively harvests URLs from every file under the current directory (looking inside zip, wheel, tar-family and .tar.zst archives with nested recursion), writes the sorted unique URLs to an output file, and separately records GitHub repository links.

## Goal
Scan the current directory tree, extract http/https URLs from file contents and archive members, deduplicate them, append or create an output file (default urls.txt) with one URL per line, and save any GitHub URLs as owner/repo pairs in repos.txt plus the raw links in gitlinks.txt. Android/Termux context: used to collect links from project dumps, code archives and text files.

## Interface
CLI (argparse):
- `-o` / `--output` (str, default "urls.txt"): output file, one URL per line.
- `-m` / `--max-mb` (float, default DEFAULT_MAX_MB = 15): maximum file/member size to scan, in MB; converted to bytes via int(value * 1024 * 1024).
- `-e` / `--extensions` (str, default ""): comma-separated extensions to scan (e.g. .py,.md); empty means scan everything; parsed into a set of lowercased, stripped tokens and applied to archive members too.
- `--max-recursion` (int, default 999): maximum nested-archive recursion depth.
- No positional arguments: the scan root is always the current directory.
- Exit codes: 0 normally, including "no url found" (printed when nothing was found, then exit); output-write failures print to stderr but do not change the exit code.

Constants: `DEFAULT_MAX_MB` = 15; `EXCLUDE_DIRS` = {".git", "__pycache__"}; `URL_RE` = compiled case-insensitive regex matching http:// or https:// followed by one or more characters excluding whitespace, single and double quotes, angle brackets and parentheses; `GIT_FILE` = Path("gitlinks.txt"); `REPO_FILE` = Path("repos.txt"); `ARCHIVE_SUFFIXES` = tuple exactly (".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tbz2", ".tar.zst", ".tar", ".zip", ".whl", ".zst", ".br", ".xz", ".gz", ".7z", ".tar.7z", ".tar.7z", ".t7z", ".tbz", "tzz") used to decide whether an archive member is itself an archive worth recursing into.

Functions:
- `should_skip_dir(dirname: str) -> bool`: True when any path component is in EXCLUDE_DIRS.
- `find_urls_in_text(text) -> set[str]`: all URL_RE matches with trailing punctuation and quote characters (. , ; : ) ] } > and both quote marks) stripped, non-empty ones kept.
- `decode_bytes_to_text(b) -> str`: try utf-8, then latin-1, then utf-16; fall back to utf-8 with errors ignored.
- `scan_bytes_for_urls(b: bytes, max_bytes, exts, name_hint=None) -> set[str]`: empty set when an extension filter is set and the name_hint extension is not in it; empty set when b exceeds max_bytes; otherwise decode and extract URLs.
- `is_archive_name(name) -> bool`: lowercase name ends with any ARCHIVE_SUFFIXES entry.
- `open_tar_from_zst_path(path) -> tuple[TarFile | None, object | None]`: stream-decompress a .tar.zst through zstandard's ZstdDecompressor().stream_reader into a TemporaryFile in 16384-byte chunks, then tarfile.open(fileobj, mode "r:*"); returns (tarfile, temp file) which the caller must close, or (None, None) after cleanup when the tar cannot be opened.
- `process_zipfile_zipped(zipf: ZipFile, max_bytes, exts, found, recursion_depth, max_recursion) -> None` and `process_tarfile_obj(tarf: TarFile, ...) -> None`: iterate members (skipping zip directories and non-regular tar members and members larger than max_bytes), read each member fully, and either recurse into archive-named members (when recursion_depth < max_recursion) or scan them for URLs with the member name as name_hint.
- `process_bytes_as_archive(b, name, max_bytes, exts, found, recursion_depth: int = 0, max_recursion: int = 3) -> None`: in-memory dispatch — .zip/.whl via ZipFile (BadZipFile falls back to a plain scan); .tar/.tar.gz/.tgz/.tar.xz/.txz/.tar.bz2/.tbz2 via tarfile mode "r:*" (ReadError falls back to a plain scan); .tar.zst decompressed through zstandard to a temp file then processed as a tar (any failure falls back to a plain scan); anything else is scanned plainly. The whole body is guarded so no exception escapes.
- `process_path(path: str, max_bytes: int, exts, found, recursion_limit=999) -> None`: stat the file (missing or unreadable: return); skip files larger than max_bytes unless their name looks like an archive; dispatch by suffix to the zip, tar or .tar.zst handlers with recursion_limit as the cap; otherwise read at most max_bytes + 1 bytes and scan with the path as name_hint. Zip/tar open failures fall through to the plain-read path. Never raises.
- `is_github_url(url) -> bool`: urlparse netloc contains "github.com" (any exception returns False).
- `extract_git_repos(urls) -> list[str]`: regex https?://github.com/<owner>/<repo> with optional .git suffix, returning deduplicated "owner/repo" strings in first-seen order.
- `extract_and_save_gitlinks(urllist) -> None`: filter GitHub URLs; when any owner/repo pairs result, append the joined pairs to REPO_FILE and the joined raw GitHub URLs to GIT_FILE using dh.append_text; otherwise print "no git link".
- `iter_files(root: Path) -> iterator of Path`: os.walk with followlinks=False from the resolved root, pruning EXCLUDE_DIRS entries from dirnames and skipping directories whose path contains an excluded component.
- `main() -> None`.

Imports: argparse, contextlib, io, os, pathlib, re, sys, tarfile.TarFile, tempfile, urllib.parse.urlparse, zipfile.ZipFile, dh (append_text, is_valid_url). Lazy imports inside functions: tarfile, zipfile, and third-party `zstandard` (ZstdDecompressor with .stream_reader(fileobj) whose .read(n) yields decompressed bytes). dh contracts as used: append_text(path: Path, text: str) appends the text to the file (creating it as needed); is_valid_url(url: str) -> bool validates a URL.

## Behavior and Invariants
- The walk always starts at the current directory and prints "processing <file name>" for every file visited before processing it.
- All discovered URLs accumulate in a set (globally deduplicated); on success they are sorted lexicographically before saving, and only URLs passing dh.is_valid_url are written to the output file.
- Output writing: when the output file already exists, print "urls.txt exists. appending new urls" and append a blank separator line plus the URLs; otherwise create it and write the URLs. Each URL line ends with a newline. Afterwards print "Wrote <N> unique URLs to <output path>". OSError while writing prints "Error writing output file: <error>" to stderr.
- Git side files: gitlinks.txt receives the raw GitHub URLs, repos.txt receives "owner/repo" pairs, each joined with newlines and appended via dh.append_text; both are only touched when at least one owner/repo pair was extracted.
- Recursion safety: nested archives are only descended when the current depth is below the recursion cap; depth increments per nesting level. Oversized files and members are skipped, not errors.
- Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, stdlib + dh + zstandard only, main-guard entry raising SystemExit(main()).

## Known Issues
- The plain-file branch of process_path calls scan_bytes_for_urls with an invalid keyword argument (found=), which always raises TypeError and relies on the except TypeError fallback to retry the scan correctly. The required behavior is a single direct scan_bytes_for_urls call for plain files; keep the guarantee that plain files are scanned exactly once.
- The end of main contains a result-free any(...) expression over the URL list; drop it.
- The append-mode message hardcodes "urls.txt" even when -o selects another path; the message should name the actual output file.
"""

from __future__ import annotations
import argparse
import contextlib
import io
import os
from pathlib import Path
import re
import sys
from tarfile import TarFile
import tempfile
from urllib.parse import urlparse
from zipfile import ZipFile

from dh import append_text, is_valid_url


DEFAULT_MAX_MB = 15
EXCLUDE_DIRS = {".git", "__pycache__"}
URL_RE = re.compile(r"https?://[^\s'\"<>()]+", flags=re.IGNORECASE)
GIT_FILE = Path("gitlinks.txt")
REPO_FILE = Path("repos.txt")
ARCHIVE_SUFFIXES = (
    ".tar.gz",
    ".tgz",
    ".tar.xz",
    ".txz",
    ".tar.bz2",
    ".tbz2",
    ".tar.zst",
    ".tar",
    ".zip",
    ".whl",
    ".zst",
    ".br",
    ".xz",
    ".gz",
    ".7z",
    ".tar.7z",
    ".tar.br",
    ".tar.7z",
    ".t7z",
    ".tbz",
    "tzz",
)


def should_skip_dir(dirname: str) -> bool:
    return any(part in EXCLUDE_DIRS for part in dirname.split(os.sep))


def find_urls_in_text(text):
    found = set()
    for m in URL_RE.findall(text):
        url = m.rstrip(".,;:)]}>\"'")
        if url:
            found.add(url)
    return found


def decode_bytes_to_text(b):
    for enc in ("utf-8", "latin-1", "utf-16"):
        try:
            return b.decode(enc)
        except Exception:
            continue
    return b.decode("utf-8", errors="ignore")


def scan_bytes_for_urls(b: bytes, max_bytes, exts, name_hint=None):
    if exts is not None and name_hint:
        _, ext = os.path.splitext(name_hint)
        if ext and ext.lower() not in exts:
            return set()
    if len(b) > max_bytes:
        return set()
    text = decode_bytes_to_text(b)
    return find_urls_in_text(text)


def is_archive_name(name) -> bool:
    nl = name.lower()
    return any(nl.endswith(suf) for suf in ARCHIVE_SUFFIXES)


def open_tar_from_zst_path(path):
    import tarfile
    import zstandard as zstd

    temp = tempfile.TemporaryFile()
    with Path(path).open("rb") as fh:
        dctx = zstd.ZstdDecompressor()
        reader = dctx.stream_reader(fh)
        try:
            while True:
                chunk = reader.read(16384)
                if not chunk:
                    break
                temp.write(chunk)
        finally:
            with contextlib.suppress(Exception):
                reader.close()
    temp.seek(0)
    try:
        tf = tarfile.open(fileobj=temp, mode="r:*")
        return (tf, temp)
    except Exception:
        with contextlib.suppress(Exception):
            temp.close()
        return (None, None)


def process_zipfile_zipped(zipf: ZipFile, max_bytes, exts, found, recursion_depth, max_recursion) -> None:
    for zi in zipf.infolist():
        if zi.is_dir():
            continue
        name = zi.filename
        if zi.file_size > max_bytes:
            continue
        try:
            with zipf.open(zi) as member_f:
                b = member_f.read()
        except Exception:
            continue
        if recursion_depth < max_recursion and is_archive_name(name):
            process_bytes_as_archive(b, name, max_bytes, exts, found, recursion_depth + 1, max_recursion)
        else:
            found.update(scan_bytes_for_urls(b, max_bytes, exts, name_hint=name))


def process_tarfile_obj(tarf: TarFile, max_bytes, exts, found, recursion_depth, max_recursion) -> None:
    for member in tarf.getmembers():
        if not member.isfile():
            continue
        name = member.name
        if member.size > max_bytes:
            continue
        try:
            f = tarf.extractfile(member)
            if f is None:
                continue
            b = f.read()
        except Exception:
            continue
        if recursion_depth < max_recursion and is_archive_name(name):
            process_bytes_as_archive(b, name, max_bytes, exts, found, recursion_depth + 1, max_recursion)
        else:
            found.update(scan_bytes_for_urls(b, max_bytes, exts, name_hint=name))


def process_bytes_as_archive(b, name, max_bytes, exts, found, recursion_depth: int = 0, max_recursion: int = 3) -> None:
    import tarfile
    import zipfile
    import zstandard as zstd

    lname = name.lower()
    bio = io.BytesIO(b)
    try:
        if lname.endswith((".zip", ".whl")):
            try:
                with zipfile.ZipFile(bio) as zf:
                    process_zipfile_zipped(zf, max_bytes, exts, found, recursion_depth, max_recursion)
            except zipfile.BadZipFile:
                found.update(scan_bytes_for_urls(b, max_bytes, exts, name_hint=name))
            return
        if any(lname.endswith(suf) for suf in (".tar", ".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tbz2")):
            try:
                bio.seek(0)
                with tarfile.open(fileobj=bio, mode="r:*") as tf:
                    process_tarfile_obj(tf, max_bytes, exts, found, recursion_depth, max_recursion)
            except tarfile.ReadError:
                found.update(scan_bytes_for_urls(b, max_bytes, exts, name_hint=name))
            return
        if lname.endswith(".tar.zst"):
            if zstd is None:
                found.update(scan_bytes_for_urls(b, max_bytes, exts, name_hint=name))
                return
            try:
                dctx = zstd.ZstdDecompressor()
                with dctx.stream_reader(io.BytesIO(b)) as reader, tempfile.TemporaryFile() as tmpf:
                    while True:
                        chunk = reader.read(16384)
                        if not chunk:
                            break
                        tmpf.write(chunk)
                    tmpf.seek(0)
                    try:
                        with tarfile.open(fileobj=tmpf, mode="r:*") as tf:
                            process_tarfile_obj(tf, max_bytes, exts, found, recursion_depth, max_recursion)
                    except tarfile.ReadError:
                        found.update(scan_bytes_for_urls(b, max_bytes, exts, name_hint=name))
                return
            except Exception:
                found.update(scan_bytes_for_urls(b, max_bytes, exts, name_hint=name))
                return
        found.update(scan_bytes_for_urls(b, max_bytes, exts, name_hint=name))
    except Exception:
        found.update(scan_bytes_for_urls(b, max_bytes, exts, name_hint=name))


def process_path(path: str, max_bytes: int, exts, found, recursion_limit=999) -> None:
    import tarfile
    import zipfile
    import zstandard as zstd

    p = Path(path)
    try:
        size = p.stat().st_size
    except Exception:
        return
    if size > max_bytes and (not is_archive_name(path)):
        return
    lname = path.lower()
    try:
        if any(lname.endswith(suf) for suf in (".zip", ".whl")):
            try:
                with ZipFile(p) as zf:
                    process_zipfile_zipped(zf, max_bytes, exts, found, 0, recursion_limit)
                return
            except zipfile.BadZipFile:
                pass
        if any(lname.endswith(suf) for suf in (".tar", ".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tbz2")):
            try:
                with tarfile.open(p, mode="r:*") as tf:
                    process_tarfile_obj(tf, max_bytes, exts, found, 0, recursion_limit)
                return
            except (tarfile.ReadError, EOFError):
                pass
        if lname.endswith(".tar.zst"):
            if zstd is None:
                try:
                    b = p.read_bytes()[: max_bytes + 1]
                    found.update(scan_bytes_for_urls(b, max_bytes, exts, name_hint=path))
                except Exception:
                    pass
                return
            tf, tmpf = open_tar_from_zst_path(path)
            if tf is None:
                return
            try:
                process_tarfile_obj(tf, max_bytes, exts, found, 0, recursion_limit)
            finally:
                with contextlib.suppress(Exception):
                    tf.close()
                with contextlib.suppress(Exception):
                    tmpf.close()
            return
        b = p.read_bytes()[: max_bytes + 1]
        found.update(scan_bytes_for_urls(b, max_bytes, exts, found=found, name_hint=path))
    except TypeError:
        try:
            b = p.read_bytes()[: max_bytes + 1]
            found.update(scan_bytes_for_urls(b, max_bytes, exts, name_hint=path))
        except Exception:
            return
    except Exception:
        return


def is_github_url(url):
    try:
        result = urlparse(url)
        return "github.com" in result.netloc
    except:
        return False


def extract_git_repos(urls):
    github_regex = re.compile(r"https?://github\.com/([^/]+)/([^/?#]+?)(?:\.git)?(?:[/?#]|$)")
    return list({f"{m.group(1)}/{m.group(2)}" for url in urls if (m := github_regex.search(url))})


def extract_and_save_gitlinks(urllist) -> None:
    glinks = []
    for url in urllist:
        if is_github_url(url):
            glinks.append(url)
    repoz = extract_git_repos(glinks)
    if repoz:
        repos = "\n".join(repoz)
        append_text(REPO_FILE, repos)
        git_links = "\n".join(glinks)
        append_text(GIT_FILE, git_links)
    else:
        print("no git link")


def iter_files(root: Path):
    root = root.resolve()
    for current_dir, dirnames, filenames in os.walk(str(root), topdown=True, followlinks=False):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
        if should_skip_dir(current_dir):
            continue
        cd = Path(current_dir)
        for fname in filenames:
            yield (cd / fname)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Find URLs in files and supported archives recursively and save them to a file."
    )
    parser.add_argument("-o", "--output", default="urls.txt", help="Output file (one URL per line).")
    parser.add_argument(
        "-m",
        "--max-mb",
        type=float,
        default=DEFAULT_MAX_MB,
        help=f"Max file/member size to scan in MB (default {DEFAULT_MAX_MB}).",
    )
    parser.add_argument(
        "-e",
        "--extensions",
        default="",
        help="Comma-separated list of file extensions to scan (e.g. .py,.md). If empty, all files are scanned. Applies to archive members too.",
    )
    parser.add_argument(
        "--max-recursion", type=int, default=999, help="Max nested-archive recursion depth (default 999)."
    )
    args = parser.parse_args()
    max_bytes = int(args.max_mb * 1024 * 1024)
    exts = {e.strip().lower() for e in args.extensions.split(",") if e.strip()} if args.extensions else None
    found = set()
    for p in iter_files(Path(".")):
        print(f"processing {p.name}")
        process_path(str(p), max_bytes, exts, found, recursion_limit=args.max_recursion)
    if not found:
        print("no url found")
        sys.exit(0)
    sorted_urls = sorted(found)
    extract_and_save_gitlinks(sorted_urls)
    out_path = Path(args.output)
    try:
        if out_path.exists():
            print("urls.txt exists. appending new urls")
            with out_path.open("a", encoding="utf-8") as out:
                out.write("\n\n")
                for u in sorted_urls:
                    if is_valid_url(u):
                        out.write(u + "\n")
        else:
            with out_path.open("w", encoding="utf-8") as out:
                for u in sorted_urls:
                    if is_valid_url(u):
                        out.write(u + "\n")
        print(f"Wrote {len(sorted_urls)} unique URLs to {args.output}")
        any(p.endswith(".tar.zst") for p in sorted_urls)
    except OSError as e:
        print(f"Error writing output file: {e}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
