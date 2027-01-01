#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement an ssdeep similarity tool that hashes every file in the working directory, writes all similar pairs to simz.json sorted by score, and optionally clusters the pairs into group001, group002, ... subdirectories.

## Goal
From the current working directory: compute ssdeep fuzzy hashes of all files (via dh.get_files), compare every pair, record pairs whose similarity score meets the threshold into simz.json in descending score order, and with -g move each connected cluster of similar files into a groupNNN subdirectory. Helper names are minified single letters and must be kept.

## Interface
- X(h: Path, M: int = 1) -> Optional[str]: ssdeep hash of the file bytes; None when the size is below M. FileNotFoundError prints "Error: File not found at {h}", OSError prints "OS error accessing {h}: {c}", anything else prints "An unexpected error occurred for {h}: {c}"; all return None.
- Z(ag: Iterable[Any], ai: int = 70) -> list: hash each path, skipping failures; for each pair call ssdeep.compare and, when the score is at least ai, append {"file1", "file2" (each relative to cwd), "similarity_score"}; comparison failures print "Error comparing hashes for {u} and {v}: {c}" or an unexpected-error variant; the result is sorted by similarity_score descending (operator.itemgetter).
- ah(s, J: Path | str = "simz.json") -> None: dump JSON with indent=2 and ensure_ascii=False; failure prints "Error saving data to JSON file '{J}': {c}".
- U(name: str) -> str: when the stem ends with "_1", drop that two-character suffix (foo_1.py becomes foo.py); otherwise unchanged.
- V(k, l) -> bool: True when U(k) == l or U(l) == k, treating X.py and X_1.py as the same entity.
- group_similar(ae: str = "simz.json") -> None: missing file prints "{path} not found"; read errors print "Error reading {path}: {c}". Collect all names from the pair records, run union-find with path compression, unioning only pairs where V holds; clusters with more than one member (members sorted, clusters sorted) map to cwd/group001, group002, ... created with mkdir(exist_ok=True); each file is renamed into its group, printing "[move] {name} -> groupNNN/", or "[skip] {name}: not found in {cwd}" / "[skip] {name}: already exists at {target}". Final line prints a newline then "Done. Created N group(s).".
- af() -> None: entry point under the main guard.

## CLI contract
argparse: -g/--group-similar (store_true): move similar files into group001, group002, ... subdirs based on simz.json. Flow: the score threshold constant is 0, so every successfully compared pair is recorded; when get_files(cwd) is empty print "No files found matching the criteria in the specified directory.", otherwise compute Z over it and save to simz.json, or print a newline then "No files found with similarity >= 0%." when no pairs were found. With -g, run group_similar("simz.json").

## Constraints
; from __future__ import annotations. Stdlib: argparse, collections (defaultdict), json, operator, pathlib, typing (Any, Iterable, Optional, TextIO, TYPE_CHECKING). Third-party exactly: dh (get_files(root) returning the collection of file paths to hash), ssdeep (hash(bytes) -> str, compare(a, b) -> int 0 to 100, ssdeep.error exception; imported inside the functions that use them).
"""

from __future__ import annotations
import argparse
from collections import defaultdict
import json
import operator
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable, Optional, TextIO

from dh import get_files


def X(h: Path, M: int = 1) -> Optional[str]:

    import ssdeep

    try:
        if h.stat().st_size < M:
            return None
        with h.open("rb") as d:
            s = d.read()
            if len(s) < M:
                return None
            return ssdeep.hash(s)
    except FileNotFoundError:
        print(f"Error: File not found at {h}")
        return None
    except OSError as c:
        print(f"OS error accessing {h}: {c}")
        return None
    except Exception as c:
        print(f"An unexpected error occurred for {h}: {c}")
        return None


def Z(ag: Iterable[Any], ai: int = 70):

    import ssdeep

    t = {}
    for h in ag:
        I = X(h)
        if I:
            t[str(h)] = I
    D = []
    cwd = Path.cwd()
    w = list(t.keys())
    for L in range(len(w)):
        for ad in range(L + 1, len(w)):
            u = w[L]
            v = w[ad]
            aa = t[u]
            ab = t[v]
            try:
                R = ssdeep.compare(aa, ab)
                if ai <= R:
                    D.append({
                        "file1": str(Path(u).relative_to(cwd)),
                        "file2": str(Path(v).relative_to(cwd)),
                        "similarity_score": R,
                    })
            except ssdeep.error as c:
                print(f"Error comparing hashes for {u} and {v}: {c}")
            except Exception as c:
                print(f"An unexpected error occurred during comparison for {u} and {v}: {c}")
    D.sort(key=operator.itemgetter("similarity_score"), reverse=True)
    return D


def ah(s: TextIO, J: Path | str = "simz.json") -> None:

    try:
        with Path(J).open("w", encoding="utf-8") as d:
            json.dump(s, d, indent=2, ensure_ascii=False)
    except Exception as c:
        print(f"Error saving data to JSON file '{J}': {c}")


def U(name: str) -> str:

    C = Path(name)
    if C.stem.endswith("_1"):
        return C.stem[:-2] + C.suffix
    return name


def V(k: Any, l: Any) -> bool:
    return U(k) == l or U(l) == k


def group_similar(ae: str = "simz.json") -> None:

    cwd = Path.cwd()
    y = cwd / ae
    if not y.exists():
        print(f"{y} not found")
        return
    try:
        Q = json.loads(y.read_text(encoding="utf-8"))
    except Exception as c:
        print(f"Error reading {y}: {c}")
        return
    m = set()
    for q in Q:
        m.add(q["file1"])
        m.add(q["file2"])
    o = {d: d for d in m}

    def B(r: int) -> int:
        n = r
        while o[n] != n:
            n = o[n]
        while o[r] != n:
            o[r], r = (n, o[r])
        return n

    def aj(k: Any, l: Any) -> None:
        O, P = (B(k), B(l))
        if O != P:
            o[O] = P

    for q in Q:
        k, l = (q["file1"], q["file2"])
        if V(k, l):
            aj(k, l)
    H = defaultdict(list)
    for d in m:
        H[B(d)].append(d)
    z = [sorted(K) for K in H.values() if len(K) > 1]
    z.sort()
    for ac, Y in enumerate(z, start=1):
        E = cwd / f"group{ac:03d}"
        E.mkdir(exist_ok=True)
        for name in Y:
            T = cwd / name
            A = E / name
            if not T.exists():
                print(f"[skip] {name}: not found in {cwd}")
                continue
            if A.exists():
                print(f"[skip] {name}: already exists at {A}")
                continue
            T.rename(A)
            print(f"[move] {name} -> {E.name}/")
    print(f"\nDone. Created {len(z)} group(s).")


def af() -> None:

    N = argparse.ArgumentParser()
    N.add_argument(
        "-g",
        "--group-similar",
        action="store_true",
        help="Move similar files into group001, group002, ... subdirs based on simz.json",
    )
    W = N.parse_args()
    cwd = Path.cwd()
    F = 0
    G = "simz.json"
    m = get_files(cwd)
    if not m:
        print("No files found matching the criteria in the specified directory.")
    else:
        S = Z(m, F)
        if S:
            ah(S, G)
        else:
            print(f"\nNo files found with similarity >= {F}%.")
    if W.group_similar:
        group_similar(G)


if __name__ == "__main__":
    af()
