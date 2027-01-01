#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a stdlib-only CLI that reconstructs modular structure from a directory of flattened files by clustering Python files with weighted label propagation over an import graph, copying each cluster and its data files into per-module folders, and emitting a JSON dependency report.

## Goal

Termux/Android CLI. Inputs: --root (default "."), a directory containing flattened .py files and data files; --clusters N (default 5); --output (default "reconstructed"). The tool never modifies or moves originals: it copies files into output/module_01 .. module_NN and writes output/dependency_report.json. Files with no discoverable owner land in output/_unassigned_data.

## Interface

Constants: DATA_EXTENSIONS, a set covering .json, .csv, .tsv, .txt, .yaml, .yml, .xml, .sql, .db, .sqlite, .ini, .cfg, .toml, .html, .htm, .css, .js, .md, .png, .jpg, .jpeg, .gif, .svg, .pdf, .pkl, .pickle, .npy, .npz, .parquet, .xlsx, .xls, .zip, .bin, .dat, .env, .pem, .crt, .ttf, .woff; IGNORE_DIRS {"__pycache__", ".git", ".venv", "venv", "reconstructed", "node_modules"}.

Functions: rglob(root, pattern="*", skip_dirs=None) — scandir-based recursive matcher that never follows symlinks, skips the heavy-directory table, and delegates slashed patterns to pathlib rglob. discover_files(root) -> ({stem: path}, [data paths]): paths whose any part is in IGNORE_DIRS are skipped; .py files are keyed by stem (later duplicates overwrite earlier ones); other files match DATA_EXTENSIONS case-insensitively. parse_python(path) -> (imports set, references set): parse with ast (SyntaxError, UnicodeDecodeError or OSError yields two empty sets); ast.Import contributes full dotted names; ast.ImportFrom contributes the module and module.name members (bare member names when the import is relative); the first constant string argument of importlib.import_module(...) or __import__(...) counts as an import; any string constant containing a slash (either separator) or whose suffix matches DATA_EXTENSIONS becomes a reference. build_dependency_graph(root, python_files, data_files) -> (graph, data_owners, parsed): graph maps module to module to float; each resolved import adds a symmetric 3.0 edge (a full dotted name stripped of leading dots is resolved by trying progressively shorter dotted prefixes against the module stems; self-edges are skipped); afterwards each pair gains 0.5 per shared neighbor; data_owners maps data file to module to weight with exact basename matches (lowercased) worth 5.0 and, when the reference name is longer than 4 characters and contained in the data basename, 1.0. cluster_modules(graph, files, count=5) -> {module: label 0..count-1}: seeds are the top-count files by summed edge weight; up to 50 rounds of weighted label propagation over files ordered by degree (seeds fixed; a file takes the highest-scoring label, tie-broken toward the label with fewest members; disconnected files join the smallest cluster); empty input yields {}. assign_data_files(data_files, data_owners, labels, python_files) -> {label or -1: [data files]} by each file's strongest owner. create_report(output, python_files, graph, parsed, labels, data_owners): writes dependency_report.json with indent 4 containing four sections: clusters (module_NN to list of "stem.py"), python_dependencies (per module: sorted imports, sorted connected_files, sorted data_references), unresolved_imports (imports whose full form and first component match no module stem), and data_dependencies (data basename to {module: weight}). reconstruct(root, output, cluster_count) orchestrates and prints progress. CLI lives in the __main__ block: --root, --clusters int, --output; parser.error (exit 2) when the root is not a directory, when output equals root, or when output lies inside root.

## Behavior & Invariants

- Every cluster folder module_01 through module_NN is created even when empty. Python files are copied with shutil.copy2 under their own names; data files are copied only when the destination name does not already exist; data files with no owners go to _unassigned_data.
- Because "reconstructed" is in IGNORE_DIRS, re-running with the default output never re-ingests its own results.
- Console output: found counts for Python and data files, per-folder listings (PY and DATA lines), an unassigned count, and a completion banner with the resolved output and report paths plus a note that originals were untouched.

## Constraints

Stdlib only: argparse, ast, collections, fnmatch, json, os, pathlib, re, shutil. No third-party dependencies and no future import. Preserve the weight constants (3.0 direct edge, 0.5 shared neighbor, 5.0 exact and 1.0 substring data ownership), the deterministic degree-based seeding, and JSON indent 4.
"""

import argparse
import ast
from collections import defaultdict
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import re
import shutil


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


DATA_EXTENSIONS = {
    ".json",
    ".csv",
    ".tsv",
    ".txt",
    ".yaml",
    ".yml",
    ".xml",
    ".sql",
    ".db",
    ".sqlite",
    ".ini",
    ".cfg",
    ".toml",
    ".html",
    ".htm",
    ".css",
    ".js",
    ".md",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".pdf",
    ".pkl",
    ".pickle",
    ".npy",
    ".npz",
    ".parquet",
    ".xlsx",
    ".xls",
    ".zip",
    ".bin",
    ".dat",
    ".env",
    ".pem",
    ".crt",
    ".ttf",
    ".woff",
}

IGNORE_DIRS = {"__pycache__", ".git", ".venv", "venv", "reconstructed", "node_modules"}


def discover_files(root):
    """Find Python and non-Python files in the flattened directory."""

    python_files = {}
    data_files = []

    for path in rglob(root, "*"):
        if not path.is_file():
            continue

        if any(part in IGNORE_DIRS for part in path.parts):
            continue

        if path.suffix == ".py":
            module_name = path.stem
            python_files[module_name] = path

        elif path.suffix.lower() in DATA_EXTENSIONS:
            data_files.append(path)

    return python_files, data_files


def parse_python(path):
    """Extract Python imports and potential file references."""

    imports = set()
    references = set()

    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
    except (SyntaxError, UnicodeDecodeError, OSError):
        return imports, references

    for node in ast.walk(tree):
        # import foo
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name)

        # from foo import bar
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imports.add(node.module)

                for alias in node.names:
                    if alias.name != "*":
                        imports.add(node.module + "." + alias.name)

            else:
                for alias in node.names:
                    imports.add(alias.name)

        # Detect importlib.import_module("foo")
        # Detect __import__("foo")
        elif isinstance(node, ast.Call):
            if (
                isinstance(node.func, ast.Attribute)
                and node.func.attr == "import_module"
                or isinstance(node.func, ast.Name)
                and node.func.id == "__import__"
            ):
                if node.args:
                    arg = node.args[0]
                    if isinstance(arg, ast.Constant):
                        if isinstance(arg.value, str):
                            imports.add(arg.value)

        # Collect string literals that might reference files
        if isinstance(node, ast.Constant):
            if isinstance(node.value, str):
                value = node.value.strip()

                if "/" in value or "\\" in value or Path(value).suffix.lower() in DATA_EXTENSIONS:
                    references.add(value)

    return imports, references


def build_dependency_graph(root, python_files, data_files):
    """Build Python import relationships and data-file associations."""

    graph = defaultdict(lambda: defaultdict(float))
    data_owners = defaultdict(lambda: defaultdict(float))
    parsed = {}

    module_names = set(python_files)

    # Index module names
    module_lookup = {}

    for name in module_names:
        module_lookup[name] = name

    # Parse every Python file
    for name, path in python_files.items():
        imports, references = parse_python(path)
        parsed[name] = (imports, references)

    # Resolve local imports
    for source, (imports, references) in parsed.items():
        for imported in imports:
            imported = imported.lstrip(".")

            if not imported:
                continue

            parts = imported.split(".")

            # Try full import and progressively shorter names
            for i in range(len(parts), 0, -1):
                candidate = ".".join(parts[:i])

                if candidate in module_lookup:
                    target = module_lookup[candidate]

                    if source != target:
                        graph[source][target] += 3.0
                        graph[target][source] += 3.0

                    break

        # Associate data files with Python files
        for ref in references:
            ref = ref.replace("\\", "/")
            ref_name = Path(ref).name.lower()

            if not ref_name:
                continue

            for data_path in data_files:
                data_name = data_path.name.lower()

                if ref_name == data_name:
                    data_owners[data_path][source] += 5.0

                elif len(ref_name) > 4 and ref_name in data_name:
                    data_owners[data_path][source] += 1.0

    # Give files sharing a direct dependency a weaker relationship
    for source, neighbors in list(graph.items()):
        for neighbor in list(neighbors):
            common = set(graph[source]) & set(graph[neighbor])

            for shared in common:
                if shared not in (source, neighbor):
                    graph[source][neighbor] += 0.5

    return graph, data_owners, parsed


def cluster_modules(graph, files, count=5):
    """
    Assign Python files to clusters using weighted label propagation.

    Highly connected files tend to end up together.
    """

    files = list(files)

    if not files:
        return {}

    count = min(count, len(files))

    # Select initial cluster seeds using degree
    degree = {f: sum(graph[f].values()) for f in files}

    seeds = sorted(files, key=lambda f: degree[f], reverse=True)[:count]

    labels = {seed: i for i, seed in enumerate(seeds)}

    # Initialize remaining files
    for f in files:
        if f not in labels:
            labels[f] = -1

    # Iterative weighted label propagation
    for iteration in range(50):
        changed = False

        # Process highly connected files first
        ordered = sorted(files, key=lambda f: degree[f], reverse=True)

        for f in ordered:
            if f in seeds:
                continue

            scores = defaultdict(float)

            for neighbor, weight in graph[f].items():
                label = labels.get(neighbor, -1)

                if label >= 0:
                    scores[label] += weight

            if scores:
                # Favor labels with strong connections
                best = max(scores, key=lambda label: (scores[label], -sum(1 for v in labels.values() if v == label)))
            else:
                # Disconnected files go into the smallest cluster
                sizes = defaultdict(int)

                for label in labels.values():
                    if label >= 0:
                        sizes[label] += 1

                best = min(range(count), key=lambda label: sizes[label])

            if labels[f] != best:
                labels[f] = best
                changed = True

        if not changed:
            break

    return labels


def assign_data_files(data_files, data_owners, labels, python_files):
    """Assign data files to the cluster of their strongest owner."""

    assignments = defaultdict(list)

    for data_file in data_files:
        owners = data_owners.get(data_file, {})

        if owners:
            owner = max(owners, key=lambda f: owners[f])

            cluster = labels[owner]

        else:
            # Unknown ownership: leave in an unassigned group
            cluster = -1

        assignments[cluster].append(data_file)

    return assignments


def create_report(output, python_files, graph, parsed, labels, data_owners):
    """Generate a human-readable dependency report."""

    report = {"clusters": {}, "python_dependencies": {}, "data_dependencies": {}, "unresolved_imports": {}}

    for name, cluster in labels.items():
        cluster_name = f"module_{cluster + 1:02d}"

        report["clusters"].setdefault(cluster_name, []).append(name + ".py")

    for name, (imports, references) in parsed.items():
        report["python_dependencies"][name] = {
            "imports": sorted(imports),
            "connected_files": sorted(graph[name]),
            "data_references": sorted(references),
        }

        unresolved = []

        for imp in imports:
            clean = imp.lstrip(".")
            first = clean.split(".")[0]

            if first not in python_files and clean not in python_files:
                unresolved.append(imp)

        if unresolved:
            report["unresolved_imports"][name] = unresolved

    for data_file, owners in data_owners.items():
        report["data_dependencies"][data_file.name] = dict(owners)

    output.mkdir(parents=True, exist_ok=True)

    (output / "dependency_report.json").write_text(json.dumps(report, indent=4), encoding="utf-8")


def reconstruct(root, output, cluster_count):

    python_files, data_files = discover_files(root)

    print(f"\nFound {len(python_files)} Python files")
    print(f"Found {len(data_files)} data files")

    if not python_files:
        print("No Python files found.")
        return

    graph, data_owners, parsed = build_dependency_graph(root, python_files, data_files)

    labels = cluster_modules(graph, python_files, cluster_count)

    data_assignments = assign_data_files(data_files, data_owners, labels, python_files)

    # Create output directories
    for cluster in range(cluster_count):
        folder = output / f"module_{cluster + 1:02d}"
        folder.mkdir(parents=True, exist_ok=True)

        print(f"\n{folder.name}:")

        for name, assigned_cluster in labels.items():
            if assigned_cluster != cluster:
                continue

            source = python_files[name]
            destination = folder / source.name

            shutil.copy2(source, destination)

            print(f"  PY  {source.name}")

        for data_file in data_assignments.get(cluster, []):
            destination = folder / data_file.name

            if not destination.exists():
                shutil.copy2(data_file, destination)

            print(f"  DATA {data_file.name}")

    # Put unassociated data files in a separate folder
    unassigned = data_assignments.get(-1, [])

    if unassigned:
        folder = output / "_unassigned_data"
        folder.mkdir(parents=True, exist_ok=True)

        for data_file in unassigned:
            shutil.copy2(data_file, folder / data_file.name)

        print(f"\nUnassigned data files: {len(unassigned)}")

    create_report(output, python_files, graph, parsed, labels, data_owners)

    print("\n" + "=" * 50)
    print("RECONSTRUCTION COMPLETE")
    print("=" * 50)
    print(f"Output: {output.resolve()}")
    print(f"Report: {output / 'dependency_report.json'}")
    print("\nOriginal files were not modified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Reconstruct flattened Python modules")

    parser.add_argument("--root", default=".", help="Directory containing flattened files")

    parser.add_argument("--clusters", type=int, default=5, help="Number of original modules (default: 5)")

    parser.add_argument("--output", default="reconstructed", help="Output directory")

    args = parser.parse_args()

    root = Path(args.root).resolve()
    output = Path(args.output).resolve()

    if not root.is_dir():
        parser.error("Root directory does not exist")

    if output == root or root in output.parents:
        parser.error("Output must not be the root or a subdirectory of the source directory")

    reconstruct(root, output, args.clusters)
