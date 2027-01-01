#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement simreporter.py, a stdlib-only Termux CLI that statically analyzes every file under a directory tree and writes similarity_report.json grouping scripts that do nearly the same job, with pair scores, clusters, functional families, and exact-duplicate detection.

## Goal
Walk a root directory (default: current directory), extract textual, lexical, and (for .py) AST features from every file up to 5 MB, score candidate pairs for similarity, cluster high-scoring files, and emit a single JSON report describing near-duplicate and same-purpose scripts. Static analysis only: no file is ever executed. Stdout prints a short "wrote ..." confirmation with summary counts. Exit code 0 normally; exit code 2 when the root is not a directory (error printed to stderr).

## Interface
- Constants (part of the contract): SCHEMA_VERSION = "1.1"; IGNORE_DIRS (16 dir names: .git, __pycache__, node_modules, .venv, venv, .mypy_cache, .pytest_cache, build, dist, .tox, .eggs, .idea, .vscode, .ruff_cache, .cache); MAX_FILE_SIZE = 5 MB; SIGNAL_WEIGHTS mapping feature type to weight (lex 1.0, anon 0.7, ast 0.9, call 2.0, imp 2.2, opt 3.0, word 1.1, stem 3.2, def 1.2); API_FEATURES = (call, imp, opt); PURPOSE_FEATURES = (call, imp, opt, def, word, stem); GROUP_THRESHOLD_PCT = 30.0; candidate gates CANDIDATE_COS_ALL = 0.05, CANDIDATE_COS_API = 0.12, CANDIDATE_COS_PURPOSE = 0.12, CANDIDATE_CONTAINMENT = 0.30; FILENAME_BOOST_MIN = 0.72; NEAR_COPY_MIN = 0.85; IDF_DROP_DF_ABS = 300; IDF_DROP_DF_RATIO = 0.45; IDF_EPS = 0.15; PY_KEYWORDS (the standard Python keyword set); STOPWORDS (fixed list: the, a, an, and, or, of, to, in, on, at, by, for, with, from, into, as, is, are, be, been, being, py, script, tool, tools, util, utils, helper, helpers, file, files, test, tests, main, new, old, get, set, make, do, run, use, data, sh, bash).
- Tokenizers: full_tokens(text) via a token regex matching identifiers, integer runs, and single symbol characters; ident_tokens(text) identifiers only; k_shingles(tokens, k=5) -> set of space-joined k-length windows (empty when fewer than k tokens); stem_words(stem) splits a filename stem on non-alphanumerics then camelCase boundaries, lowercases, keeps alphabetic words of length over 1; normalize_stem(stem) lowercases, removes digits, collapses underscore/hyphen runs to one underscore, strips edge underscores.
- extract_features(path: Path) -> dict or None: returns None on unreadable, oversized, or undecodable files; otherwise a dict with keys features (nine sets keyed lex, anon, ast, call, imp, opt, word, stem, def), shingles (5-gram set of full tokens), stem, stem_norm, stem_words, lines, parse_ok, is_python, hash (first 16 hex chars of sha256 over raw bytes).
- scan_files(root: Path) -> generator of Paths; build_idf(feature_dicts) -> dict; build_vector(features, idf, allowed_types=None, weights=None) -> dict; vector_norm(v) -> float; cosine(v1, n1, v2, n2) -> float; containment(sh_a, sh_b) -> float; name_similarity(rec_a, rec_b) -> float; compute_score(cos_all, con, cos_api, cos_purpose, name_sim) -> float; generate_candidates(records) -> set of (i, j) index pairs with i less than j; _score_pair(args) -> Optional[(i, j, metrics dict)]; cluster_frontier(n, pair_scores, threshold) -> (groups, assignment); build_families(records, assignment, min_count=5, top_k=30) -> list of dicts; find_exact_duplicates(records) -> list of sorted index lists; detect_repository(root: Path) -> str; _harvest_doc_words(node, feats); _extract_wrapper(args) -> (path_str, record or None); main() -> None (no argv parameter; the __main__ guard calls main() directly).

## CLI contract
No prog override (uses the script name), RawDescriptionHelpFormatter with the module docstring as description. Positional root (nargs "?", default ".", help "directory to scan (default: .)"); -o/--output default None meaning ROOT/similarity_report.json; -w/--workers int default max(1, cpu count or 4); --min-family-count int default 5; --top-families int default 30; --top-pairs int default 30.

## Behavior & Invariants
- Discovery: os.walk pruning IGNORE_DIRS and any dot-directory, skipping dot-files and files whose stat fails or size exceeds 5 MB; paths processed in sorted order.
- Feature extraction (records aligned with paths, None for failures): utf-8 decode with errors replaced; line count is newline count plus one for nonempty text; stem features are stem words plus adjacent-word bigrams; lex features are identifier 5-gram shingles; anon features are 5-gram shingles over an anonymized token stream (Python keywords kept verbatim, long all-caps identifiers become CONST, capitalized identifiers of length over 3 become CLASS, everything else ID); opt features are long CLI options (double dash followed by a letter and letters/digits/underscore/hyphen, not preceded by a word character or hyphen); word features come from comment text in every file and from function and class docstrings in Python files, keeping lowercase alphabetic words of length 3 or more that are not stopwords; Python-only AST features: node-type 3-gram shingles, called function or method names (call), top-level imported module names (imp), defined function and class names (def); a Python file that fails to parse (SyntaxError or ValueError) keeps lexical and regex features with parse_ok False. Non-Python files get no AST-derived features.
- IDF: document frequency counts a token once per file (union across feature types); tokens with df above 300 or above 45 percent of the corpus are dropped; idf = natural log of (N+1)/(df+1) plus 0.15. Vectors sum idf times the feature weight over allowed feature types; unknown tokens contribute nothing. Cosine is 0 when either norm is 0 or the dot product is 0, iterating the smaller vector. Containment is the fraction of the smaller 5-gram set found in the larger (0 for empty sets). Name similarity is the mean of Jaccard over stem-word sets and difflib SequenceMatcher ratio over normalized stems.
- Candidate generation: an inverted index over the feature types lex, anon, imp, call, opt, def, ast, word produces all pairs sharing a token whose posting list has between 2 and 200 files; additionally pairs of files sharing any stem word (posting list capped at 200).
- Pair scoring: computes cos_all (all features, weighted), cos_api (API features), cos_purpose (purpose features), containment, and name similarity; a pair is scored only when at least one gate passes (cos_all >= 0.05, cos_api >= 0.12, cos_purpose >= 0.12, containment >= 0.30, or name_sim >= 0.72), otherwise dropped. Score formula: 0.52 times (0.55 cos_all + 0.30 containment + 0.15 cos_api) plus 0.48 times (0.50 cos_purpose + 0.25 cos_api + 0.25 name_sim), multiplied by 1.10 when name_sim >= 0.72 and by 1.15 when containment >= 0.85, capped at 1.0.
- Clustering (frontier expansion): build an undirected adjacency from pair scores at or above the 0.30 threshold; repeatedly seed with the unassigned highest-degree file and grow the group by admitting any frontier file connected to at least half the current group (minimum 1); groups larger than 2 get one conservative refinement pass keeping members whose average within-group score is at least 0.75 times the threshold (the seed is always kept, and the unrefined group wins if refinement would leave one member); members are assigned sequential group ids and each group is a sorted index list.
- Report assembly: groups with at least 2 members get id, size, representative (member with the highest summed within-group score), sorted member basenames, and avg_score (mean of within-group pair scores, missing treated as 0, over the pair count, rounded to 4), sorted by descending size then representative. Exact duplicates group records by content hash and list sets of 2 or more files with their hash and sorted basenames. Functional families index files by stem word (no stopwords, length at least 3), sorted by descending count then keyword, kept while count >= min-family-count and at most top-families, each with keyword, scripts, in_groups, and up to 8 sorted example basenames. Top pairs are the highest-scoring pairs up to top-pairs with a, b, score, cos_all, containment, cos_api, cos_purpose, name_sim (all rounded to 4) and same_group. Repository detection reads ROOT/.git/config, extracts the last path segment of the url line (optional .git suffix stripped), else "unknown/ROOTNAME".
- Report JSON (written with indent 2, ensure_ascii False, parent dirs created): schema_version, generated_at (UTC ISO timestamp at second precision), repository, root, a method section documenting goal, signals, score formula, idf rule, candidate generation, clustering, threshold, worker count, score component descriptions, and static-analysis caveats; summary counts (files_analyzed, python_files, non_python_files, groups, files_in_groups, singletons, largest_group, scored_pairs, pairs_at_or_above_threshold, near_duplicate_pairs, exact_duplicate_sets, parse_failures, total_lines); exact_duplicate_sets, functional_families, unparseable_files (sorted basenames), groups, top_pairs. Records lacking a counterpart in a candidate pair are skipped silently.
- Parallelism: ProcessPoolExecutor with max_workers = -w for extraction (chunksize 16, only when more than one file) and for scoring (chunksize 64, only when more than 100 tasks); sequential otherwise. Scoring tasks where either record is None are skipped.
- Empty root: a warning "warning: no files found under ROOT" goes to stderr and an empty-but-valid report is still written.

## Constraints
Stdlib only: argparse, ast, hashlib, json, math, os, re, sys, collections (Counter, defaultdict), concurrent.futures (ProcessPoolExecutor), datetime (timezone-aware timestamp), difflib (SequenceMatcher), pathlib. No third-party dependencies, no from __future__ import. Shebang exactly #!/data/data/com.termux/files/usr/bin/env python. All I/O is read-only except the single output JSON file; never execute or import the scanned files (AST walking only).
"""

import argparse
import ast
import hashlib
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SCHEMA_VERSION = "1.1"

IGNORE_DIRS = {
    ".git",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    ".mypy_cache",
    ".pytest_cache",
    "build",
    "dist",
    ".tox",
    ".eggs",
    ".idea",
    ".vscode",
    ".ruff_cache",
    ".cache",
}
MAX_FILE_SIZE = 5 * 1024 * 1024  # skip files > 5 MB

SIGNAL_WEIGHTS = {
    "lex": 1.0,
    "anon": 0.7,
    "ast": 0.9,
    "call": 2.0,
    "imp": 2.2,
    "opt": 3.0,
    "word": 1.1,
    "stem": 3.2,
    "def": 1.2,
}
API_FEATURES = ("call", "imp", "opt")
PURPOSE_FEATURES = ("call", "imp", "opt", "def", "word", "stem")

GROUP_THRESHOLD_PCT = 30.0  # score*100 >= 30.0
CANDIDATE_COS_ALL = 0.05
CANDIDATE_COS_API = 0.12
CANDIDATE_COS_PURPOSE = 0.12
CANDIDATE_CONTAINMENT = 0.30
FILENAME_BOOST_MIN = 0.72
NEAR_COPY_MIN = 0.85

IDF_DROP_DF_ABS = 300
IDF_DROP_DF_RATIO = 0.45
IDF_EPS = 0.15

PY_KEYWORDS = set(
    """
False None True and as assert async await break class continue def del elif
else except finally for from global if import in is lambda nonlocal not or
pass raise return try while with yield
""".split()
)

STOPWORDS = set(
    """
the a an and or of to in on at by for with from into as is are be been being
py script tool tools util utils helper helpers file files test tests main
new old get set make do run use data sh bash
""".split()
)

# ---------------------------------------------------------------------------
# Tokenizers / feature helpers
# ---------------------------------------------------------------------------

TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9]+|[^\sA-Za-z0-9_]")


def full_tokens(text):
    return TOKEN_RE.findall(text)


def k_shingles(tokens, k=5):
    n = len(tokens)
    if n < k:
        return set()
    return {" ".join(tokens[i : i + k]) for i in range(n - k + 1)}


def ident_tokens(text):
    return re.findall(r"[A-Za-z_][A-Za-z0-9_]*", text)


def stem_words(stem):
    """Split a filename stem into lowercase alphabetic words."""
    parts = re.split(r"[^A-Za-z0-9]+", stem)
    out = []
    for p in parts:
        # split camelCase
        sub = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z]|$)|[0-9]+", p)
        for w in sub:
            wl = w.lower()
            if len(wl) > 1 and wl.isalpha():
                out.append(wl)
    return out


def normalize_stem(stem):
    s = stem.lower()
    s = re.sub(r"\d+", "", s)
    s = re.sub(r"[_-]+", "_", s).strip("_")
    return s


# ---------------------------------------------------------------------------
# Feature extraction
# ---------------------------------------------------------------------------


def extract_features(path: Path):
    """Return a dict of extracted features for one file, or None on error."""
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if len(raw) > MAX_FILE_SIZE:
        return None
    try:
        text = raw.decode("utf-8", errors="replace")
    except Exception:
        return None

    is_python = path.suffix == ".py"
    content_hash = hashlib.sha256(raw).hexdigest()[:16]
    lines = text.count("\n") + (1 if text else 0)

    feats = {
        "lex": set(),
        "anon": set(),
        "ast": set(),
        "call": set(),
        "imp": set(),
        "opt": set(),
        "word": set(),
        "stem": set(),
        "def": set(),
    }

    # --- stem (all files) --------------------------------------------------
    sw = stem_words(path.stem)
    for w in sw:
        feats["stem"].add("stem:" + w)
    for a, b in zip(sw, sw[1:]):
        feats["stem"].add("stem:" + a + "_" + b)

    # --- lexical shingles (all files) -------------------------------------
    toks = ident_tokens(text)
    for tok in k_shingles(toks, 5):
        feats["lex"].add("lex:" + tok)

    # --- anonymized shingles (all files) ----------------------------------
    anon = []
    for t in toks:
        if t in PY_KEYWORDS:
            anon.append(t)
        elif t.isupper() and len(t) > 1:
            anon.append("CONST")
        elif t[0].isupper() and len(t) > 3:
            anon.append("CLASS")
        else:
            anon.append("ID")
    for tok in k_shingles(anon, 5):
        feats["anon"].add("anon:" + tok)

    # --- CLI flags via regex (all files) ----------------------------------
    for m in re.finditer(r"(?<![\w-])--[A-Za-z][A-Za-z0-9_-]*", text):
        feats["opt"].add("opt:" + m.group(0))

    # --- comment / doc words (all files) ----------------------------------
    for m in re.finditer(r"#\s*(.+)", text):
        for w in re.findall(r"[a-zA-Z]{3,}", m.group(1).lower()):
            if w not in STOPWORDS:
                feats["word"].add("word:" + w)

    # --- Python AST features ----------------------------------------------
    parse_ok = True
    if is_python:
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            parse_ok = False
            tree = None
        if tree is not None:
            node_types = [type(n).__name__ for n in ast.walk(tree)]
            for sh in k_shingles(node_types, 3):
                feats["ast"].add("ast:" + sh)

            for n in ast.walk(tree):
                if isinstance(n, ast.Call):
                    f = n.func
                    if isinstance(f, ast.Name):
                        feats["call"].add("call:" + f.id)
                    elif isinstance(f, ast.Attribute):
                        feats["call"].add("call:" + f.attr)
                elif isinstance(n, ast.Import):
                    for a in n.names:
                        feats["imp"].add("imp:" + a.name.split(".")[0])
                elif isinstance(n, ast.ImportFrom):
                    if n.module:
                        feats["imp"].add("imp:" + n.module.split(".")[0])
                elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    feats["def"].add("def:" + n.name)
                    _harvest_doc_words(n, feats)
                elif isinstance(n, ast.ClassDef):
                    feats["def"].add("def:" + n.name)
                    _harvest_doc_words(n, feats)

    # --- containment shingles (all files) ---------------------------------
    shingles = k_shingles(full_tokens(text), 5)

    return {
        "features": feats,
        "shingles": shingles,
        "stem": path.stem,
        "stem_norm": normalize_stem(path.stem),
        "stem_words": sw,
        "lines": lines,
        "parse_ok": parse_ok,
        "is_python": is_python,
        "hash": content_hash,
    }


def _harvest_doc_words(node, feats):
    if not node.body:
        return
    first = node.body[0]
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
        for w in re.findall(r"[a-zA-Z]{3,}", first.value.value.lower()):
            if w not in STOPWORDS:
                feats["word"].add("word:" + w)


def _extract_wrapper(args):
    (path_str,) = args
    try:
        return (path_str, extract_features(Path(path_str)))
    except Exception:
        return (path_str, None)


# ---------------------------------------------------------------------------
# File discovery
# ---------------------------------------------------------------------------


def scan_files(root: Path):
    for entry in os.walk(root):
        dirpath, dirnames, filenames = entry
        dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS and not d.startswith(".")]
        for fn in filenames:
            if fn.startswith("."):
                continue
            p = Path(dirpath) / fn
            try:
                if p.stat().st_size > MAX_FILE_SIZE:
                    continue
            except OSError:
                continue
            yield p


# ---------------------------------------------------------------------------
# IDF + vectorization
# ---------------------------------------------------------------------------


def build_idf(feature_dicts):
    df = Counter()
    for fd in feature_dicts:
        seen = set()
        for tokens in fd.values():
            seen.update(tokens)
        for tok in seen:
            df[tok] += 1
    n = len(feature_dicts)
    idf = {}
    for tok, d in df.items():
        if d > IDF_DROP_DF_ABS or d > IDF_DROP_DF_RATIO * n:
            continue
        idf[tok] = math.log((n + 1) / (d + 1)) + IDF_EPS
    return idf


def build_vector(features, idf, allowed_types=None, weights=None):
    vec = {}
    for ft, tokens in features.items():
        if allowed_types is not None and ft not in allowed_types:
            continue
        w = weights.get(ft, 1.0) if weights else 1.0
        for tok in tokens:
            v = idf.get(tok)
            if v is None:
                continue
            vec[tok] = vec.get(tok, 0.0) + v * w
    return vec


def vector_norm(v):
    return math.sqrt(sum(x * x for x in v.values()))


def cosine(v1, n1, v2, n2):
    if n1 == 0.0 or n2 == 0.0:
        return 0.0
    if len(v1) > len(v2):
        v1, v2 = v2, v1
    dot = 0.0
    for k, val in v1.items():
        o = v2.get(k)
        if o is not None:
            dot += val * o
    if dot == 0.0:
        return 0.0
    return dot / (n1 * n2)


def containment(sh_a, sh_b):
    if not sh_a or not sh_b:
        return 0.0
    small = sh_a if len(sh_a) <= len(sh_b) else sh_b
    big = sh_b if small is sh_a else sh_a
    inter = sum(1 for x in small if x in big)
    return inter / len(small)


def name_similarity(rec_a, rec_b):
    wa, wb = set(rec_a["stem_words"]), set(rec_b["stem_words"])
    if wa and wb:
        jac = len(wa & wb) / len(wa | wb)
    else:
        jac = 0.0
    seq = SequenceMatcher(None, rec_a["stem_norm"], rec_b["stem_norm"]).ratio()
    return 0.5 * jac + 0.5 * seq


def compute_score(cos_all, con, cos_api, cos_purpose, name_sim):
    base = 0.52 * (0.55 * cos_all + 0.30 * con + 0.15 * cos_api) + 0.48 * (
        0.50 * cos_purpose + 0.25 * cos_api + 0.25 * name_sim
    )
    if name_sim >= FILENAME_BOOST_MIN:
        base *= 1.10
    if con >= NEAR_COPY_MIN:
        base *= 1.15
    return min(1.0, base)


# ---------------------------------------------------------------------------
# Candidate generation (inverted index)
# ---------------------------------------------------------------------------


def generate_candidates(records):
    """Return set of (i,j) i<j that share at least one significant feature."""
    pairs = set()
    sig_types = ("lex", "anon", "imp", "call", "opt", "def", "ast", "word")
    for ft in sig_types:
        inv = defaultdict(list)
        for i, rec in enumerate(records):
            if rec is None:
                continue
            for tok in rec["features"].get(ft, ()):
                inv[tok].append(i)
        for tok, idxs in inv.items():
            if len(idxs) < 2 or len(idxs) > 200:
                continue
            for a in range(len(idxs)):
                ia = idxs[a]
                for b in range(a + 1, len(idxs)):
                    ib = idxs[b]
                    pairs.add((ia, ib) if ia < ib else (ib, ia))

    # filename-variant candidates
    by_word = defaultdict(set)
    for i, rec in enumerate(records):
        if rec is None:
            continue
        for w in rec["stem_words"]:
            by_word[w].add(i)
    for w, idxs in by_word.items():
        if len(idxs) > 200:
            continue
        idxs = sorted(idxs)
        for a in range(len(idxs)):
            for b in range(a + 1, len(idxs)):
                pairs.add((idxs[a], idxs[b]))
    return pairs


# ---------------------------------------------------------------------------
# Pair scoring
# ---------------------------------------------------------------------------


def _score_pair(args):
    i, j, ra, rb, idf = args
    v_all_a = build_vector(ra["features"], idf, weights=SIGNAL_WEIGHTS)
    v_all_b = build_vector(rb["features"], idf, weights=SIGNAL_WEIGHTS)
    ca = cosine(v_all_a, vector_norm(v_all_a), v_all_b, vector_norm(v_all_b))
    if ca < CANDIDATE_COS_ALL and ca > 0.0:
        # could still pass other filters, so continue
        pass

    v_api_a = build_vector(ra["features"], idf, API_FEATURES, SIGNAL_WEIGHTS)
    v_api_b = build_vector(rb["features"], idf, API_FEATURES, SIGNAL_WEIGHTS)
    cpi = cosine(v_api_a, vector_norm(v_api_a), v_api_b, vector_norm(v_api_b))

    v_pur_a = build_vector(ra["features"], idf, PURPOSE_FEATURES, SIGNAL_WEIGHTS)
    v_pur_b = build_vector(rb["features"], idf, PURPOSE_FEATURES, SIGNAL_WEIGHTS)
    cpu = cosine(v_pur_a, vector_norm(v_pur_a), v_pur_b, vector_norm(v_pur_b))

    con = containment(ra["shingles"], rb["shingles"])
    nsim = name_similarity(ra, rb)

    passes = (
        ca >= CANDIDATE_COS_ALL
        or cpi >= CANDIDATE_COS_API
        or cpu >= CANDIDATE_COS_PURPOSE
        or con >= CANDIDATE_CONTAINMENT
        or nsim >= FILENAME_BOOST_MIN
    )
    if not passes:
        return None

    score = compute_score(ca, con, cpi, cpu, nsim)
    return (
        i,
        j,
        {
            "score": score,
            "cos_all": ca,
            "containment": con,
            "cos_api": cpi,
            "cos_purpose": cpu,
            "name_sim": nsim,
        },
    )


# ---------------------------------------------------------------------------
# Clustering (frontier expansion + refinement)
# ---------------------------------------------------------------------------


def cluster_frontier(n, pair_scores, threshold):
    adj = defaultdict(dict)
    for (i, j), sc in pair_scores.items():
        if sc >= threshold:
            adj[i][j] = sc
            adj[j][i] = sc

    assignment = [None] * n
    groups = []

    while True:
        remaining = [i for i in range(n) if assignment[i] is None and adj[i]]
        if not remaining:
            break
        seed = max(remaining, key=lambda i: len(adj[i]))
        if len(adj[seed]) == 0:
            break

        group = {seed}
        frontier = set(adj[seed].keys()) - group

        while frontier:
            pick = None
            for f in frontier:
                if assignment[f] is not None:
                    continue
                # cohesion: connected to at least half the group
                hits = sum(1 for m in group if f in adj[m] and adj[m][f] >= threshold)
                if hits >= max(1, len(group) // 2):
                    pick = f
                    break
            if pick is None:
                break
            group.add(pick)
            frontier |= set(adj[pick].keys())
            frontier -= group

        # conservative refinement: drop members with low avg cohesion
        if len(group) > 2:
            refine = set()
            for m in group:
                scores = [adj[m].get(o, 0.0) for o in group if o != m]
                if scores and sum(scores) / len(scores) >= threshold * 0.75:
                    refine.add(m)
                else:
                    # keep the seed; group may shrink
                    if m == seed:
                        refine.add(m)
            group = refine if len(refine) > 1 else group

        gid = len(groups)
        for m in group:
            assignment[m] = gid
        groups.append(sorted(group))

    return groups, assignment


# ---------------------------------------------------------------------------
# Functional families
# ---------------------------------------------------------------------------


def build_families(records, assignment, min_count=5, top_k=30):
    keyword_files = defaultdict(list)
    for i, rec in enumerate(records):
        if rec is None:
            continue
        for w in set(rec["stem_words"]):
            if w in STOPWORDS or len(w) < 3:
                continue
            keyword_files[w].append(i)

    families = []
    for kw, idxs in sorted(keyword_files.items(), key=lambda x: (-len(x[1]), x[0])):
        if len(idxs) < min_count:
            break
        if len(families) >= top_k:
            break
        in_groups = sum(1 for i in idxs if assignment[i] is not None)
        examples = sorted(records[i]["_basename"] for i in idxs)[:8]
        families.append({
            "keyword": kw,
            "scripts": len(idxs),
            "in_groups": in_groups,
            "examples": examples,
        })
    return families


# ---------------------------------------------------------------------------
# Exact duplicate sets
# ---------------------------------------------------------------------------


def find_exact_duplicates(records):
    by_hash = defaultdict(list)
    for i, rec in enumerate(records):
        if rec is None:
            continue
        by_hash[rec["hash"]].append(i)
    return [sorted(idxs) for idxs in by_hash.values() if len(idxs) > 1]


# ---------------------------------------------------------------------------
# Repository detection
# ---------------------------------------------------------------------------


def detect_repository(root: Path):
    cfg = root / ".git" / "config"
    if cfg.exists():
        try:
            content = cfg.read_text(errors="ignore")
            m = re.search(r"url\s*=\s*(.+)", content)
            if m:
                url = m.group(1).strip()
                m2 = re.search(r"[:/]([^/:]+/[^/:]+?)(?:\.git)?$", url)
                if m2:
                    return m2.group(1)
        except Exception:
            pass
    return f"unknown/{root.name}"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root", nargs="?", default=".", help="directory to scan (default: .)")
    ap.add_argument("-o", "--output", default=None, help="output JSON path (default: <ROOT>/similarity_report.json)")
    ap.add_argument(
        "-w",
        "--workers",
        type=int,
        default=max(1, (os.cpu_count() or 4)),
        help="worker processes for feature extraction",
    )
    ap.add_argument("--min-family-count", type=int, default=5)
    ap.add_argument("--top-families", type=int, default=30)
    ap.add_argument("--top-pairs", type=int, default=30)
    args = ap.parse_args()

    root = Path(args.root).resolve()
    output = Path(args.output) if args.output else root / "similarity_report.json"

    if not root.is_dir():
        print(f"error: {root} is not a directory", file=sys.stderr)
        sys.exit(2)

    # --- scan + extract ---------------------------------------------------
    paths = sorted(scan_files(root))
    if not paths:
        print(f"warning: no files found under {root}", file=sys.stderr)

    work = [(str(p),) for p in paths]
    records = []
    if args.workers > 1 and len(work) > 1:
        with ProcessPoolExecutor(max_workers=args.workers) as ex:
            for path_str, rec in ex.map(_extract_wrapper, work, chunksize=16):
                records.append(rec)
    else:
        for w in work:
            _, rec = _extract_wrapper(w)
            records.append(rec)

    # annotate basenames (used by families + pairs)
    for p, rec in zip(paths, records):
        if rec is not None:
            rec["_basename"] = p.name

    # --- summary counters -------------------------------------------------
    total_files = len(records)
    python_files = sum(1 for r in records if r and r["is_python"])
    non_python_files = total_files - python_files
    parse_failures = sum(1 for r in records if r and r["is_python"] and not r["parse_ok"])
    total_lines = sum(r["lines"] for r in records if r)
    unparseable = [paths[i].name for i, r in enumerate(records) if r and r["is_python"] and not r["parse_ok"]]

    # --- IDF --------------------------------------------------------------
    feature_dicts = [r["features"] for r in records if r]
    idf = build_idf(feature_dicts)

    # --- candidate pairs + scoring ---------------------------------------
    candidates = generate_candidates(records)
    scoring_tasks = []
    for i, j in candidates:
        ra, rb = records[i], records[j]
        if ra is None or rb is None:
            continue
        scoring_tasks.append((i, j, ra, rb, idf))

    pair_results = []
    if args.workers > 1 and len(scoring_tasks) > 100:
        with ProcessPoolExecutor(max_workers=args.workers) as ex:
            for res in ex.map(_score_pair, scoring_tasks, chunksize=64):
                if res is not None:
                    pair_results.append(res)
    else:
        for t in scoring_tasks:
            res = _score_pair(t)
            if res is not None:
                pair_results.append(res)

    scored_pairs = len(pair_results)
    pair_score_map = {}
    for i, j, c in pair_results:
        pair_score_map[(i, j)] = c["score"]
        pair_score_map[(j, i)] = c["score"]

    pairs_at_or_above = sum(1 for _, _, c in pair_results if c["score"] * 100 >= GROUP_THRESHOLD_PCT)
    near_dup_pairs = sum(1 for _, _, c in pair_results if c["containment"] >= NEAR_COPY_MIN)

    # --- clustering -------------------------------------------------------
    groups, assignment = cluster_frontier(len(records), pair_score_map, GROUP_THRESHOLD_PCT / 100.0)

    # --- exact duplicates -------------------------------------------------
    dup_sets = find_exact_duplicates(records)
    exact_dup_sets_payload = [
        {
            "hash": records[s[0]]["hash"],
            "files": sorted(records[i]["_basename"] for i in s),
        }
        for s in dup_sets
    ]

    # --- group payload ----------------------------------------------------
    groups_payload = []
    for gid, members in enumerate(groups):
        if len(members) < 2:
            continue
        rep = members[0]
        # representative = highest-degree member
        member_pairs = [(m, sum(pair_score_map.get((m, o), 0.0) for o in members if o != m)) for m in members]
        rep = max(member_pairs, key=lambda x: x[1])[0]
        groups_payload.append({
            "id": gid,
            "size": len(members),
            "representative": records[rep]["_basename"],
            "members": sorted(records[m]["_basename"] for m in members),
            "avg_score": round(
                sum(pair_score_map.get((a, b), 0.0) for i, a in enumerate(members) for b in members[i + 1 :])
                / max(1, len(members) * (len(members) - 1) // 2),
                4,
            ),
        })
    groups_payload.sort(key=lambda g: (-g["size"], g["representative"]))

    files_in_groups = sum(1 for a in assignment if a is not None)
    largest_group = max((len(g["members"]) for g in groups_payload), default=0)
    singletons = total_files - files_in_groups

    # --- families ---------------------------------------------------------
    families = build_families(records, assignment, min_count=args.min_family_count, top_k=args.top_families)

    # --- top pairs --------------------------------------------------------
    sorted_pairs = sorted(pair_results, key=lambda x: -x[2]["score"])
    top_pairs_payload = []
    for i, j, c in sorted_pairs[: args.top_pairs]:
        same_group = assignment[i] is not None and assignment[i] == assignment[j]
        top_pairs_payload.append({
            "a": records[i]["_basename"],
            "b": records[j]["_basename"],
            "score": round(c["score"], 4),
            "cos_all": round(c["cos_all"], 4),
            "containment": round(c["containment"], 4),
            "cos_api": round(c["cos_api"], 4),
            "cos_purpose": round(c["cos_purpose"], 4),
            "name_sim": round(c["name_sim"], 4),
            "same_group": same_group,
        })

    # --- assemble ---------------------------------------------------------
    report = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "repository": detect_repository(root),
        "root": str(root),
        "method": {
            "goal": "group files that do nearly the same job",
            "signals": SIGNAL_WEIGHTS,
            "score_formula": (
                "0.52*(0.55*cos_all + 0.30*containment + 0.15*cos_api) "
                "+ 0.48*(0.50*cos_purpose + 0.25*cos_api + 0.25*name_sim); "
                "plus a filename-variant boost (name_sim >= 0.72) and a "
                "near-literal-copy boost (containment >= 0.85)"
            ),
            "idf": (
                f"log((N+1)/(df+1)) + {IDF_EPS}; features with "
                f"df > {IDF_DROP_DF_ABS} or df > {int(IDF_DROP_DF_RATIO * 100)}% of N "
                "are dropped"
            ),
            "candidate_generation": [
                "cos_all >= 0.05",
                "cos_api >= 0.12",
                "cos_purpose >= 0.12",
                "normalised filename variants (corpus-segmented words + prefixes)",
                "approx. token containment >= 0.30",
            ],
            "clustering": (
                "frontier expansion from the densest file (a group may grow "
                "through any member) with a cohesion test and one conservative "
                "refinement pass"
            ),
            "group_threshold": GROUP_THRESHOLD_PCT,
            "workers": args.workers,
            "score_components": {
                "cos_all": "IDF cosine over lexical/structural/semantic features",
                "containment": "5-gram token overlap / smaller file",
                "cos_api": "cosine over imports, called APIs and CLI flags",
                "cos_purpose": (
                    "cosine over imports, calls, CLI flags, defined "
                    "names, doc/comment words and filename words "
                    "(no code shingles)"
                ),
                "name_sim": "similarity of normalised, corpus-segmented filename stems",
            },
            "caveats": [
                "Static analysis only: no file was executed.",
                "Non-Python files use lexical, filename, and vocabulary features only (no AST).",
                "Python files that fail to parse on Python 3.11 use lexical features only.",
                "Similarity measures implementation/purpose overlap, not proven equivalence.",
            ],
        },
        "summary": {
            "files_analyzed": total_files,
            "python_files": python_files,
            "non_python_files": non_python_files,
            "groups": len(groups_payload),
            "files_in_groups": files_in_groups,
            "singletons": singletons,
            "largest_group": largest_group,
            "scored_pairs": scored_pairs,
            "pairs_at_or_above_threshold": pairs_at_or_above,
            "near_duplicate_pairs": near_dup_pairs,
            "exact_duplicate_sets": len(exact_dup_sets_payload),
            "parse_failures": parse_failures,
            "total_lines": total_lines,
        },
        "exact_duplicate_sets": exact_dup_sets_payload,
        "functional_families": families,
        "unparseable_files": sorted(unparseable),
        "groups": groups_payload,
        "top_pairs": top_pairs_payload,
    }

    output.parent.mkdir(parents=True, exist_ok=True)
    with open(output, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    print(f"wrote {output}")
    print(f"  files={total_files} python={python_files} non_python={non_python_files}")
    print(f"  groups={len(groups_payload)} in_groups={files_in_groups} singletons={singletons}")
    print(
        f"  scored_pairs={scored_pairs} above_threshold={pairs_at_or_above} "
        f"near_dup={near_dup_pairs} exact_dup_sets={len(exact_dup_sets_payload)}"
    )


if __name__ == "__main__":
    main()
