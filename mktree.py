#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI named tree2fs that recreates a directory tree on disk from a plain-text tree listing or from a screenshot of one, using OCR with depth inferred from column positions.

## Goal

The input is either a text file (output of a tree-like command or a hand-written indented list) or an image (screenshot or photo of such a listing). The tool parses entries with depths, decides file versus directory, and creates the tree under --base (default: current directory). A dry-run prints the plan without touching disk.

## Interface

Constants: NODE_MARKERS is the tuple of tree-prefix markers ├──, └──, and the ASCII forms pipe-dash-dash and backtick-dash-dash; FOOTER_RE matches trailing summary lines such as "12 directories, 34 files" (also dirs and items variants); JUNK_LINE_CHARS is the set of characters that make a whole line pure decoration (spaces plus box-drawing verticals, corners, bars, plus, hyphen, backtick); JUNK_TOKEN_RE matches OCR tokens made only of box-drawing, bar, plus and hyphen characters; LEAD_JUNK_RE matches leading box-drawing decoration to strip; IMG_EXTS = {.png, .jpg, .jpeg, .webp, .bmp, .gif, .tif, .tiff}.

Functions (all module-level):
- strip_leading_junk(left, text) -> (adjusted left offset, remaining text).
- find_node_marker(line) -> (index of the earliest marker occurrence or None, marker length).
- clean_name(raw, keep_suffix=False) -> (name or None, explicit_dir flag): strips whitespace, drops a trailing space-hash comment, rejects empty or comment-only names, treats a trailing slash as an explicit directory marker, strips tree -F suffixes (star, at, equals, pipe) unless keep_suffix, and normalizes the literal name consisting of a single dot followed by a backslash character to a plain dot.
- median(values) -> float (0.0 for an empty list).
- cluster_means(values, min_gap=None) -> list[float]: sorts and splits into clusters wherever the gap to the previous value exceeds min_gap (default max(4.0, 0.3 times the largest consecutive difference)); returns per-cluster means.
- parse_tree_text(text, keep_suffix=False, warn=print) -> list of entry dicts {depth, name, is_dir, explicit_dir, line_no}: lines containing a marker yield entries from the text after the marker with leading dashes and spaces stripped, at the marker column; when no line anywhere contains a marker the input is a flat list and every non-empty, non-comment line becomes a depth-1 entry; footer and pure-decoration lines are ignored; comment lines (starting with #) are ignored; before the first recognized entry, unrecognized lines are accepted as depth-0 entries, after which unrecognized lines produce "warning: ..." messages via warn; marker columns are ranked in sorted order and mapped to depths 1 upward.
- load_ocr(choice) -> (engine_name, run) where run(img) returns a list of (left, top, width, text, confidence) tuples; rapidocr is preferred for auto with pytesseract as fallback; an explicitly requested missing engine exits with a pip install hint; no engine at all exits with an install hint naming both options.
- detect_marker_xs(img, rows, pitch, char_width) -> list: per row, scan the vertical band from top minus 0.35 pitch to top plus 0.55 pitch for dark pixels (intensity below 180), find horizontal dark runs of 1.2 to 6 character widths that start left of the row text, and take the smallest such x, else None.
- image_to_entries(path, keep_suffix=False, engine="auto") -> (engine_name, entries, stats dict with tokens and rows).
- finalize(entries, assume_dir=False): entries named dot and explicit directories are directories; every other entry is a directory when the next entry is deeper or assume_dir is set, else a file.
- ambiguous_notes(entries, assume_dir=False) -> list[str]: one note about childless non-explicit entries, worded differently for assume-dir on and off, with singular and plural forms.
- _unsafe_name(name) -> bool: true for empty names, names containing a backslash character, absolute paths, or names with empty, dot, or dot-dot parts.
- create_tree(entries, base_dir: Path, dry_run=False) -> counts dict with keys dirs, files, existing, skipped.
- detect_mode(path) -> "image" or "text": image by extension or magic bytes (PNG signature, JPEG, GIF8, RIFF, BM, and the TIFF byte orders).
- main().

CLI (prog tree2fs): positional input (type=Path); --base type=Path default Path.cwd(); -d/--assume-dir store_true; -n/--dry-run store_true; --engine choices auto, rapidocr, pytesseract, default auto; --keep-suffix store_true. Exit codes: 0 on success; 1 with a stderr message for a missing input file, unreadable input, or no entries found; OCR engine problems exit with a message.

## Behavior and Invariants

- Text path: the file is read as UTF-8 with errors replaced; the tool prints "Text: parsed N entries".
- OCR path: the image is opened with PIL (failure exits with a message), exif-transposed, converted to grayscale, inverted when the mean brightness is below 128, autocontrasted, and upscaled with LANCZOS by factor min(800 divided by the smaller side, 4) when that side is under 800 px. Tokens with confidence under 0.4, decoration-only tokens, footer matches and comment-like text are dropped, and leading decoration is stripped with the left offset adjusted. Tokens are grouped into rows by top coordinate with threshold max(6, 0.45 times pitch), where pitch is the median positive gap between consecutive tops (default 40). Each row's text joins its tokens left to right, collapsing whitespace around dots. The character width is the median of token width over token length for tokens of at least 2 characters, falling back to pitch divided by 2.2. Per-row depth prefers the detected marker column (marker xs clustered into 1-based depths, nearest cluster) and otherwise the row's left column (row-left means clustered likewise), both clustered with gap 0.8 times the character width. Entries carry the rounded top coordinate as line_no. A status line "OCR (engine): R rows from T raw tokens" is printed. OCR finding no readable or no usable entries exits with an error message.
- Creation: the base directory is resolved and created (unless dry run); a depth stack tracks the parent chain, popping while the top depth is at or below the entry depth (pop while stack top depth >= entry depth); an entry named dot seeds the stack with the base. Unsafe names are skipped with a stderr message and counted. Directories: mkdir with parents; print EXIST when already present else DIR (prefixed DRYRUN in dry-run mode), then push onto the stack. Files: create the parent, print EXIST when present else touch and FILE. Failures print to stderr and count as skipped. Ambiguity notes print before creation. The final line reads "Created/Would create D dir(s), F file(s) (E already existed, S skipped).".
- Dry run changes nothing on disk.

## Constraints


- Stdlib: argparse, itertools, pathlib, re, sys.
- Third-party exactly, all lazy-imported inside load_ocr and image_to_entries: PIL (Image.open, ImageOps.exif_transpose, ImageOps.invert, ImageOps.autocontrast, ImageStat.Stat, Image.LANCZOS), numpy (np.array of the PIL image fed to the OCR engine), pytesseract (image_to_data with Output.DICT and config --psm 6, using left, top, width, text and conf fields, dropping confidence below 40), rapidocr_onnxruntime (RapidOCR() called with the numpy array, returning results of box, text, score triples). OCR engines are optional at import time; text mode requires none of them.
- Keep the column-clustering depth inference (both the marker-pixel and text-left heuristics), the median and cluster helpers, and the stack-based creation walk.
"""

from __future__ import annotations
import argparse
import itertools
from pathlib import Path
import re
import sys


NODE_MARKERS = ("\u251c\u2500\u2500", "\u2514\u2500\u2500", "|--", "`--")
FOOTER_RE = re.compile(r"^\d+\s+(directories|files|dirs|items)(,\s*\d+\s+(directories|files|dirs|items))?$")
JUNK_LINE_CHARS = set(" \u2502\u251c\u2514\u2500|+-`")
JUNK_TOKEN_RE = re.compile(r"^[\u2502\u251c\u2514\u2500|+\-]+$")
LEAD_JUNK_RE = re.compile(r"^([\u2502\u251c\u2514\u2500|+`\-]{2,}|[\u2502\u251c\u2514\u2500|+`\-]+\s+)")


def strip_leading_junk(left, text):
    m = LEAD_JUNK_RE.match(text)
    if not m:
        return left, text
    return left + len(m.group(0)), text[m.end() :]


IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"}


def find_node_marker(line):
    best, best_len = None, 0
    for m in NODE_MARKERS:
        i = line.find(m)
        if i != -1 and (best is None or i < best):
            best, best_len = i, len(m)
    return best, best_len


def clean_name(raw, keep_suffix=False):
    raw = raw.strip()
    raw = re.sub(r"\s+#.*$", "", raw).strip()
    if not raw or raw.startswith("#"):
        return None, False
    explicit = raw.endswith("/")
    raw = raw.rstrip("/")
    if not keep_suffix:
        raw = raw.rstrip("*@=|")
    raw = raw.strip()
    if not raw:
        return None, explicit
    if raw == ".\\":
        raw = "."
    return raw, explicit


def median(values):
    s = sorted(values)
    n = len(s)
    if n == 0:
        return 0.0
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def cluster_means(values, min_gap=None):
    values = sorted(values)
    if len(values) <= 1:
        return [float(v) for v in values]
    if min_gap is None:
        diffs = [b - a for a, b in itertools.pairwise(values)]
        min_gap = max(4.0, 0.3 * max(diffs))
    clusters, cur = [], [values[0]]
    for v in values[1:]:
        if v - cur[-1] > min_gap:
            clusters.append(cur)
            cur = []
        cur.append(v)
    clusters.append(cur)
    return [sum(c) / len(c) for c in clusters]


def parse_tree_text(text, keep_suffix=False, warn=print):
    lines = text.splitlines()
    flat_list = not any(find_node_marker(line)[0] is not None for line in lines)
    candidates = []
    warnings = []
    for line_no, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            continue
        idx, mlen = find_node_marker(line)
        if idx is not None:
            raw = line[idx + mlen :].lstrip("\u2500 ")
            if raw.strip():
                candidates.append((line_no, idx, raw))
            continue
        if FOOTER_RE.fullmatch(stripped):
            continue
        if all(c in JUNK_LINE_CHARS for c in stripped):
            continue
        if flat_list:
            candidates.append((line_no, None, stripped))
        elif not candidates:
            candidates.append((line_no, None, stripped))
        else:
            warnings.append(f"line {line_no}: ignoring unrecognized line {stripped!r}")
    marker_idxs = sorted({idx for _, idx, _ in candidates if idx is not None})
    if marker_idxs:
        col_to_depth = {c: k + 1 for k, c in enumerate(marker_idxs)}
    else:
        col_to_depth = None
    entries = []
    for line_no, idx, raw in candidates:
        name, explicit = clean_name(raw, keep_suffix=keep_suffix)
        if name is None:
            continue
        if idx is None:
            depth = 1 if flat_list else 0
        elif col_to_depth is not None:
            depth = col_to_depth[idx]
        else:
            depth = 1
        entries.append({"depth": depth, "name": name, "is_dir": explicit, "explicit_dir": explicit, "line_no": line_no})
    for w in warnings:
        warn("warning: " + w)
    return entries


def load_ocr(choice):
    import numpy as np
    import pytesseract
    from rapidocr_onnxruntime import RapidOCR

    if choice in ("auto", "rapidocr"):
        try:
            engine = RapidOCR()

            def run(img):

                tokens = []
                res, _ = engine(np.array(img))
                for box, text, score in res or []:
                    try:
                        conf = float(score)
                    except (TypeError, ValueError):
                        conf = 0.0
                    xs = [float(p[0]) for p in box]
                    ys = [float(p[1]) for p in box]
                    tokens.append((min(xs), min(ys), max(xs) - min(xs), str(text).strip(), conf))
                return tokens

            return "rapidocr", run
        except ImportError:
            if choice == "rapidocr":
                sys.exit("error: rapidocr-onnxruntime is not installed (pip install rapidocr-onnxruntime)")
    if choice in ("auto", "pytesseract"):
        try:

            def run(img):
                data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT, config="--psm 6")
                tokens = []
                for i, t in enumerate(data["text"]):
                    t = (t or "").strip()
                    if not t:
                        continue
                    try:
                        conf = float(data["conf"][i])
                    except (TypeError, ValueError):
                        conf = 0.0
                    if conf < 40:
                        continue
                    tokens.append((int(data["left"][i]), int(data["top"][i]), int(data["width"][i]), t, conf))
                return tokens

            return "pytesseract", run
        except ImportError:
            if choice == "pytesseract":
                sys.exit("error: pytesseract is not installed (pip install pytesseract)")
    sys.exit(
        "error: no OCR engine available — install one with:\n"
        "    pip install rapidocr-onnxruntime     (recommended, self-contained)\n"
        "  or: pip install pytesseract            (requires the tesseract binary too)"
    )


def detect_marker_xs(img, rows, pitch, char_width):
    width, height = img.size
    px = img.load()
    out = []
    for top, parts in rows:
        left = parts[0][0]
        y0 = max(0, int(top - 0.35 * pitch))
        y1 = min(height, int(top + 0.55 * pitch))
        dark = []
        for x in range(width):
            is_dark = False
            for y in range(y0, y1):
                if px[x, y] < 180:
                    is_dark = True
                    break
            dark.append(is_dark)
        runs, i = [], 0
        while i < width:
            if dark[i]:
                j = i + 1
                while j < width and dark[j]:
                    j += 1
                runs.append((i, j))
                i = j
            else:
                i += 1
        cand = [s for s, e in runs if 1.2 * char_width <= (e - s) <= 6 * char_width and s < left - 0.2 * char_width]
        out.append(min(cand) if cand else None)
    return out


def image_to_entries(path, keep_suffix=False, engine="auto"):

    from PIL import Image, ImageOps, ImageStat

    try:
        img = Image.open(path)
    except Exception as e:
        sys.exit(f"error: cannot open image {path}: {e}")
    img = ImageOps.exif_transpose(img)
    img = img.convert("L")
    if ImageStat.Stat(img).mean[0] < 128:
        img = ImageOps.invert(img)
    img = ImageOps.autocontrast(img)
    small = min(img.size)
    if small < 800:
        factor = min(800 / small, 4.0)
        img = img.resize((round(img.width * factor), round(img.height * factor)), Image.LANCZOS)
    engine_name, ocr = load_ocr(engine)
    tokens = ocr(img)
    raw_count = len(tokens)
    kept = []
    for left, top, width, text, conf in tokens:
        if conf < 0.4:
            continue
        if JUNK_TOKEN_RE.fullmatch(text):
            continue
        if FOOTER_RE.fullmatch(text):
            continue
        if text.startswith("#"):
            continue
        left, text = strip_leading_junk(left, text)
        if not text.strip():
            continue
        kept.append((left, top, width, text.strip()))
    tokens = kept
    if not tokens:
        sys.exit(f"error: OCR found no readable entries in {path}")
    cell_widths = [w / max(1, len(t)) for _l, _t, w, t, *_ in tokens if len(t) >= 2 and w > 0]
    tokens.sort(key=lambda t: (t[1], t[0]))
    tops = [t[1] for t in tokens]
    top_diffs = [b - a for a, b in itertools.pairwise(tops) if b - a > 0]
    pitch = median(top_diffs) if top_diffs else 40.0
    row_thresh = max(6.0, 0.45 * pitch)
    rows = []
    for left, top, _w, text in tokens:
        if rows and top - rows[-1][0] <= row_thresh:
            rows[-1][1].append((left, text))
        else:
            rows.append((top, [(left, text)]))
    row_lefts, row_names = [], []
    for top, parts in rows:
        parts.sort(key=lambda p: p[0])
        row_lefts.append(parts[0][0])
        row_names.append(re.sub(r"\s*\.\s*", ".", "".join(p[1] for p in parts)))
    if not cell_widths:
        cell_widths = [pitch / 2.2]
    char_width = median(cell_widths)
    marker_xs = detect_marker_xs(img, rows, pitch, char_width)
    col_gap = 0.8 * char_width
    ocr_means = cluster_means(row_lefts, min_gap=col_gap)
    ocr_depth = {m: k + 1 for k, m in enumerate(ocr_means)}
    marker_means = cluster_means([m for m in marker_xs if m is not None], min_gap=col_gap)
    marker_depth = {m: k + 1 for k, m in enumerate(marker_means)}

    def depth_of(i):
        m = marker_xs[i]
        if m is not None and marker_means:
            nearest = min(marker_means, key=lambda x: abs(x - m))
            return marker_depth[nearest]
        nearest = min(ocr_means, key=lambda x: abs(x - row_lefts[i]))
        return ocr_depth[nearest]

    entries = []
    for i, (top, left, raw) in enumerate(zip((r[0] for r in rows), row_lefts, row_names, strict=False)):
        name, explicit = clean_name(raw, keep_suffix=keep_suffix)
        if name is None:
            continue
        entries.append({
            "depth": depth_of(i),
            "name": name,
            "is_dir": explicit,
            "explicit_dir": explicit,
            "line_no": round(top),
        })
    if not entries:
        sys.exit(f"error: OCR found no usable entries in {path}")
    return engine_name, entries, {"tokens": raw_count, "rows": len(rows)}


def finalize(entries, assume_dir=False):
    for i, e in enumerate(entries):
        if e["name"] == ".":
            e["is_dir"] = True
            continue
        if e["explicit_dir"]:
            e["is_dir"] = True
            continue
        has_children = i + 1 < len(entries) and entries[i + 1]["depth"] > e["depth"]
        if has_children or assume_dir:
            e["is_dir"] = True
        else:
            e["is_dir"] = False


def ambiguous_notes(entries, assume_dir=False):
    notes = []
    ambiguous = [
        e["name"]
        for i, e in enumerate(entries)
        if e["name"] != "."
        and not e["explicit_dir"]
        and not (i + 1 < len(entries) and entries[i + 1]["depth"] > e["depth"])
    ]
    if ambiguous:
        n = len(ambiguous)
        noun = "entry" if n == 1 else "entries"
        if assume_dir:
            notes.append(
                f"{n} {noun} had no visible children -> created as director{'y' if n == 1 else 'ies'} (--assume-dir)"
            )
        else:
            notes.append(
                f"{n} {noun} had no visible children -> created as "
                f"file{'s' if n != 1 else ''}; re-run with --assume-dir "
                "to make them directories"
            )
    return notes


def _unsafe_name(name):
    p = Path(name)
    return not name or "\\" in name or p.is_absolute() or any(part in ("", ".", "..") for part in p.parts)


def create_tree(entries, base_dir: Path, dry_run=False):
    base_dir = base_dir.resolve()
    if not dry_run:
        base_dir.mkdir(parents=True, exist_ok=True)
    stack = []
    counts = {"dirs": 0, "files": 0, "existing": 0, "skipped": 0}
    for entry in entries:
        depth = entry["depth"]
        name = entry["name"]
        is_dir = entry["is_dir"]
        prefix = "DRYRUN " if dry_run else ""
        if name == ".":
            if not stack:
                stack.append((0, base_dir))
            continue
        if _unsafe_name(name):
            print(f"{prefix}SKIP  unsafe path: {name!r}", file=sys.stderr)
            counts["skipped"] += 1
            continue
        while stack and stack[-1][0] >= depth:
            stack.pop()
        parent = stack[-1][1] if stack else base_dir
        target = parent / name
        if is_dir:
            try:
                already = not dry_run and target.exists()
                if not dry_run and not already:
                    target.mkdir(parents=True, exist_ok=True)
                rel = target.relative_to(base_dir) if target != base_dir else Path(".")
                if already:
                    print(f"EXIST {rel}/")
                    counts["existing"] += 1
                else:
                    print(f"{prefix}DIR   {rel}/")
                    counts["dirs"] += 1
            except Exception as e:
                print(f"Failed to create dir {target}: {e}", file=sys.stderr)
                counts["skipped"] += 1
                continue
            stack.append((depth, target))
        else:
            try:
                if not dry_run:
                    target.parent.mkdir(parents=True, exist_ok=True)
                if not dry_run and target.exists():
                    print(f"EXIST {target.relative_to(base_dir)}")
                    counts["existing"] += 1
                else:
                    if not dry_run:
                        target.touch()
                    print(f"{prefix}FILE  {target.relative_to(base_dir)}")
                    counts["files"] += 1
            except Exception as e:
                print(f"Failed to create file {target}: {e}", file=sys.stderr)
                counts["skipped"] += 1
    return counts


def detect_mode(path: Path):
    if path.suffix.lower() in IMG_EXTS:
        return "image"
    try:
        head = path.open("rb").read(16)
        magics = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF8", b"RIFF", b"BM", b"II*\x00", b"MM\x00*")
        if any(head.startswith(m) for m in magics):
            return "image"
    except OSError:
        pass
    return "text"


def main():
    parser = argparse.ArgumentParser(
        prog="tree2fs",
        description="Recreate a directory tree from a `tree` listing (text) or a screenshot of one (OCR).",
        epilog=(
            "examples:\n"
            "  tree2fs tree.txt                     # build from a text listing\n"
            "  tree2fs screenshot.png               # build from a screenshot (OCR)\n"
            "  tree2fs tree.txt --base /tmp/out     # build elsewhere\n"
            "  tree2fs tree.txt -d -n               # ambiguous entries as dirs, dry run"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("input", type=Path, help="text listing or screenshot image")
    parser.add_argument(
        "--base", type=Path, default=Path.cwd(), help="directory to build the tree in (default: current directory)"
    )
    parser.add_argument(
        "-d",
        "--assume-dir",
        action="store_true",
        help="entries without visible children are created as directories (default: files)",
    )
    parser.add_argument("-n", "--dry-run", action="store_true", help="print the plan without creating anything")
    parser.add_argument(
        "--engine", choices=("auto", "rapidocr", "pytesseract"), default="auto", help="OCR engine (default: auto)"
    )
    parser.add_argument("--keep-suffix", action="store_true", help="keep tree -F suffixes (* @ = |) in names")
    args = parser.parse_args()
    input_path = args.input
    if not input_path.is_file():
        print(f"error: input file not found: {input_path}", file=sys.stderr)
        sys.exit(1)
    if detect_mode(input_path) == "image":
        engine_name, entries, stats = image_to_entries(input_path, keep_suffix=args.keep_suffix, engine=args.engine)
        print(f"OCR ({engine_name}): {stats['rows']} rows from {stats['tokens']} raw tokens")
    else:
        try:
            text = input_path.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            print(f"error: cannot read {input_path}: {e}", file=sys.stderr)
            sys.exit(1)
        entries = parse_tree_text(text, keep_suffix=args.keep_suffix)
        print(f"Text: parsed {len(entries)} entries")
    if not entries:
        print("error: no entries found in input.", file=sys.stderr)
        sys.exit(1)
    finalize(entries, assume_dir=args.assume_dir)
    for note in ambiguous_notes(entries, assume_dir=args.assume_dir):
        print("note: " + note)
    counts = create_tree(entries, args.base, dry_run=args.dry_run)
    what = "Would create" if args.dry_run else "Created"
    print(
        f"{what} {counts['dirs']} dir(s), {counts['files']} file(s)"
        f" ({counts['existing']} already existed, {counts['skipped']} skipped)."
    )


if __name__ == "__main__":
    raise SystemExit(main())
