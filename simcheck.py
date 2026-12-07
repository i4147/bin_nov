#!/data/data/com.termux/files/usr/bin/env python
"""
simcheck.py — Similarity & dependency reporter for standalone Python scripts.

Scans .py files in a directory (non-recursive) and produces an HTML report with:

  * per-file stdlib-only analysis (imports classified as stdlib / local / 3rd-party)
  * a requirements.txt listing the 3rd-party dependencies of the scanned scripts
  * duplicate function names, class names and function bodies across files
  * pairwise file similarity using several metrics:
        - text ratio            (difflib)
        - ssdeep                (ppdeep / ssdeep)         [optional]
        - simhash Hamming dist  (simhash)                 [optional]
        - minhash Jaccard       (datasketch)              [optional]
        - sdhash                (sdhash binary)           [optional]

Any optional tool that is not installed is silently skipped.

Usage:
    python simcheck.py [DIR] [-o REPORT.html] [--no-requirements]
                       [--threshold N]

Run `python simcheck.py -h` for details.
"""
from __future__ import annotations

import argparse
import ast
import datetime
import difflib
import hashlib
import html
import itertools
import os
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

# ---------------------------------------------------------------------------
# Optional dependencies — imported best-effort, skipped if unavailable
# ---------------------------------------------------------------------------

# ssdeep: prefer pure-python `ppdeep`, fall back to python-ssdeep (`ssdeep`)
_ppdeep = None
try:
    import ppdeep as _ppdeep
except Exception:
    try:
        import ssdeep as _ppdeep  # same hash()/compare() API
    except Exception:
        _ppdeep = None
HAVE_SSDEEP = _ppdeep is not None

try:
    from simhash import Simhash as _Simhash
except Exception:
    _Simhash = None
HAVE_SIMHASH = _Simhash is not None

try:
    from datasketch import MinHash as _MinHash
except Exception:
    _MinHash = None
HAVE_MINHASH = _MinHash is not None

SDHASH_BIN = shutil.which("sdhash")
HAVE_SDHASH = SDHASH_BIN is not None


# ---------------------------------------------------------------------------
# stdlib detection
# ---------------------------------------------------------------------------

def _stdlib_names() -> set[str]:
    if hasattr(sys, "stdlib_module_names"):  # py>=3.10
        return set(sys.stdlib_module_names)
    import sysconfig
    names = set(sys.builtin_module_names)
    stdlib_dir = sysconfig.get_paths().get("stdlib")
    if stdlib_dir and os.path.isdir(stdlib_dir):
        for entry in os.listdir(stdlib_dir):
            full = os.path.join(stdlib_dir, entry)
            if entry.endswith(".py"):
                names.add(entry[:-3])
            elif os.path.isdir(full) and entry not in (
                "site-packages", "dist-packages", "__pycache__"
            ):
                names.add(entry)
    return names


STDLIB = _stdlib_names() | {"__future__", "builtins"}

# Common mismatches between import-name and PyPI distribution name
PIP_HINTS = {
    "PIL": "Pillow",
    "cv2": "opencv-python",
    "bs4": "beautifulsoup4",
    "sklearn": "scikit-learn",
    "yaml": "PyYAML",
    "dotenv": "python-dotenv",
    "dateutil": "python-dateutil",
    "Crypto": "pycryptodome",
    "Cryptodome": "pycryptodomex",
    "serial": "pyserial",
    "OpenSSL": "pyOpenSSL",
    "MySQLdb": "mysqlclient",
    "psycopg2": "psycopg2-binary",
    "jwt": "PyJWT",
    "git": "GitPython",
    "fitz": "PyMuPDF",
    "pkg_resources": "setuptools",
    "attr": "attrs",
    "wx": "wxPython",
    "gi": "PyGObject",
    "snappy": "python-snappy",
}

def pip_name(mod: str) -> str:
    return PIP_HINTS.get(mod, mod)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text)


def sdhash_get(path: Path) -> str | None:
    if not HAVE_SDHASH:
        return None
    for cmd in ([SDHASH_BIN, "-q", str(path)], [SDHASH_BIN, str(path)]):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if r.returncode == 0 and r.stdout.strip():
                return r.stdout.strip().splitlines()[0].strip()
        except Exception:
            continue
    return None


_INT_RE = re.compile(r"\d+")


def sdhash_compare(h1: str, h2: str) -> int | None:
    if not HAVE_SDHASH or not h1 or not h2:
        return None
    try:
        r = subprocess.run(
            [SDHASH_BIN, "-c", h1, h2],
            capture_output=True, text=True, timeout=120,
        )
        if r.returncode != 0:
            return None
        nums = [int(n) for n in _INT_RE.findall(r.stdout)]
        nums = [n for n in nums if 0 <= n <= 100]
        return max(nums) if nums else None
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------

def analyze_file(path: Path) -> dict:
    text = path.read_text(encoding="utf-8", errors="replace")
    info = {
        "path": path,
        "name": path.name,
        "text": text,
        "size": len(text.encode("utf-8", errors="replace")),
        "loc": sum(1 for ln in text.splitlines() if ln.strip()),
        "imports": set(),
        "functions": [],   # {"name", "lineno", "body_hash"}
        "classes": [],     # {"name", "lineno"}
        "parse_error": None,
        "hashes": {},
    }
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError as e:
        info["parse_error"] = f"{e.msg} (line {e.lineno})"
        return info

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                info["imports"].add(a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                info["imports"].add(node.module.split(".")[0])
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            try:
                body_repr = ast.dump(
                    ast.Module(body=node.body, type_ignores=[]),
                    annotate_fields=True,
                    include_attributes=False,
                )
                body_hash = hashlib.sha1(body_repr.encode()).hexdigest()
            except Exception:
                body_hash = None
            info["functions"].append(
                {"name": node.name, "lineno": node.lineno, "body_hash": body_hash}
            )
        elif isinstance(node, ast.ClassDef):
            info["classes"].append({"name": node.name, "lineno": node.lineno})

    return info


def compute_hashes(info: dict) -> None:
    text = info["text"]
    toks = tokenize(text)
    h = {}

    if HAVE_SSDEEP:
        try:
            h["ssdeep"] = _ppdeep.hash(text.encode("utf-8", errors="replace"))
        except Exception:
            h["ssdeep"] = None

    if HAVE_SIMHASH:
        try:
            h["simhash"] = _Simhash(toks).value
        except Exception:
            h["simhash"] = None

    if HAVE_MINHASH:
        try:
            m = _MinHash(num_perm=128)
            for t in toks:
                m.update(t.encode("utf-8"))
            h["minhash"] = m
        except Exception:
            h["minhash"] = None

    if HAVE_SDHASH:
        h["sdhash"] = sdhash_get(info["path"])

    info["hashes"] = h


def pair_similarity(a: dict, b: dict) -> dict:
    res = {}

    # text similarity (skip huge files to stay responsive)
    if max(a["size"], b["size"]) <= 2_000_000:
        try:
            res["text"] = difflib.SequenceMatcher(
                None, a["text"], b["text"], autojunk=False
            ).ratio() * 100.0
        except Exception:
            res["text"] = None
    else:
        res["text"] = None

    # ssdeep
    ha, hb = a["hashes"].get("ssdeep"), b["hashes"].get("ssdeep")
    if HAVE_SSDEEP and ha and hb:
        try:
            res["ssdeep"] = int(_ppdeep.compare(ha, hb))
        except Exception:
            res["ssdeep"] = None

    # simhash
    va, vb = a["hashes"].get("simhash"), b["hashes"].get("simhash")
    if HAVE_SIMHASH and va is not None and vb is not None:
        try:
            res["simhash_dist"] = bin(va ^ vb).count("1")
        except Exception:
            res["simhash_dist"] = None

    # minhash
    ma, mb = a["hashes"].get("minhash"), b["hashes"].get("minhash")
    if HAVE_MINHASH and ma and mb:
        try:
            res["minhash"] = ma.jaccard(mb)
        except Exception:
            res["minhash"] = None

    # sdhash
    sa, sb = a["hashes"].get("sdhash"), b["hashes"].get("sdhash")
    if HAVE_SDHASH and sa and sb:
        res["sdhash"] = sdhash_compare(sa, sb)

    return res


# ---------------------------------------------------------------------------
# HTML helpers
# ---------------------------------------------------------------------------

def esc(x) -> str:
    return html.escape("" if x is None else str(x))


def fmt_pct(x, digits=1):
    return "—" if x is None else f"{x:.{digits}f}%"


def fmt_float(x, digits=3):
    return "—" if x is None else f"{x:.{digits}f}"


def fmt_bytes(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024.0
    return f"{n:.1f} TB"


def badge(ok: bool, yes="yes", no="no"):
    return f'<span class="badge {"ok" if ok else "no"}">{esc(yes if ok else no)}</span>'


CSS = """
body{font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;
     margin:2em auto;max-width:1400px;padding:0 1em;color:#222;background:#fafbfc}
h1{border-bottom:3px solid #333;padding-bottom:.3em}
h2{margin-top:2em;border-bottom:1px solid #ccc;padding-bottom:.2em}
table{border-collapse:collapse;width:100%;margin:.8em 0;background:#fff;
      box-shadow:0 1px 3px rgba(0,0,0,.05);font-size:13px}
th,td{border:1px solid #e2e4e8;padding:6px 9px;text-align:left;vertical-align:top}
th{background:#f2f4f7;font-weight:600;position:sticky;top:0}
tr:nth-child(even) td{background:#fafbfc}
code{background:#f2f4f7;padding:1px 4px;border-radius:3px;font-size:12px}
.badge{display:inline-block;padding:1px 7px;border-radius:9px;
       font-size:11px;font-weight:600;color:#fff}
.badge.ok{background:#2e8b57}
.badge.no{background:#b0413e}
.muted{color:#888;font-size:12px}
.summary{background:#fff;border:1px solid #e2e4e8;border-radius:6px;
         padding:1em 1.2em;margin:1em 0}
.summary ul{margin:.3em 0;padding-left:1.4em}
pre{background:#f2f4f7;padding:1em;border-radius:6px;overflow-x:auto;font-size:12px}
.section-note{color:#666;font-size:12px;margin-top:-.3em}
"""


# ---------------------------------------------------------------------------
# Report rendering
# ---------------------------------------------------------------------------

def render_report(files: list[dict], pair_results: list[dict],
                  local_modules: set[str], scanned_dir: Path,
                  req_lines: list[str]) -> str:
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    parts: list[str] = []
    parts.append("<!DOCTYPE html><html><head><meta charset='utf-8'>")
    parts.append("<title>Python Script Similarity Report</title>")
    parts.append(f"<style>{CSS}</style></head><body>")
    parts.append("<h1>Python Script Similarity Report</h1>")
    parts.append(
        f"<p class='muted'>Directory: <code>{esc(scanned_dir)}</code> "
        f"&middot; Generated: {esc(now)} &middot; Files: {len(files)}</p>"
    )

    # ---- Environment ------------------------------------------------------
    tool_state = [
        ("ssdeep (ppdeep/ssdeep)", HAVE_SSDEEP),
        ("simhash", HAVE_SIMHASH),
        ("minhash (datasketch)", HAVE_MINHASH),
        ("sdhash (binary)", HAVE_SDHASH),
    ]
    parts.append("<div class='summary'><strong>Available similarity tools</strong><ul>")
    for name, ok in tool_state:
        status = "available" if ok else "not installed — skipped"
        parts.append(f"<li>{esc(name)}: <b>{esc(status)}</b></li>")
    parts.append("</ul></div>")

    # ---- Overview ---------------------------------------------------------
    parts.append("<h2>1. Files Overview</h2>")
    parts.append(
        "<table><thead><tr>"
        "<th>File</th><th>Size</th><th>LOC</th>"
        "<th>Stdlib-only</th><th>No 3rd-party</th>"
        "<th>3rd-party imports</th><th>Local imports</th>"
        "<th>#Functions</th><th>#Classes</th><th>Notes</th>"
        "</tr></thead><tbody>"
    )
    for info in files:
        third = ", ".join(sorted(info["third_imports"])) or "—"
        local = ", ".join(sorted(info["local_imports"])) or "—"
        notes = ""
        if info["parse_error"]:
            notes = f"<span style='color:#b0413e'>parse error: {esc(info['parse_error'])}</span>"
        parts.append(
            "<tr>"
            f"<td><code>{esc(info['name'])}</code></td>"
            f"<td>{esc(fmt_bytes(info['size']))}</td>"
            f"<td>{info['loc']}</td>"
            f"<td>{badge(info['stdlib_only'])}</td>"
            f"<td>{badge(info['no_third_party'])}</td>"
            f"<td>{esc(third)}</td>"
            f"<td>{esc(local)}</td>"
            f"<td>{len(info['functions'])}</td>"
            f"<td>{len(info['classes'])}</td>"
            f"<td>{notes}</td>"
            "</tr>"
        )
    parts.append("</tbody></table>")

    # ---- Stdlib-only scripts ---------------------------------------------
    stdlib_only = [i for i in files if i["stdlib_only"]]
    no_third = [i for i in files if i["no_third_party"] and not i["stdlib_only"]]

    parts.append("<h2>2. Stdlib-only Scripts</h2>")
    parts.append(
        "<p class='section-note'>Scripts whose imports resolve entirely to the "
        "Python standard library (no third-party and no local imports).</p>"
    )
    if stdlib_only:
        parts.append("<ul>")
        for i in stdlib_only:
            parts.append(f"<li><code>{esc(i['name'])}</code> "
                         f"<span class='muted'>({', '.join(sorted(i['stdlib_imports'])) or 'no imports'})</span></li>")
        parts.append("</ul>")
    else:
        parts.append("<p class='muted'>None.</p>")

    if no_third:
        parts.append("<p class='section-note'>Scripts with local-module imports but "
                     "no third-party imports:</p><ul>")
        for i in no_third:
            parts.append(f"<li><code>{esc(i['name'])}</code> "
                         f"&rarr; local: {esc(', '.join(sorted(i['local_imports'])))}</li>")
        parts.append("</ul>")

    # ---- Requirements -----------------------------------------------------
    parts.append("<h2>3. Third-party Dependencies (requirements.txt)</h2>")
    if req_lines:
        parts.append("<pre>" + esc("\n".join(req_lines)) + "</pre>")
        parts.append("<p class='section-note'>Written to <code>requirements.txt</code> "
                     "in the scanned directory. Verify package names before installing.</p>")
    else:
        parts.append("<p class='muted'>No third-party imports found — nothing to write.</p>")

    # ---- Common imports ---------------------------------------------------
    import_users = defaultdict(set)
    for info in files:
        for m in info["imports"]:
            import_users[m].add(info["name"])
    common = sorted(
        [(m, sorted(v)) for m, v in import_users.items() if len(v) > 1],
        key=lambda kv: (-len(kv[1]), kv[0]),
    )
    parts.append("<h2>4. Imports Shared by Multiple Files</h2>")
    if common:
        parts.append("<table><thead><tr><th>Module</th><th>Files</th>"
                     "<th>Kind</th></tr></thead><tbody>")
        for m, users in common:
            if m in STDLIB:
                kind = "stdlib"
            elif m in local_modules:
                kind = "local"
            else:
                kind = "3rd-party"
            parts.append(
                f"<tr><td><code>{esc(m)}</code></td>"
                f"<td>{esc(', '.join(users))}</td><td>{esc(kind)}</td></tr>"
            )
        parts.append("</tbody></table>")
    else:
        parts.append("<p class='muted'>No import is used by more than one file.</p>")

    # ---- Duplicate functions / classes -----------------------------------
    fn_files = defaultdict(set)
    fn_locs = defaultdict(list)
    for info in files:
        for f in info["functions"]:
            fn_files[f["name"]].add(info["name"])
            fn_locs[f["name"]].append(f"{info['name']}:{f['lineno']}")

    cl_files = defaultdict(set)
    cl_locs = defaultdict(list)
    for info in files:
        for c in info["classes"]:
            cl_files[c["name"]].add(info["name"])
            cl_locs[c["name"]].append(f"{info['name']}:{c['lineno']}")

    dup_fn = sorted((n, fn_files[n], fn_locs[n]) for n in fn_files
                    if len(fn_files[n]) > 1)
    dup_cl = sorted((n, cl_files[n], cl_locs[n]) for n in cl_files
                    if len(cl_files[n]) > 1)

    parts.append("<h2>5. Functions Defined in More Than One File</h2>")
    if dup_fn:
        parts.append("<table><thead><tr><th>Function</th><th>Files</th>"
                     "<th>Locations</th></tr></thead><tbody>")
        for name, fs, locs in dup_fn:
            parts.append(
                f"<tr><td><code>{esc(name)}</code></td>"
                f"<td>{esc(', '.join(sorted(fs)))}</td>"
                f"<td class='muted'>{esc(', '.join(locs))}</td></tr>"
            )
        parts.append("</tbody></table>")
    else:
        parts.append("<p class='muted'>None.</p>")

    parts.append("<h2>6. Classes Defined in More Than One File</h2>")
    if dup_cl:
        parts.append("<table><thead><tr><th>Class</th><th>Files</th>"
                     "<th>Locations</th></tr></thead><tbody>")
        for name, fs, locs in dup_cl:
            parts.append(
                f"<tr><td><code>{esc(name)}</code></td>"
                f"<td>{esc(', '.join(sorted(fs)))}</td>"
                f"<td class='muted'>{esc(', '.join(locs))}</td></tr>"
            )
        parts.append("</tbody></table>")
    else:
        parts.append("<p class='muted'>None.</p>")

    # ---- Duplicate function bodies ---------------------------------------
    body_groups = defaultdict(list)
    for info in files:
        for f in info["functions"]:
            if f["body_hash"]:
                body_groups[f["body_hash"]].append(
                    (info["name"], f["name"], f["lineno"])
                )
    dup_bodies = {h: v for h, v in body_groups.items() if len(v) > 1}

    parts.append("<h2>7. Duplicate Function Bodies (same logic, any name)</h2>")
    if dup_bodies:
        parts.append("<table><thead><tr><th>Hash</th><th>Occurrences</th>"
                     "</tr></thead><tbody>")
        for h, occ in sorted(dup_bodies.items(), key=lambda kv: -len(kv[1])):
            occ_str = ", ".join(f"{fname}:{ln}(<code>{esc(nm)}</code>)"
                                for fname, nm, ln in occ)
            parts.append(
                f"<tr><td><code>{esc(h[:12])}</code></td>"
                f"<td>{occ_str}</td></tr>"
            )
        parts.append("</tbody></table>")
    else:
        parts.append("<p class='muted'>None.</p>")

    # ---- Pairwise similarity ---------------------------------------------
    parts.append("<h2>8. Pairwise File Similarity</h2>")
    parts.append(
        "<p class='section-note'>Text % = difflib ratio &middot; "
        "ssdeep 0–100 (higher = more similar) &middot; "
        "SimHash distance 0–64 (lower = more similar) &middot; "
        "MinHash Jaccard 0–1 (higher = more similar) &middot; "
        "sdhash 0–100 (higher = more similar).</p>"
    )

    cols = [("text", "Text %")]
    if HAVE_SSDEEP:
        cols.append(("ssdeep", "ssdeep"))
    if HAVE_SIMHASH:
        cols.append(("simhash_dist", "SimHash dist"))
    if HAVE_MINHASH:
        cols.append(("minhash", "MinHash Jaccard"))
    if HAVE_SDHASH:
        cols.append(("sdhash", "sdhash"))

    if pair_results:
        parts.append("<table><thead><tr><th>File A</th><th>File B</th>")
        for _, label in cols:
            parts.append(f"<th>{esc(label)}</th>")
        parts.append("</tr></thead><tbody>")
        for r in pair_results:
            parts.append(
                f"<tr><td><code>{esc(r['a'])}</code></td>"
                f"<td><code>{esc(r['b'])}</code></td>"
            )
            for key, _ in cols:
                v = r.get(key)
                if key == "text":
                    cell = fmt_pct(v)
                elif key == "ssdeep":
                    cell = "—" if v is None else str(v)
                elif key == "simhash_dist":
                    cell = "—" if v is None else str(v)
                elif key == "minhash":
                    cell = fmt_float(v)
                elif key == "sdhash":
                    cell = "—" if v is None else str(v)
                else:
                    cell = "—"
                parts.append(f"<td>{esc(cell)}</td>")
            parts.append("</tr>")
        parts.append("</tbody></table>")
    else:
        parts.append("<p class='muted'>Fewer than two files — nothing to compare.</p>")

    parts.append("</body></html>")
    return "".join(parts)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(
        description="Similarity & dependency report for standalone Python scripts.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    ap.add_argument("directory", nargs="?", default=".",
                    help="directory to scan (default: .)")
    ap.add_argument("-o", "--output", default=None,
                    help="output HTML file (default: sim_report.html inside DIR)")
    ap.add_argument("--no-requirements", action="store_true",
                    help="do not write requirements.txt")
    ap.add_argument("--threshold", type=float, default=0.0,
                    help="only show pairs whose max similarity score >= N (0-100)")
    args = ap.parse_args()

    root = Path(args.directory).resolve()
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        sys.exit(1)

    py_files = sorted(p for p in root.iterdir()
                      if p.is_file() and p.suffix == ".py")
    if not py_files:
        print(f"error: no .py files found in {root}", file=sys.stderr)
        sys.exit(0)

    local_modules = {p.stem for p in py_files}

    print(f"[*] Scanning {len(py_files)} file(s) in {root}", file=sys.stderr)

    # --- analyze each file ------------------------------------------------
    files: list[dict] = []
    for p in py_files:
        info = analyze_file(p)
        compute_hashes(info)

        stdlib_imports = set()
        local_imports = set()
        third_imports = set()
        for m in info["imports"]:
            if m in STDLIB:
                stdlib_imports.add(m)
            elif m in local_modules:
                local_imports.add(m)
            else:
                third_imports.add(m)
        info["stdlib_imports"] = stdlib_imports
        info["local_imports"] = local_imports
        info["third_imports"] = third_imports
        info["stdlib_only"] = not (local_imports or third_imports)
        info["no_third_party"] = not third_imports

        files.append(info)
        print(f"    - {p.name}: "
              f"{len(info['functions'])} fn / {len(info['classes'])} cls / "
              f"3rd-party={sorted(third_imports) or 'none'}",
              file=sys.stderr)

    # --- requirements.txt -------------------------------------------------
    req_lines: list[str] = []
    if not args.no_requirements:
        all_third = sorted({m for i in files for m in i["third_imports"]})
        for mod in all_third:
            pkg = pip_name(mod)
            if pkg != mod:
                req_lines.append(f"{pkg}  # imported as '{mod}'")
            else:
                req_lines.append(pkg)
        req_path = root / "requirements.txt"
        try:
            req_path.write_text(
                "\n".join(req_lines) + ("\n" if req_lines else ""),
                encoding="utf-8",
            )
            print(f"[*] Wrote {req_path} ({len(req_lines)} entries)", file=sys.stderr)
        except OSError as e:
            print(f"[!] Could not write requirements.txt: {e}", file=sys.stderr)

    # --- pairwise similarity ---------------------------------------------
    print("[*] Computing pairwise similarity …", file=sys.stderr)
    pair_results: list[dict] = []
    n = len(files)
    for idx, (a, b) in enumerate(itertools.combinations(files, 2), 1):
        sim = pair_similarity(a, b)
        # keep only pairs above the threshold on *at least one* available metric
        def score_for(v, key):
            if v is None:
                return 0.0
            if key == "simhash_dist":
                return (64 - v) / 64 * 100
            if key == "minhash":
                return v * 100
            return float(v)

        max_score = max(
            (score_for(sim.get(k), k) for k in
             ("text", "ssdeep", "simhash_dist", "minhash", "sdhash")),
            default=0.0,
        )
        if max_score >= args.threshold:
            sim["a"] = a["name"]
            sim["b"] = b["name"]
            pair_results.append(sim)
        if idx % 50 == 0:
            print(f"    … {idx} pairs processed", file=sys.stderr)

    # sort by best overall similarity (text desc)
    pair_results.sort(key=lambda r: -(r.get("text") or 0))

    # --- HTML report ------------------------------------------------------
    out_path = Path(args.output) if args.output else (root / "sim_report.html")
    html_doc = render_report(files, pair_results, local_modules, root, req_lines)
    out_path.write_text(html_doc, encoding="utf-8")
    print(f"[*] Wrote report: {out_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
