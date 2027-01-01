#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a duplicate-object detector for Python codebases that hashes every top-level function, class and constant, reports exact duplicates in JSON files grouped by type, optionally refactors hot duplicates into utils.py, and optionally produces a fuzzy-similarity report with ssdeep and rapidfuzz.

## Goal

No positional arguments: scans the current directory tree for .py files (excluding any file named utils.py), extracts top-level objects with ast, groups them by content hash, and writes exact_duplicates.json plus function_duplicates.json, class_duplicates.json and constant_duplicates.json. Flags: -r/--refactor rewrites source files; -f/--fuzzy builds fuzzy_duplicates.json. Termux CLI with pool-parallel extraction.

## Interface

Functions:
- get_py_files(directory): os.walk collecting .py filenames except exactly "utils.py".
- extract_objects(path) -> list[dict]: read utf-8 and ast.parse; SyntaxError or UnicodeDecodeError yields []. For each top-level statement: FunctionDef or AsyncFunctionDef gives type "function"; ClassDef gives "class"; Assign with exactly one Name target gives "constant"; AnnAssign on a Name gives "constant". Each record holds object_type, object_name, source_code (ast.unparse of the node), reference_file (the path as given), content_hash (sha256 hex of the unparsed source encoded utf-8), start_line, end_line, and ssdeep_hash (ssdeep.hash of the unparsed source).
- process_file(path): extract_objects(path).
- save_exact_duplicates(all_objects, output_file="exact_duplicates.json") -> the hash groups: group by content_hash; groups larger than one are duplicates; each member record gains occurrence_count (the group size) and keeps type, name, source_code, reference_file, content_hash and line numbers; records are sorted by descending count, then type, name, file. Write the full list to output_file and the per-type subsets to function_duplicates.json, class_duplicates.json and constant_duplicates.json (json indent 4), printing a "[+] Saved {n} {type} duplicate instances to {path}" line per type and a total line. Return the groups.
- refactor_duplicates(hash_groups): for every group with more than 5 occurrences, append the first member's source code to utils.py (created when absent) preceded by a "# Moved from {file}" comment line, and remember each affected file and object name. Then per affected file: read all lines, delete the duplicate objects' line ranges (start_line - 1 through end_line, processed in descending start order so indices stay valid), insert "from utils import {name}" lines (names sorted) immediately after the last existing import or from line, and rewrite the file. Print "[+] Created/Updated utils.py" and "[+] Refactored {n} files."
- generate_fuzzy_report(all_objects, output_file="fuzzy_duplicates.json"): compare every unordered pair with different content hashes; when ssdeep.compare of the two ssdeep hashes is above 0, compute rapidfuzz fuzz.ratio of the two source codes; above 50.0 emit a pair record with nested object_1 and object_2 dicts (type, name, file, source_code), similarity_percentage rounded to 2 and ssdeep_score. Write JSON indent 4 and print the saved count, after warning that large codebases take a while.
- main()

CLI: -r/--refactor and -f/--fuzzy, both store_true; description "Detect and refactor duplicate Python objects."; no prog override.

## Behavior and Invariants

- Dependency guard: when rapidfuzz or ssdeep cannot be imported, print "Please install dependencies: pip install ssdeep rapidfuzz" and exit 1 before anything else.
- Flow: discover files ("[*] Discovering Python files..."), extract in a multiprocessing.Pool sized cpu_count() via pool.map, flatten in path order ("[*] Extracted {n} total objects."), always run save_exact_duplicates, then --refactor and --fuzzy when flagged.
- Exact grouping ignores names and files: identical unparsed source anywhere collides into one group.
- Refactor line surgery assumes ast line numbers are 1-based with end-exclusive slicing (delete lines[start - 1 : end]) and processes each file's removals in descending start order.
- utils.py is never scanned (excluded at discovery), so refactoring cannot re-detect its own new copies.
- Entry: multiprocessing.freeze_support() then raise SystemExit(main()); main returns None so the exit code is 0.

## Constraints


- Stdlib: argparse, ast, collections (defaultdict), hashlib, json, multiprocessing, os, sys.
- Third-party as used: rapidfuzz.fuzz.ratio(a, b) returning a 0-100 float; ssdeep.hash(text) returning a fuzzy hash string and ssdeep.compare(h1, h2) returning a 0-100 score. Both are hard dependencies at import time.
"""

from __future__ import annotations
import argparse
import ast
from collections import defaultdict
import hashlib
import json
import multiprocessing
import os
import sys


try:
    from rapidfuzz import fuzz
    import ssdeep
except ImportError:
    print("Please install dependencies: pip install ssdeep rapidfuzz")
    sys.exit(1)


def get_py_files(directory):
    py_files = []
    for root, _, files in os.walk(directory):
        for f in files:
            if f.endswith(".py") and f != "utils.py":
                py_files.append(os.path.join(root, f))
    return py_files


def extract_objects(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            source = f.read()
        tree = ast.parse(source)
    except (SyntaxError, UnicodeDecodeError):
        return []
    objects = []
    for node in tree.body:
        obj_type = None
        name = None
        src_code = None
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            obj_type = "function"
            name = node.name
        elif isinstance(node, ast.ClassDef):
            obj_type = "class"
            name = node.name
        elif isinstance(node, ast.Assign):
            if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                obj_type = "constant"
                name = node.targets[0].id
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            obj_type = "constant"
            name = node.target.id
        if obj_type and name:
            src_code = ast.unparse(node)
            content_hash = hashlib.sha256(src_code.encode("utf-8")).hexdigest()
            objects.append({
                "object_type": obj_type,
                "object_name": name,
                "source_code": src_code,
                "reference_file": path,
                "content_hash": content_hash,
                "start_line": node.lineno,
                "end_line": node.end_lineno,
                "ssdeep_hash": ssdeep.hash(src_code),
            })
    return objects


def process_file(path):
    return extract_objects(path)


def save_exact_duplicates(all_objects, output_file="exact_duplicates.json"):
    hash_groups = defaultdict(list)
    for obj in all_objects:
        hash_groups[obj["content_hash"]].append(obj)
    duplicate_objects = []
    for content_hash, group in hash_groups.items():
        occurrence_count = len(group)
        if occurrence_count <= 1:
            continue
        for obj in group:
            duplicate_objects.append({
                "object_type": obj["object_type"],
                "object_name": obj["object_name"],
                "source_code": obj["source_code"],
                "reference_file": obj["reference_file"],
                "content_hash": content_hash,
                "occurrence_count": occurrence_count,
                "start_line": obj["start_line"],
                "end_line": obj["end_line"],
            })
    duplicate_objects.sort(
        key=lambda obj: (-obj["occurrence_count"], obj["object_type"], obj["object_name"], obj["reference_file"])
    )

    def write_json(path: str, data: list[dict]) -> None:
        with open(path, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=4)

    write_json(output_file, duplicate_objects)
    output_files = {
        "function": "function_duplicates.json",
        "class": "class_duplicates.json",
        "constant": "constant_duplicates.json",
    }
    for object_type, path in output_files.items():
        type_duplicates = [obj for obj in duplicate_objects if obj["object_type"] == object_type]
        write_json(path, type_duplicates)
        print(f"[+] Saved {len(type_duplicates)} {object_type} duplicate instances to {path}")
    print(f"[+] Saved {len(duplicate_objects)} exact duplicate instances to {output_file}")
    return hash_groups


def refactor_duplicates(hash_groups):
    utils_path = "utils.py"
    utils_content = ""
    if os.path.exists(utils_path):
        with open(utils_path, "r", encoding="utf-8") as f:
            utils_content = f.read()
    file_imports = defaultdict(set)
    for group in hash_groups.values():
        if len(group) > 5:
            master_obj = group[0]
            utils_content += f"\n\n# Moved from {master_obj['reference_file']}\n{master_obj['source_code']}\n"
            for obj in group:
                file_imports[obj["reference_file"]].add(obj["object_name"])
    with open(utils_path, "w", encoding="utf-8") as f:
        f.write(utils_content)
    print(f"[+] Created/Updated {utils_path}")
    for path, names_to_import in file_imports.items():
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()
        objs_to_remove = [
            obj for group in hash_groups.values() if len(group) > 5 for obj in group if obj["reference_file"] == path
        ]
        objs_to_remove.sort(key=lambda x: x["start_line"], reverse=True)
        for obj in objs_to_remove:
            start_idx = obj["start_line"] - 1
            end_idx = obj["end_line"]
            del lines[start_idx:end_idx]
        last_import_idx = -1
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith(("import ", "from ")):
                last_import_idx = i
        insert_idx = last_import_idx + 1
        for name in sorted(names_to_import):
            lines.insert(insert_idx, f"from utils import {name}\n")
            insert_idx += 1
        with open(path, "w", encoding="utf-8") as f:
            f.writelines(lines)
    print(f"[+] Refactored {len(file_imports)} files.")


def generate_fuzzy_report(all_objects, output_file="fuzzy_duplicates.json"):
    report = []
    n = len(all_objects)
    print("[*] Calculating fuzzy similarities (this may take a while for large codebases)...")
    for i in range(n):
        for j in range(i + 1, n):
            obj1 = all_objects[i]
            obj2 = all_objects[j]
            if obj1["content_hash"] == obj2["content_hash"]:
                continue
            ssdeep_sim = ssdeep.compare(obj1["ssdeep_hash"], obj2["ssdeep_hash"])
            if ssdeep_sim > 0:
                ratio = fuzz.ratio(obj1["source_code"], obj2["source_code"])
                if ratio > 50.0:
                    report.append({
                        "object_1": {
                            "type": obj1["object_type"],
                            "name": obj1["object_name"],
                            "file": obj1["reference_file"],
                            "source_code": obj1["source_code"],
                        },
                        "object_2": {
                            "type": obj2["object_type"],
                            "name": obj2["object_name"],
                            "file": obj2["reference_file"],
                            "source_code": obj2["source_code"],
                        },
                        "similarity_percentage": round(ratio, 2),
                        "ssdeep_score": ssdeep_sim,
                    })
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=4)
    print(f"[+] Saved {len(report)} fuzzy duplicate pairs to {output_file}")


def main():
    parser = argparse.ArgumentParser(description="Detect and refactor duplicate Python objects.")
    parser.add_argument(
        "-r",
        "--refactor",
        action="store_true",
        help="Move duplicates with >5 appearances to utils.py and update imports.",
    )
    parser.add_argument(
        "-f",
        "--fuzzy",
        action="store_true",
        help="Generate a report for objects with >50% similarity using ssdeep and rapidfuzz.",
    )
    args = parser.parse_args()
    print("[*] Discovering Python files...")
    py_files = get_py_files(".")
    print(f"[*] Found {len(py_files)} files. Starting parallel extraction...")
    with multiprocessing.Pool(processes=multiprocessing.cpu_count()) as pool:
        results = pool.map(process_file, py_files)
    all_objects = [obj for file_objects in results for obj in file_objects]
    print(f"[*] Extracted {len(all_objects)} total objects.")
    hash_groups = save_exact_duplicates(all_objects)
    if args.refactor:
        print("[*] Refactoring duplicates with >5 appearances...")
        refactor_duplicates(hash_groups)
    if args.fuzzy:
        generate_fuzzy_report(all_objects)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
