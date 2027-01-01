#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a read-only similarity scanner over the root-level Python files of the current directory that reports exact byte duplicates, structural twins and the most shingle-similar pairs, and dumps the raw data as JSON.

## Goal
A diagnostic helper run as python similarity_scan.py in a flat repo root: tokenize every *.py file at the root (no recursion), compare normalized token streams, and print a ranked similarity report. Raw results are written to the home directory as similarity_raw.json.

## Interface
main() only; no arguments, no argparse. Constants are local to main: ROOT = resolved current directory, SHINGLE = 6, MIN_SHARED_SHINGLES = 12. Entry: the main guard calls main() directly (it returns None; exit status 0).

## Behavior & Invariants
- Tokenization per file, in sorted name order: read bytes, SHA256 of the raw bytes for duplicate detection, decode UTF-8 replacing errors, tokenize with tokenize.generate_tokens; drop COMMENT, NL, NEWLINE, INDENT, DEDENT, ENCODING and ENDMARKER tokens; replace STRING with STR and NUMBER with NUM, keep every other token verbatim. Files that fail are counted as errors, each reported with an ERR line; a summary line reports the tokenized and error counts.
- Exact byte duplicates: group by SHA256; print each group of more than one file under the header EXACT_BYTE_DUPLICATES (names comma-space separated, sorted).
- Structural twins: the same grouping but hashing the space-joined normalized token stream; printed under STRUCTURAL_TWINS.
- Shingles: sets of hashes of 6 consecutive tokens; streams shorter than 6 tokens contribute one shingle of the whole stream (an empty set when there are no tokens). An inverted index maps shingle to files; shingles occurring in more than 40 files are excluded from pair counting. Candidate pairs share at least 12 shingles; for each pair compute Jaccard = intersection over union and containment = intersection over the smaller set (0.0 when a denominator is zero); pairs are sorted by descending Jaccard then descending containment; the header line is TOP_PAIRS jaccard containment a b shared; the top 40 pairs print with three decimals.
- JSON dump (indent 2) to Path.home() / similarity_raw.json with keys exact_byte_duplicates (list of name lists), structural_twins (same shape), pairs (objects with jaccard and containment rounded to 4 decimals plus a, b, shared), token_counts (name to token count) and errors; followed by the printed line "wrote arena/similarity_raw.json".
- The tool never modifies the scanned files.

## Known Issues
The final message names arena/similarity_raw.json although the file is written to the home directory; the fixed implementation should print the actual output path.

## Constraints
Shebang line: #!/data/data/com.termux/files/usr/bin/env python. Must include from __future__ import annotations. Stdlib only: collections, hashlib, io, json, pathlib, re, sys, tokenize, typing. Shingle hashing uses the builtin hash of token tuples, which is stable only within one process run; that is acceptable because everything happens in a single run.
"""

from __future__ import annotations
import collections
import hashlib
import io
import json
from pathlib import Path
import re
import sys
import tokenize
from typing import TYPE_CHECKING, Any


def main():

    ROOT = Path.cwd().resolve()
    SHINGLE: int = 6
    MIN_SHARED_SHINGLES: int = 12

    tokenized: dict[str, list[str]] = {}
    contents: dict[str, str] = {}
    errors: list[str] = []

    for f in sorted(ROOT.glob("*.py")):
        name = f.name
        try:
            raw = f.read_bytes()
            contents[name] = hashlib.sha256(raw).hexdigest()
            toks: list[str] = []
            for tok in tokenize.generate_tokens(io.StringIO(raw.decode("utf-8", errors="replace")).readline):
                ttype, tstr = tok.type, tok.string
                if ttype in (
                    tokenize.COMMENT,
                    tokenize.NL,
                    tokenize.NEWLINE,
                    tokenize.INDENT,
                    tokenize.DEDENT,
                    tokenize.ENCODING,
                    tokenize.ENDMARKER,
                ):
                    continue
                if ttype == tokenize.STRING:
                    toks.append("STR")
                elif ttype == tokenize.NUMBER:
                    toks.append("NUM")
                else:
                    toks.append(tstr)
            tokenized[name] = toks
        except Exception as e:  # noqa: BLE001 - report and continue
            errors.append(f"{name}: {e}")

    print(f"files tokenized: {len(tokenized)}  errors: {len(errors)}")
    for e in errors:
        print("ERR", e)

    # exact byte duplicates
    by_hash: dict[str, list[str]] = collections.defaultdict(list)
    for name, h in contents.items():
        by_hash[h].append(name)
    exact_dupes: dict[Any, list[Any]] = {h: sorted(v) for h, v in by_hash.items() if len(v) > 1}

    # structural twins (identical normalized token stream)
    by_tok: dict[str, list[str]] = collections.defaultdict(list)
    for name, toks in tokenized.items():
        by_tok[hashlib.sha256(" ".join(toks).encode()).hexdigest()].append(name)
    struct_twins: dict[Any, list[Any]] = {h: sorted(v) for h, v in by_tok.items() if len(v) > 1}

    # shingle sets
    shingle_sets: dict[str, set[int]] = {}
    for name, toks in tokenized.items():
        if len(toks) < SHINGLE:
            shingle_sets[name] = {hash(tuple(toks))} if toks else set()
        else:
            shingle_sets[name] = {hash(tuple(toks[i : i + SHINGLE])) for i in range(len(toks) - SHINGLE + 1)}

    inv: dict[int, list[str]] = collections.defaultdict(list)
    for name, sh in shingle_sets.items():
        for s in sh:
            inv[s].append(name)

    pair_hits: collections.Counter[tuple[str, str]] = collections.Counter()
    for s, names in inv.items():
        if (
            len(names) > 40
        ):  # pathologically common shingle (e.g. tiny files); still fine to count, but skip to save memory
            continue
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                key = (names[i], names[j]) if names[i] < names[j] else (names[j], names[i])
                pair_hits[key] += 1

    pairs: list[Any] = []
    for (a, b), shared in pair_hits.items():
        if shared < MIN_SHARED_SHINGLES:
            continue
        A, B = shingle_sets[a], shingle_sets[b]
        inter = len(A & B)
        union = len(A | B)
        jaccard = inter / union if union else 0.0
        containment = inter / min(len(A), len(B)) if min(len(A), len(B)) else 0.0
        pairs.append((jaccard, containment, a, b, inter))

    pairs.sort(key=lambda p: (-p[0], -p[1]))
    print(f"candidate pairs: {len(pairs)}")
    print("EXACT_BYTE_DUPLICATES")
    for h, names in exact_dupes.items():
        print(" ", ", ".join(names))
    print("STRUCTURAL_TWINS")
    for h, names in struct_twins.items():
        print(" ", ", ".join(names))
    print("TOP_PAIRS jaccard containment a b shared")
    for jaccard, containment, a, b, inter in pairs[:40]:
        print(f"{jaccard:.3f} {containment:.3f} {a} {b} {inter}")

    with open(Path.home() / "similarity_raw.json", "w", encoding="utf-8") as fh:
        json.dump(
            {
                "exact_byte_duplicates": list(exact_dupes.values()),
                "structural_twins": list(struct_twins.values()),
                "pairs": [
                    {"jaccard": round(j, 4), "containment": round(c, 4), "a": a, "b": b, "shared": s}
                    for j, c, a, b, s in pairs
                ],
                "token_counts": {n: len(t) for n, t in tokenized.items()},
                "errors": errors,
            },
            fh,
            indent=2,
        )
    print("wrote arena/similarity_raw.json")


if __name__ == "__main__":
    main()
