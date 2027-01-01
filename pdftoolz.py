#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux PDF toolkit CLI (pymupdf backend) that builds outlines from an mdBook SUMMARY.md, merges PDFs, rasterizes to JPGs, renames by page count, shrinks via Ghostscript or qpdf, and splits by size or page.

## Goal
prog pdfkit.py; seven required subcommands (dest command): outline, merge, to-img, rename-pages, shrink, split-size, split-page. Inputs are PDF paths and/or directories; outputs are annotated PDFs, merged PDFs, per-PDF folders of numbered JPGs, renamed files, shrunk-in-place files, or split parts in an output directory. main returns the handler result; missing subcommand exits 2 via argparse.

## Interface
Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir walk, skips symlinks and heavy dirs (VCS, caches, venvs, node_modules, build/dist/target, IDE dirs); slashed patterns delegate to Path.rglob; unreadable dirs yield nothing.
- run_cmd(cmd: list[str], show_output: bool = True) -> subprocess.CompletedProcess: prints the space-joined command when show_output else captures output; text mode.
- collect_pdfs(inputs: Iterable[str]) -> list[Path]: files with lowercase .pdf suffix plus rglob *.pdf of directories, input order preserved.
- find_ghostscript() -> Optional[str]: first of gs, gswin64c on PATH.
- TreeNode(title: str, source_file: str, depth: int, index: int) with parent, children, page; is_root() -> bool; path_to_root() -> list[str] (1-based sibling indices up to but excluding the root, outermost first); __str__ gives "1.2.3. Title".
- cmd_outline, cmd_merge, cmd_to_img, cmd_rename_pages, cmd_shrink, cmd_split_size, cmd_split_page(args: argparse.Namespace) -> int
- build_parser() -> argparse.ArgumentParser; main(argv: Optional[list[str]] = None) -> int

Constants: _SUMMARY_RE matches lines of leading spaces then "- [title](src)"; _NUM_SUFFIX_RE matches trailing _digits.pdf case-insensitively; _SHRINK_ENGINES maps gs-basic, gs-screen, gs-mobile, qpdf to handlers. Ghostscript presets: basic = pdfwrite, compatibility 1.4, downsample color/gray/mono images at 65 DPI, Bicubic for color and gray, Subsample for mono, NOPAUSE, BATCH; screen = /screen profile, 85 DPI downsampling, Bicubic, sRGB conversion, font subsetting on, embed-fonts off, optimize on, no transparency, NOPAUSE, BATCH, pdfwrite, 1.4; mobile = pdfwrite, 1.4, /screen, FastWebView, NOPAUSE, QUIET, BATCH.

CLI: outline takes -h/--html_path (print.html; this rebinds -h away from help, --help still works), -p/--pdf_path (output.pdf), -s/--summary_path (src/SUMMARY.md), -O/--output_path (output_with_outline.pdf), -c/--check-titles (None), -S/--sync-titles (store_true). merge: -o/--output (merged.pdf), inputs *. to-img: -d/--directory ("."), -u/--output-subdir (output_jpgs), -D/--dpi (int, 300), -t/--threads (int, 4), -P/--poppler-path (ignored, warns), -k/--keep (store_true, default deletes originals). rename-pages: no args. shrink: -e/--engine required, choices gs-basic, gs-mobile, gs-screen, qpdf; inputs *. split-size: -m/--max-mb (int, 5), -U/--output ("output"), inputs *. split-page: -T/--output ("output"), inputs *.

## Behavior & Invariants
Outline: SUMMARY.md parses into a tree; entry depth = indent divided by the running minimum indent (starts at 4, shrinks when a smaller nonzero indent appears); each entry attaches to the most recent node one level up with a sibling index. A node's outline id = source_file minus a leading ./, cut at the first dot, lowercased, slash and space become hyphens. Collect all id attributes from the HTML (start and self-closing tags). Named destinations: prefer pymupdf resolve_names (list/tuple dests use their first element as 0-based page, dict dests their page key), falling back to scanning page links for nameddest; errors swallowed. Lookup tries the id, a slash-prefixed id, the URL-quoted id, and both slash-prefixed. The TOC is built preorder: missing id prints [ERROR] Element not found: [id]; unknown dest prints [ERROR] Named destination not found: [id]; otherwise entry [depth, "indices. Title", page + 1] (set_toc is 1-based). Missing html/pdf/summary raise FileNotFoundError (traceback, nonzero exit). With --check-titles, verify each source file exists and its first "# " line starts with the SUMMARY title, printing [ERROR] Title not matched with file, line, both titles; with --sync-titles prepend the title line and rewrite via dh.atomic_write (best-effort pre-check; the return value does not gate outline generation). Set the TOC when non-empty, save to output_path, print [INFO] Write to path; return 0.

merge: inputs expand to .pdf files plus non-recursive glob("*.pdf") of directories, else all *.pdf of the cwd; sorted by trailing _N.pdf number, unnumbered last (sys.maxsize). Empty prints No PDF files found., returns 1. insert_pdf each into a fresh document, save to cwd/output, print Merged N files into path; return 0.

to-img: resolve root, create root/output_subdir, collect rglob *.pdf excluding files under the output dir (skipped with a notice). Workers = max(1, threads); multiple tasks with workers > 1 run through ProcessPoolExecutor over (pdf, out_root, dpi, keep) tuples, else serial. Each PDF renders into out_root/stem at dpi/72 zoom as stem_page_N.jpg (N 1-based); any failure prints an error, deletes the partial target directory, and counts as failed; success without --keep unlinks the original (unlink failure counts as failed). No tasks prints No PDF files found., returns 0; otherwise print converted (and removed) and failed counts; return 0 only when nothing failed.

rename-pages: cwd files with exact .pdf suffix in a ProcessPoolExecutor of dh.MAX_WORKERS; skip missing files and symlinks; new name stem + page count + .pdf; skip silently when the count digits already appear in the stem; an existing target prints that it exists; otherwise rename and print old arrow new. No PDFs prints No PDF files found. and returns 0.

shrink: collect inputs (or cwd); empty prints No PDF files found., returns 1. Each engine writes a sibling temp file (temp_gs_NAME, .tmp suffix for gs-mobile, temp_qpdf_NAME) then applies the result: missing or empty output prints [WARN] No output produced; otherwise print the after size and, only when strictly smaller, atomically replace the original via dh.atomic_write (bytes, verified) and print the saving, else print that the original is smaller; the temp file is always unlinked. gs engines need find_ghostscript else [ERROR] print; gs-mobile runs subprocess directly, printing stderr and aborting on nonzero exit, otherwise printing the new size and saved percentage (one decimal); qpdf needs qpdf on PATH else [ERROR], reports a missing input to stderr, and runs qpdf --linearize --object-streams=generate. Serial for one file or MAX_WORKERS <= 1, else ProcessPoolExecutor(MAX_WORKERS) over (path, engine) pairs; report freed space (dh.gsz of cwd before minus after) when positive. Return 0.

split-size: create the resolved output dir; accumulate pages one at a time into a writer; when the serialized size exceeds max_mb MB and more than one page is held, drop the last page, write stem_N.pdf (N from 1) via dh.atomic_write, restart the writer and re-append that page; a single oversized page stays in the current part; the final non-empty writer is the last part. split-page: one PDF per page named stem_P.pdf with P zero-padded to the width of the total page count. Both collect via collect_pdfs (or rglob *.pdf of cwd), print No PDF files found. and return 1 when empty, run a default ProcessPoolExecutor with one future per file, wait on all, print Processing complete with the output dir; return 0.

## Constraints

- Stdlib: argparse, fnmatch, html.parser, os, pathlib, re, shutil, subprocess, sys, typing, urllib.parse, concurrent.futures (imported in handlers).
- dh as used: MAX_WORKERS (int), atomic_write(path, data) atomic replace (text form takes encoding; binary form format="bytes", mode_from=original, verify=True), fsz(n) human-readable size, gsz(path) recursive tree size in bytes.
- pymupdf as used: open, len(doc), Matrix(zoom, zoom) with page.get_pixmap and pix.save, insert_pdf(src, from_page, to_page), tobytes, delete_page, set_toc, save, resolve_names, page.get_links.
- Keep: pymupdf-only rendering/splitting, subprocess gs/qpdf, ProcessPoolExecutor pools, temp-then-atomic-replace shrink with unconditional temp cleanup.

## Spec Gaps
- None.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
from html.parser import HTMLParser
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import TYPE_CHECKING, Any, Iterable, Optional
import urllib.parse

from dh import MAX_WORKERS, atomic_write, fsz, gsz
import pymupdf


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


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def run_cmd(cmd: list[str], show_output: bool = True) -> subprocess.CompletedProcess:
    if show_output:
        print(" ".join(str(c) for c in cmd))
    return subprocess.run(cmd, capture_output=not show_output, text=True)


def collect_pdfs(inputs: Iterable[str]) -> list[Path]:
    out: list[Path] = []
    for x in inputs:
        p = Path(x)
        if p.is_file() and p.suffix.lower() == ".pdf":
            out.append(p)
        elif p.is_dir():
            out.extend(rglob(p, "*.pdf"))
    return out


def find_ghostscript() -> Optional[str]:

    for name in ("gs", "gswin64c"):
        if shutil.which(name):
            return name
    return None


# ---------------------------------------------------------------------------
# mdBook SUMMARY.md parsing / outline
# ---------------------------------------------------------------------------


class TreeNode:
    def __init__(self, title: str, source_file: str, depth: int, index: int) -> None:
        self.title = title
        self.source_file = source_file
        self.depth = depth
        self.index = index
        self.parent: Optional["TreeNode"] = None
        self.children: list["TreeNode"] = []
        self.page: int = 0

    def is_root(self) -> bool:
        return self.parent is None

    def path_to_root(self) -> list[str]:
        parts: list[str] = []
        node: TreeNode = self
        while not node.is_root():
            parts.append(str(node.index + 1))
            assert node.parent is not None
            node = node.parent
        return parts[::-1]

    def __str__(self) -> str:
        return "{}. {}".format(".".join(self.path_to_root()), self.title)


_SUMMARY_RE = re.compile(r"^(?P<indent> *)- \[(?P<title>[^\]]+)\]\((?P<src>[^)]+)\)", re.MULTILINE)


def _parse_summary(text: str) -> TreeNode:
    root = TreeNode("root", "", 0, 0)
    levels: dict[int, list[TreeNode]] = {0: [root]}
    min_indent = 4
    for m in _SUMMARY_RE.finditer(text):
        indent = len(m.group("indent"))
        if 0 < indent < min_indent:
            min_indent = indent
        depth = indent // min_indent
        node = TreeNode(m.group("title"), m.group("src"), depth + 1, 0)
        levels.setdefault(depth + 1, []).append(node)
        parent = levels[depth][-1]
        node.parent = parent
        node.index = len(parent.children)
        parent.children.append(node)
    return root


def _outline_id(node: TreeNode) -> str:
    n = node.source_file.removeprefix("./").split(".")[0].lower()
    return n.replace("/", "-").replace(" ", "-")


class _IdCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()

    def handle_starttag(self, tag: str, attrs: Iterable[Any]) -> None:
        for k, v in attrs:
            if k == "id" and v:
                self.ids.add(v)

    def handle_startendtag(self, tag: str, attrs: Any) -> None:
        self.handle_starttag(tag, attrs)


def _collect_html_ids(html: str) -> set[str]:
    collector = _IdCollector()
    collector.feed(html)
    return collector.ids


def _check_titles(base_dir: Path, node: TreeNode, sync: bool) -> bool:
    """Recursively verify (and optionally rewrite) H1 titles in source files.

    Note: the return value is not currently used as a gate by ``cmd_outline``;
    the original scripts behaved the same way (it is an optional pre-check /
    sync step, not a hard precondition).
    """

    for child in node.children:
        if not _check_titles(base_dir, child, sync):
            return False
    if node.is_root():
        return True

    file_path = base_dir / node.source_file
    if not file_path.exists():
        print(f"File {file_path} does not exist")
        return False

    lines = file_path.read_text(encoding="utf-8").splitlines(keepends=True)
    matched = False
    for lineno, line in enumerate(lines):
        if line.startswith("# "):
            title = line[2:]
            if not title.startswith(node.title):
                print(
                    f"[ERROR] Title not matched: source_file:{file_path}, "
                    f"line num:{lineno}, title:{title!r}, "
                    f"title in `SUMMARY.md`:{node.title!r}"
                )
                break
            matched = True
            break

    if not matched and sync:
        lines.insert(0, f"# {node.title}\n")
        print(f"[Info] Overwrite title as {node.title} in {node.source_file}")
        atomic_write(file_path, "".join(lines), encoding="utf-8")
        matched = True
    return matched


def _resolve_named_dests(doc: pymupdf.Document) -> dict[str, int]:
    """Return ``{name: 0-based-page-number}`` for every named destination."""
    result: dict[str, int] = {}

    # Primary: pymupdf's resolved names table.
    try:
        names = doc.resolve_names()
        if isinstance(names, dict):
            for name, dest in names.items():
                pno: Optional[int] = None
                if isinstance(dest, (list, tuple)) and dest:
                    first = dest[0]
                    if isinstance(first, int):
                        pno = first
                elif isinstance(dest, dict) and "page" in dest:
                    try:
                        pno = int(dest["page"])
                    except (TypeError, ValueError):
                        pno = None
                if pno is not None:
                    result[str(name)] = pno
    except Exception:
        pass

    # Fallback: scan link annotations for named destinations.
    for pno in range(len(doc)):
        try:
            page = doc[pno]
            links = page.get_links()
        except Exception:
            continue
        for link in links:
            nd = link.get("nameddest")
            if nd and nd not in result:
                result[nd] = pno

    return result


def _lookup_dest(dest_map: dict[str, int], oid: str) -> Optional[int]:

    quoted = urllib.parse.quote(oid)
    for candidate in (oid, "/" + oid, quoted, "/" + quoted):
        if candidate in dest_map:
            return int(dest_map[candidate])
    return None


def _build_toc(html_ids: set[str], dest_map: dict[str, int], root: TreeNode) -> list[list]:
    toc: list[list] = []

    def walk(n: TreeNode) -> None:
        if not n.is_root():
            oid = _outline_id(n)
            if oid not in html_ids:
                print(f"[ERROR] Element not found: [{oid}]")
            else:
                pno = _lookup_dest(dest_map, oid)
                if pno is None:
                    print(f"[ERROR] Named destination not found: [{oid}]")
                else:
                    n.page = pno + 1  # pymupdf set_toc is 1-based
                    toc.append([n.depth, str(n), n.page])
        for c in n.children:
            walk(c)

    walk(root)
    return toc


def cmd_outline(args: argparse.Namespace) -> int:

    html_path = Path(args.html_path)
    pdf_path = Path(args.pdf_path)
    summary_path = Path(args.summary_path)
    output_path = Path(args.output_path)
    for p in (html_path, pdf_path, summary_path):
        if not p.exists():
            raise FileNotFoundError(str(p))

    tree = _parse_summary(summary_path.read_text(encoding="utf-8"))
    if args.check_titles:
        _check_titles(Path(args.check_titles), tree, args.sync_titles)

    html_ids = _collect_html_ids(html_path.read_text(encoding="utf-8"))
    doc = pymupdf.open(str(pdf_path))
    try:
        dest_map = _resolve_named_dests(doc)
        toc = _build_toc(html_ids, dest_map, tree)
        if toc:
            doc.set_toc(toc)
        doc.save(str(output_path))
    finally:
        doc.close()

    print(f"[INFO] Write to {output_path}")
    return 0


# ---------------------------------------------------------------------------
# merge
# ---------------------------------------------------------------------------

_NUM_SUFFIX_RE = re.compile(r"_(\d+)\.pdf$", re.IGNORECASE)


def _merge_sort_key(name: str) -> tuple[int]:

    m = _NUM_SUFFIX_RE.search(name)
    if m:
        return (int(m.group(1)),)
    return (sys.maxsize,)


def cmd_merge(args: argparse.Namespace) -> int:

    cwd = Path.cwd()
    if args.inputs:
        files: list[Path] = []
        for raw in args.inputs:
            p = Path(raw)
            if p.is_file() and p.suffix.lower() == ".pdf":
                files.append(p)
            elif p.is_dir():
                files.extend(p.glob("*.pdf"))
        files = sorted(files, key=lambda p: _merge_sort_key(p.name))
    else:
        files = sorted(cwd.glob("*.pdf"), key=lambda p: _merge_sort_key(p.name))

    if not files:
        print("No PDF files found.")
        return 1

    out_doc = pymupdf.open()
    try:
        for f in files:
            with pymupdf.open(str(f)) as src:
                out_doc.insert_pdf(src)
        out_path = cwd / args.output
        out_doc.save(str(out_path))
    finally:
        out_doc.close()

    print(f"Merged {len(files)} files into: {out_path}")
    return 0


# ---------------------------------------------------------------------------
# to-img
# ---------------------------------------------------------------------------


def _convert_one_pdf(pdf_path: Path, out_root: Path, dpi: int) -> bool:

    target = out_root / pdf_path.stem
    try:
        print(f"Converting '{pdf_path.name}'...")
        target.mkdir(parents=True, exist_ok=True)
        doc = pymupdf.open(str(pdf_path))
        try:
            zoom = dpi / 72.0
            mat = pymupdf.Matrix(zoom, zoom)
            count = 0
            for i in range(len(doc)):
                page = doc[i]
                pix = page.get_pixmap(matrix=mat)
                out = target / f"{pdf_path.stem}_page_{i + 1}.jpg"
                pix.save(str(out))
                count += 1
        finally:
            doc.close()
        print(f"Successfully converted '{pdf_path.name}' to {count} JPG files in '{target}'.")
        return True
    except Exception as e:
        print(f"Error converting '{pdf_path.name}': {e}")
        if target.exists():
            try:
                shutil.rmtree(target)
            except Exception as cleanup_e:
                print(f"Error during cleanup of '{target}': {cleanup_e}")
        return False


def _convert_one_file(args_tuple: tuple[Path, Path, int, bool]) -> bool:
    """Worker entry point for the parallel ``to-img`` path."""
    pdf_path, out_root, dpi, keep = args_tuple
    if not _convert_one_pdf(pdf_path, out_root, dpi):
        return False
    if keep:
        return True
    try:
        pdf_path.unlink()
        print(f"Removed original PDF: '{pdf_path.name}'")
        return True
    except OSError as e:
        print(f"Error removing original PDF '{pdf_path.name}': {e}")
        return False


def cmd_to_img(args: argparse.Namespace) -> int:

    from concurrent.futures import ProcessPoolExecutor

    if args.poppler_path:
        print("[WARN] --poppler-path is ignored (the pymupdf backend does not use poppler).")

    root = Path(args.directory).resolve()
    out_root = root / args.output_subdir
    out_root.mkdir(parents=True, exist_ok=True)
    print(f"Starting PDF to JPG conversion in directory: {root}")
    print(f"Output will be saved in: {out_root}")

    tasks: list[Path] = []
    for pdf in rglob(root, "*"):
        if not (pdf.is_file() and pdf.suffix.lower() == ".pdf"):
            continue
        if out_root in pdf.parents:
            print(f"Skipping PDF '{pdf.name}' as it's within the output directory.")
            continue
        tasks.append(pdf)

    if not tasks:
        print("No PDF files found.")
        return 0

    max_workers = max(1, args.threads)
    if max_workers > 1 and len(tasks) > 1:
        with ProcessPoolExecutor(max_workers=max_workers) as ex:
            results = list(ex.map(_convert_one_file, [(t, out_root, args.dpi, args.keep) for t in tasks]))
    else:
        results = [_convert_one_file((t, out_root, args.dpi, args.keep)) for t in tasks]

    succeeded = sum(1 for ok in results if ok)
    failed = len(results) - succeeded
    action = "converted" if args.keep else "converted and removed"
    print("\n---Conversion Summary---")
    print(f"Successfully {action}: {succeeded} PDF files.")
    print(f"Failed to convert: {failed} PDF files.")
    print("------------------------")
    return 0 if failed == 0 else 1


# ---------------------------------------------------------------------------
# rename-pages
# ---------------------------------------------------------------------------


def _rename_one(path_str: str) -> None:

    path = Path(path_str)
    if not path.exists() or path.is_symlink():
        return
    with pymupdf.open(str(path)) as doc:
        count = len(doc)
    new_name = f"{path.stem}{count}.pdf"
    print(new_name)
    new_path = path.parent / new_name
    if str(count) in path.stem:
        return
    if not new_path.exists():
        path.rename(new_path)
        print(f"{path.name} --> {new_path.name}")
    else:
        print(f"{new_path.name} exists.")


def cmd_rename_pages(args: argparse.Namespace) -> int:

    from concurrent.futures import ProcessPoolExecutor

    root = Path.cwd()
    files = [str(p) for p in rglob(root, "*") if p.is_file() and p.suffix == ".pdf"]
    if not files:
        print("No PDF files found.")
        return 0
    with ProcessPoolExecutor(max_workers=MAX_WORKERS) as ex:
        for _ in ex.map(_rename_one, files):
            pass
    return 0


# ---------------------------------------------------------------------------
# shrink
# ---------------------------------------------------------------------------

_GS_BASIC: list[str] = [
    "-sDEVICE=pdfwrite",
    "-dCompatibilityLevel=1.4",
    "-dDownsampleColorImages=true",
    "-dDownsampleGrayImages=true",
    "-dDownsampleMonoImages=true",
    "-dColorImageResolution=65",
    "-dGrayImageResolution=65",
    "-dMonoImageResolution=65",
    "-dColorImageDownsampleType=/Bicubic",
    "-dGrayImageDownsampleType=/Bicubic",
    "-dMonoImageDownsampleType=/Subsample",
    "-dNOPAUSE",
    "-dBATCH",
]

_GS_SCREEN: list[str] = [
    "-dBATCH",
    "-dColorConversionStrategy=/sRGB",
    "-dColorImageDownsampleType=/Bicubic",
    "-dColorImageResolution=85",
    "-dCompatibilityLevel=1.4",
    "-dDownsampleColorImages=true",
    "-dDownsampleGrayImages=true",
    "-dDownsampleMonoImages=true",
    "-dEmbedAllFonts=false",
    "-dGrayImageDownsampleType=/Bicubic",
    "-dGrayImageResolution=85",
    "-dHaveTransparency=false",
    "-dMonoImageDownsampleType=/Bicubic",
    "-dMonoImageResolution=85",
    "-dNOPAUSE",
    "-dOptimize=true",
    "-dPDFSETTINGS=/screen",
    "-dSubsetFonts=true",
    "-sDEVICE=pdfwrite",
]

_GS_MOBILE: list[str] = [
    "-sDEVICE=pdfwrite",
    "-dCompatibilityLevel=1.4",
    "-dPDFSETTINGS=/screen",
    "-dFastWebView=true",
    "-dNOPAUSE",
    "-dQUIET",
    "-dBATCH",
]


def _apply_shrink_result(pdf: Path, tmp: Path, before: int) -> None:
    """If ``tmp`` is smaller than ``before``, atomically replace ``pdf``.

    Always cleans up ``tmp`` afterwards (fixes the original scripts which
    leaked ``temp_gs_*`` / ``*.tmp`` files on success).
    """

    if not tmp.exists() or not tmp.stat().st_size:
        print(f"[WARN] No output produced for {pdf.name}")
        tmp.unlink(missing_ok=True)
        return

    after = tmp.stat().st_size
    print(f"{pdf.name} After  : {fsz(after)}")
    if after < before:
        atomic_write(pdf, tmp.read_bytes(), format="bytes", mode_from=pdf, verify=True)
        print(f"Saved  : {fsz(before - after)}")
    else:
        print("original file is smaller")
    tmp.unlink(missing_ok=True)


def _shrink_gs_basic(pdf: Path) -> None:

    gs = find_ghostscript()
    if not gs:
        print("[ERROR] Ghostscript not found in PATH.")
        return
    tmp = pdf.with_name(f"temp_gs_{pdf.name}")
    before = pdf.stat().st_size
    print(f"{pdf.name} Before : {fsz(before)}")
    run_cmd([gs, *_GS_BASIC, f"-sOutputFile={tmp}", str(pdf)], show_output=False)
    _apply_shrink_result(pdf, tmp, before)


def _shrink_gs_screen(pdf: Path) -> None:

    gs = find_ghostscript()
    if not gs:
        print("[ERROR] Ghostscript not found in PATH.")
        return
    tmp = pdf.with_name(f"temp_gs_{pdf.name}")
    before = pdf.stat().st_size
    print(f"{pdf.name} Before : {fsz(before)}")
    run_cmd([gs, *_GS_SCREEN, f"-sOutputFile={tmp}", str(pdf)], show_output=True)
    _apply_shrink_result(pdf, tmp, before)


def _shrink_gs_mobile(pdf: Path) -> None:

    gs = find_ghostscript()
    if not gs:
        print("[ERROR] Ghostscript ('gs' or 'gswin64c') is not installed or not in your PATH.")
        return

    before = pdf.stat().st_size
    print(f"Original size: {fsz(before)}")
    print("Compressing for mobile viewing... (72 DPI + Linearization)")
    tmp = pdf.with_suffix(pdf.suffix + ".tmp")
    cmd = [gs, *_GS_MOBILE, f"-sOutputFile={tmp}", str(pdf)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            print(f"Ghostscript Error:\n{r.stderr}")
            tmp.unlink(missing_ok=True)
            return

        after = tmp.stat().st_size
        if after < before:
            atomic_write(pdf, tmp.read_bytes(), format="bytes", mode_from=pdf, verify=True)
            print("Success! Inplace update complete.")
            print(f"New mobile-optimized size: {fsz(after)}")
            if before > 0:
                print(f"Saved: {(before - after) / before * 100:.1f}% space")
        else:
            print("Compression did not reduce file size. Original file kept intact.")
    except Exception as e:
        print(f"An unexpected error occurred: {e}")
    finally:
        tmp.unlink(missing_ok=True)


def _shrink_qpdf(pdf: Path) -> None:

    if not shutil.which("qpdf"):
        print("[ERROR] qpdf not found in PATH.")
        return
    if not pdf.exists():
        print("Input file not found.", file=sys.stderr)
        return
    tmp = pdf.with_name(f"temp_qpdf_{pdf.name}")
    before = pdf.stat().st_size
    print(f"{pdf.name} Before : {fsz(before)}")
    run_cmd(["qpdf", "--linearize", "--object-streams=generate", str(pdf), str(tmp)], show_output=True)
    _apply_shrink_result(pdf, tmp, before)


_SHRINK_ENGINES: dict[str, Any] = {
    "gs-basic": _shrink_gs_basic,
    "gs-screen": _shrink_gs_screen,
    "gs-mobile": _shrink_gs_mobile,
    "qpdf": _shrink_qpdf,
}


def _shrink_dispatch(path_str: str, engine: str) -> None:
    _SHRINK_ENGINES[engine](Path(path_str))


def cmd_shrink(args: argparse.Namespace) -> int:

    from concurrent.futures import ProcessPoolExecutor

    files = collect_pdfs(args.inputs) if args.inputs else collect_pdfs([str(Path.cwd())])
    if not files:
        print("No PDF files found.")
        return 1

    fn = _SHRINK_ENGINES[args.engine]
    if len(files) == 1 or MAX_WORKERS <= 1:
        before = gsz(Path.cwd())
        for f in files:
            fn(f)
        if len(files) > 1:
            freed = before - gsz(Path.cwd())
            if freed > 0:
                print(f"space freed: {fsz(freed)}")
        return 0

    before = gsz(Path.cwd())
    with ProcessPoolExecutor(max_workers=MAX_WORKERS) as ex:
        list(ex.map(_shrink_dispatch, [str(f) for f in files], [args.engine] * len(files)))
    freed = before - gsz(Path.cwd())
    if freed > 0:
        print(f"space freed: {fsz(freed)}")
    return 0


# ---------------------------------------------------------------------------
# split-size
# ---------------------------------------------------------------------------


def _split_by_size(input_path: Path, output_dir: Path, max_mb: int) -> None:

    max_bytes = max_mb * 1024 * 1024
    src = pymupdf.open(str(input_path))
    stem = input_path.stem
    writer = pymupdf.open()
    part = 1
    try:
        for pno in range(len(src)):
            writer.insert_pdf(src, from_page=pno, to_page=pno)
            data = writer.tobytes()
            if len(data) > max_bytes and len(writer) > 1:
                writer.delete_page(len(writer) - 1)
                data = writer.tobytes()
                atomic_write(output_dir / f"{stem}_{part}.pdf", data)
                writer.close()
                writer = pymupdf.open()
                writer.insert_pdf(src, from_page=pno, to_page=pno)
                part += 1
        if len(writer) > 0:
            atomic_write(output_dir / f"{stem}_{part}.pdf", writer.tobytes())
    finally:
        writer.close()
        src.close()


def cmd_split_size(args: argparse.Namespace) -> int:

    from concurrent.futures import ProcessPoolExecutor

    out_dir = Path(args.output).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    files = collect_pdfs(args.inputs) if args.inputs else list(rglob(Path.cwd(), "*.pdf"))
    if not files:
        print("No PDF files found.")
        return 1
    with ProcessPoolExecutor() as ex:
        futures = [ex.submit(_split_by_size, f, out_dir, args.max_mb) for f in files]
        for fut in futures:
            fut.result()
    print(f"Processing complete. Output files in: {out_dir}")
    return 0


# ---------------------------------------------------------------------------
# split-page
# ---------------------------------------------------------------------------


def _split_by_page(input_path: Path, output_dir: Path) -> None:

    src = pymupdf.open(str(input_path))
    stem = input_path.stem
    try:
        total = len(src)
        pad = len(str(total))
        for idx in range(total):
            w = pymupdf.open()
            try:
                w.insert_pdf(src, from_page=idx, to_page=idx)
                name = f"{stem}_{str(idx + 1).zfill(pad)}.pdf"
                w.save(str(output_dir / name))
            finally:
                w.close()
    finally:
        src.close()


def cmd_split_page(args: argparse.Namespace) -> int:

    from concurrent.futures import ProcessPoolExecutor

    out_dir = Path(args.output).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    files = collect_pdfs(args.inputs) if args.inputs else list(rglob(Path.cwd(), "*.pdf"))
    if not files:
        print("No PDF files found.")
        return 1
    with ProcessPoolExecutor() as ex:
        futures = [ex.submit(_split_by_page, f, out_dir) for f in files]
        for fut in futures:
            fut.result()
    print(f"Processing complete. Output files in: {out_dir}")
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pdfkit.py", description="Unified PDF toolkit (pymupdf backend).")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("outline", help="Add outline to a PDF using a mdBook SUMMARY.md.")
    p.add_argument("-h", "--html_path", default="print.html")
    p.add_argument("-p", "--pdf_path", default="output.pdf")
    p.add_argument("-s", "--summary_path", default="src/SUMMARY.md")
    p.add_argument("-O", "--output_path", default="output_with_outline.pdf")
    p.add_argument(
        "-c", "--check-titles", default=None, help="Base directory to check source titles against SUMMARY.md."
    )
    p.add_argument(
        "-S", "--sync-titles", action="store_true", help="Overwrite mismatched titles when --check-titles is used."
    )
    p.set_defaults(func=cmd_outline)

    p = sub.add_parser("merge", help="Merge PDF files.")
    p.add_argument("-o", "--output", default="merged.pdf")
    p.add_argument("inputs", nargs="*")
    p.set_defaults(func=cmd_merge)

    p = sub.add_parser("to-img", help="Convert PDFs to JPG images.")
    p.add_argument("-d", "--directory", default=".")
    p.add_argument("-u", "--output-subdir", default="output_jpgs")
    p.add_argument("-D", "--dpi", type=int, default=300)
    p.add_argument(
        "-t", "--threads", type=int, default=4, help="Worker processes for multi-file conversion (1 = serial)."
    )
    p.add_argument("-P", "--poppler-path", default=None, help="(Ignored; only used by the legacy pdf2image backend.)")
    p.add_argument(
        "-k", "--keep", action="store_true", help="Keep original PDFs after conversion (default: delete them)."
    )
    p.set_defaults(func=cmd_to_img)

    p = sub.add_parser("rename-pages", help="Rename PDFs appending their page count.")
    p.set_defaults(func=cmd_rename_pages)

    p = sub.add_parser("shrink", help="Shrink PDF files with Ghostscript or qpdf.")
    p.add_argument("-e", "--engine", choices=sorted(_SHRINK_ENGINES.keys()), required=True)
    p.add_argument("inputs", nargs="*")
    p.set_defaults(func=cmd_shrink)

    p = sub.add_parser("split-size", help="Split PDFs into chunks no larger than --max-mb.")
    p.add_argument("-m", "--max-mb", type=int, default=5)
    p.add_argument("-U", "--output", default="output")
    p.add_argument("inputs", nargs="*")
    p.set_defaults(func=cmd_split_size)

    p = sub.add_parser("split-page", help="Split PDFs into one file per page.")
    p.add_argument("-T", "--output", default="output")
    p.add_argument("inputs", nargs="*")
    p.set_defaults(func=cmd_split_page)

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
