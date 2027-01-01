#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a similarity analyzer that hashes the top-level definitions of every Python file in the current directory and reports, as JSON, which functions, classes, and constants are shared between each pair of files.

## Goal

Parse all Python files below the current directory in parallel, extract their top-level functions, classes, and UPPER_CASE constants as content hashes, compare every unordered pair of files, and print a JSON report sorted by descending similarity. Duplicate or copy-pasted code across files in one directory is thereby exposed. Termux/Android CLI; importable.

## Interface

- hash_node(node: ast.AST) -> str: canonical content hash of an AST node. Serialize with ast.unparse, falling back to ast.dump when unparse is unavailable, and return the SHA-256 hex digest of the UTF-8 encoding. Formatting and comments therefore never affect a hash; code semantics do.
- extract_definitions(path: Path) -> dict[str, Any] | None: read the file as UTF-8 and parse it. Read/parse failures (OSError, UnicodeDecodeError, SyntaxError) return {"file": str(path), "error": str(exception)} instead of raising. On success walk ONLY the top-level module body: function definitions (sync and async) recorded as functions[name] = hash of the whole def node; class definitions recorded as classes[name] = hash; plain assignments whose target is a Name with an all-uppercase identifier recorded as constants[id] = hash of the assignment node; annotated assignments with the same target shape likewise. The result dict carries keys "file" (str path), "functions", "classes", "constants" (each a name-to-hash dict). Note: the None arm of the declared return is never produced; failures use the error dict.
- compare_pair(pair: tuple[dict[str, Any], dict[str, Any]]) -> dict[str, Any]: for two extraction results, a definition is shared when the same name exists in both files with an identical hash. Produces a dict with keys: "file_a", "file_b" (paths), "shared_functions", "shared_classes", "shared_constants" (sorted name lists), "shared_count" (sum of the three), and "similarity" = shared_count divided by (total definitions in a + total in b - shared_count), 0.0 when that union is zero, rounded to 4 decimal places.
- main() -> None: import multiprocessing in-function. Collect the Python files below the current directory via dh.get_pyfiles, sorted; fewer than two files prints a JSON object {"error": "Need at least 2 .py files in the current directory.", "found": [paths as strings]} (indent=2) and returns. In a multiprocessing Pool of 8 processes: extract definitions for every file with apply_async, splitting results into valid entries and entries carrying "error"; form all unordered pairs of valid files and compute compare_pair for each with apply_async. Sort comparisons by similarity descending and print one JSON report (indent=2) with keys: "scanned_directory" (cwd as string), "total_files", "parsed_files" (valid count), "parse_errors" (list of error dicts), "total_comparisons", and "results" (the sorted comparisons). Entry point: raise SystemExit(main()) under the main guard.

## Behavior & Invariants

- Similarity is symmetric and deterministic; equal files score 1.0, files sharing nothing score 0.0.
- Only module-level definitions count; nested functions, methods, and lowercase module-level variables are ignored.
- Parse errors never abort the run: they are reported in "parse_errors" and the file is excluded from comparisons.
- All output is a single JSON document on stdout; nothing else is printed on success.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python. This module does NOT use `from __future__ import annotations`.
- Stdlib: ast, hashlib, json, pathlib, typing, multiprocessing (imported inside main). Third-party: dh (get_pyfiles(directory) returning the Python files below a directory, skipping common heavy directories).
- Single JSON stdout output contract; no argparse.

## Known Issues

- The source calls get_pyfiles without importing it, which raises NameError at runtime. The correct implementation imports get_pyfiles from dh and behaves as specified above.
"""

import ast
import hashlib
import json
from pathlib import Path
from typing import Any

from dh import get_pyfiles


def hash_node(node: ast.AST) -> str:
    try:
        source = ast.unparse(node)
    except AttributeError:
        source = ast.dump(node)
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def extract_definitions(path: Path) -> dict[str, Any] | None:
    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
    except (SyntaxError, UnicodeDecodeError, OSError) as e:
        return {"file": str(path), "error": str(e)}

    functions: dict[str, str] = {}
    classes: dict[str, str] = {}
    constants: dict[str, str] = {}

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions[node.name] = hash_node(node)

        elif isinstance(node, ast.ClassDef):
            classes[node.name] = hash_node(node)

        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id.isupper():
                    constants[target.id] = hash_node(node)

        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id.isupper():
            constants[node.target.id] = hash_node(node)

    return {"file": str(path), "functions": functions, "classes": classes, "constants": constants}


def compare_pair(pair: tuple[dict[str, Any], dict[str, Any]]) -> dict[str, Any]:
    a, b = pair

    def intersect_hashes(key: str) -> list[str]:
        if key not in a or key not in b:
            return []
        a_map = a[key]
        b_map = b[key]
        return sorted(name for name in a_map.keys() & b_map.keys() if a_map[name] == b_map[name])

    shared_funcs = intersect_hashes("functions")
    shared_classes = intersect_hashes("classes")
    shared_consts = intersect_hashes("constants")

    total_shared = len(shared_funcs) + len(shared_classes) + len(shared_consts)
    total_a = len(a.get("functions", {})) + len(a.get("classes", {})) + len(a.get("constants", {}))
    total_b = len(b.get("functions", {})) + len(b.get("classes", {})) + len(b.get("constants", {}))

    union_total = total_a + total_b - total_shared
    similarity = (total_shared / union_total) if union_total > 0 else 0.0

    return {
        "file_a": a["file"],
        "file_b": b["file"],
        "shared_functions": shared_funcs,
        "shared_classes": shared_classes,
        "shared_constants": shared_consts,
        "shared_count": total_shared,
        "similarity": round(similarity, 4),
    }


def main() -> None:
    import multiprocessing as mp

    cwd = Path.cwd()
    py_files = sorted(get_pyfiles(cwd))

    if len(py_files) < 2:
        print(
            json.dumps(
                {"error": "Need at least 2 .py files in the current directory.", "found": [str(f) for f in py_files]},
                indent=2,
            )
        )
        return

    with mp.Pool(processes=8) as pool:
        parse_results = [pool.apply_async(extract_definitions, (f,)) for f in py_files]
        parsed = [r.get() for r in parse_results]

        valid = [p for p in parsed if p and "error" not in p]
        errors = [p for p in parsed if p and "error" in p]

        pairs = [(valid[i], valid[j]) for i in range(len(valid)) for j in range(i + 1, len(valid))]

        compare_results = [pool.apply_async(compare_pair, (p,)) for p in pairs]
        comparisons = [r.get() for r in compare_results]

    comparisons.sort(key=lambda x: x["similarity"], reverse=True)

    report = {
        "scanned_directory": str(cwd),
        "total_files": len(py_files),
        "parsed_files": len(valid),
        "parse_errors": errors,
        "total_comparisons": len(comparisons),
        "results": comparisons,
    }

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    raise SystemExit(main())
