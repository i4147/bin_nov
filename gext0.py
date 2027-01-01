#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a self-contained entity harvester that walks the current directory plus zip, whl and tar archives, extracts top-level functions, classes and constants from Python sources with ast, and saves each entity as its own file under output/ grouped by type.

## Goal

No CLI arguments: the tool analyzes the current working directory. It collects every Python file (by .py suffix or a python-ish extensionless heuristic) and every supported archive, parses each with ast, and writes one file per extracted top-level entity to OUTPUT_DIR ("output"), organized into class, function and constant subdirectories, each file starting with an "# Original path: ..." comment. The output directory is wiped at start. Pure stdlib.

## Interface

Constants: OUTPUT_DIR = Path("output"); ARCHIVE_EXTENSIONS = the tuple .whl, .zip, .tar.gz, .tgz, .tar.zst, .tar.xz, .tar, .zst; ALLOWED_PYTHON_EXTENSIONS = (".py", "").

class EntityExtractor(ast.NodeVisitor):
- __init__(self, source_content: str, original_path: Path)
- _get_source_slice(self, node: ast.AST) -> str: the exact source lines the node spans (1-based lineno through end_lineno), first line trimmed from col_offset, last line cut at end_col_offset.
- _extract_and_save(self, node, entity_type: str, name: str): append a dict with keys name, full_name (same value as name), type, code (the source slice), path (string of original_path), and the booleans is_constant, is_class, is_function derived from the type.
- visit_FunctionDef, visit_AsyncFunctionDef, visit_ClassDef(self, node): record only when the current scope_depth is 0; descend with depth tracking (increment before generic_visit, decrement after).
- visit_Assign(self, node): at depth 0, a single Name target whose id consists only of uppercase letters, digits and underscores and starts with an uppercase letter or underscore is recorded as a "constant".
- generic_visit behaves normally.

Module functions:
- get_unique_path(base_path: Path) -> Path: probe stem_N suffix for N = 1, 2, ... when the base exists.
- save_entity(entity: dict[str, Any]): write to OUTPUT_DIR / {type} / {full_name}.py (parents created), content = "# Original path: {path}" plus a newline plus the code; unique path when taken; write failures print an error and continue.
- extract_entities_from_content(content: str, path: Path) -> list[dict]: ast.parse; SyntaxError yields []; any other parse exception prints an error and yields [].
- is_python_file_no_extension(path: Path) -> bool: only meaningful for files with no suffix; read the first chunk (readlines(1024)) as utf-8 with errors ignored; True when it starts with a python shebang or contains "def ", "class " or "import "; any failure False.
- process_single_file(path: Path) -> list[dict]: .py suffix or a passing heuristic means read utf-8 errors-ignored and extract; else []; read errors print and yield [].
- process_archive(path: Path) -> list[dict]: zip and whl via zipfile, every member with a .py suffix decoded utf-8 errors-ignored and parsed with a virtual path "{archive}/{member}"; the tar family via tarfile with modes r:gz for .tar.gz and .tgz, r:zst for .tar.zst, r:xz for .tar.xz, plain r for .tar, extracting regular members with a .py suffix likewise; tarfile.ReadError is silently ignored; other errors print and continue.
- worker_process(path_str: str) -> list[dict]: dispatch archives by the ARCHIVE_EXTENSIONS name match, otherwise process_single_file.
- main()

## Behavior and Invariants

- main prints the working directory; when output/ exists it is removed with shutil.rmtree (announced) and recreated. Then walk the tree with os.walk from ".", skipping anything inside OUTPUT_DIR, selecting archive names (suffix in the tuple or the name ending with any member) and python-ish files (suffix .py, empty suffix, or the heuristic). Nothing found prints "No Python files or archives found to process." and returns.
- Extraction runs in a multiprocessing.Pool sized cpu_count() via pool.map(worker_process, ...); entities are aggregated in path order and then saved one by one. Final prints: the extracted count, "Saving entities to output...", and a closing message that results are organized by entity type.
- Archives are read in memory only, never extracted to disk; virtual paths preserve the archive and member names for provenance.

## Constraints


- Stdlib: ast, os, pathlib, re, shutil, typing; tarfile and zipfile imported inside process_archive; multiprocessing imported inside main.
- No third-party dependencies. The hot path is ast.parse plus position-based source slicing (offsets come from the AST, text from the original lines), never ast.unparse.
"""

from __future__ import annotations
import ast
import os
from pathlib import Path
import re
import shutil
from typing import Any


OUTPUT_DIR = Path("output")
ARCHIVE_EXTENSIONS = (".whl", ".zip", ".tar.gz", ".tgz", ".tar.zst", ".tar.xz", ".tar", ".zst")
ALLOWED_PYTHON_EXTENSIONS = (".py", "")


class EntityExtractor(ast.NodeVisitor):
    def __init__(self, source_content: str, original_path: Path):
        self.entities = []
        self.source_lines = source_content.splitlines(keepends=True)
        self.original_path = original_path
        self.scope_depth = 0

    def _get_source_slice(self, node: ast.AST) -> str:
        start_line = node.lineno - 1
        end_line = node.end_lineno or node.lineno
        code_slice = self.source_lines[start_line:end_line]
        if node.col_offset is not None:
            code_slice[0] = code_slice[0][node.col_offset :]
        if node.end_col_offset is not None and node.end_col_offset > 0:
            last_line = code_slice[-1]
            code_slice[-1] = last_line[: node.end_col_offset]
        return "".join(code_slice)

    def _extract_and_save(self, node: ast.AST, entity_type: str, name: str):
        entity_code = self._get_source_slice(node)
        self.entities.append({
            "name": name,
            "full_name": name,
            "type": entity_type,
            "code": entity_code,
            "path": str(self.original_path),
            "is_constant": entity_type == "constant",
            "is_class": entity_type == "class",
            "is_function": entity_type == "function",
        })

    def visit_FunctionDef(self, node: ast.FunctionDef):
        if self.scope_depth == 0:
            self._extract_and_save(node, "function", node.name)
        self.scope_depth += 1
        self.generic_visit(node)
        self.scope_depth -= 1

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef):
        if self.scope_depth == 0:
            self._extract_and_save(node, "function", node.name)
        self.scope_depth += 1
        self.generic_visit(node)
        self.scope_depth -= 1

    def visit_ClassDef(self, node: ast.ClassDef):
        if self.scope_depth == 0:
            self._extract_and_save(node, "class", node.name)
        self.scope_depth += 1
        self.generic_visit(node)
        self.scope_depth -= 1

    def visit_Assign(self, node: ast.Assign):
        if self.scope_depth == 0 and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            target_name = node.targets[0].id
            if re.match("^[A-Z_][A-Z0-9_]*$", target_name):
                self._extract_and_save(node, "constant", target_name)

    def generic_visit(self, node: ast.AST):
        super().generic_visit(node)


def get_unique_path(base_path: Path) -> Path:
    if not base_path.exists():
        return base_path
    name = base_path.stem
    suffix = base_path.suffix
    i = 1
    while True:
        new_path = base_path.with_name(f"{name}_{i}{suffix}")
        if not new_path.exists():
            return new_path
        i += 1


def save_entity(entity: dict[str, Any]):
    filename_base = f"{entity['full_name']}.py"
    output_path_base = OUTPUT_DIR / entity["type"] / filename_base
    output_path_base.parent.mkdir(parents=True, exist_ok=True)
    comment = f"# Original path: {entity['path']}\n"
    content = comment + entity["code"]
    final_py_path = get_unique_path(output_path_base)
    try:
        with open(final_py_path, "w", encoding="utf-8") as f:
            f.write(content)
    except Exception as e:
        print(f"Error saving {final_py_path}: {e}")


def extract_entities_from_content(content: str, path: Path) -> list[dict[str, Any]]:
    try:
        tree = ast.parse(content)
        extractor = EntityExtractor(content, path)
        extractor.visit(tree)
        return extractor.entities
    except SyntaxError:
        return []
    except Exception as e:
        print(f"Error parsing AST for {path}: {e}")
        return []


def is_python_file_no_extension(path: Path) -> bool:
    if path.suffix:
        return False
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            first_lines = "".join(f.readlines(1024))
            if re.match(r"#!\s*/.*python", first_lines):
                return True
            if "def " in first_lines or "class " in first_lines or "import " in first_lines:
                return True
    except:
        pass
    return False


def process_single_file(path: Path) -> list[dict[str, Any]]:
    try:
        if path.suffix == ".py" or is_python_file_no_extension(path):
            content = path.read_text(encoding="utf-8", errors="ignore")
            return extract_entities_from_content(content, path)
        return []
    except Exception as e:
        print(f"Error reading file {path}: {e}")
        return []


def process_archive(path: Path) -> list[dict[str, Any]]:
    import tarfile
    import zipfile

    entities = []
    if path.suffix in (".zip", ".whl"):
        try:
            with zipfile.ZipFile(path, "r") as zf:
                for member in zf.namelist():
                    member_path = Path(member)
                    if member_path.suffix == ".py":
                        with zf.open(member) as member_file:
                            content = member_file.read().decode("utf-8", errors="ignore")
                            virtual_path = Path(f"{path}/{member}")
                            entities.extend(extract_entities_from_content(content, virtual_path))
        except Exception as e:
            print(f"Error processing ZIP/WHL archive {path}: {e}")
    elif any(path.name.endswith(ext) for ext in [".tar", ".tar.gz", ".tgz", ".tar.zst", ".tar.xz"]):
        mode_map = {".tar.gz": "r:gz", ".tgz": "r:gz", ".tar.zst": "r:zst", ".tar.xz": "r:xz", ".tar": "r"}
        mode = next((mode_map[ext] for ext in mode_map if path.name.endswith(ext)), "r")
        try:
            with tarfile.open(path, mode) as tf:
                for member in tf.getmembers():
                    member_path = Path(member.name)
                    if member.isfile() and member_path.suffix == ".py":
                        member_file = tf.extractfile(member)
                        if member_file:
                            content = member_file.read().decode("utf-8", errors="ignore")
                            virtual_path = Path(f"{path}/{member.name}")
                            entities.extend(extract_entities_from_content(content, virtual_path))
        except tarfile.ReadError:
            pass
        except Exception as e:
            print(f"Error processing TAR archive {path}: {e}")
    return entities


def worker_process(path_str: str) -> list[dict[str, Any]]:
    path = Path(path_str)
    if path.name.endswith(ARCHIVE_EXTENSIONS):
        return process_archive(path)
    return process_single_file(path)


def main():
    from multiprocessing import Pool, cpu_count

    print(f"Starting analysis in {Path.cwd()}...")
    if OUTPUT_DIR.exists():
        shutil.rmtree(OUTPUT_DIR)
        print(f"Cleaned previous output directory: {OUTPUT_DIR}")
    OUTPUT_DIR.mkdir(exist_ok=True)
    files_to_process = []
    current_dir = Path(".")
    for root, _, filenames in os.walk(current_dir):
        for name in filenames:
            path = Path(root) / name
            if path.is_relative_to(OUTPUT_DIR):
                continue
            is_archive = path.suffix in ARCHIVE_EXTENSIONS or any(path.name.endswith(ext) for ext in ARCHIVE_EXTENSIONS)
            is_py = path.suffix in ALLOWED_PYTHON_EXTENSIONS or is_python_file_no_extension(path)
            if is_archive or is_py:
                files_to_process.append(str(path))
    if not files_to_process:
        print("No Python files or archives found to process.")
        return
    print(f"Found {len(files_to_process)} relevant files/archives. Starting multiprocessing pool...")
    num_cpus = cpu_count()
    all_entities = []
    with Pool(processes=num_cpus) as pool:
        results_list = pool.map(worker_process, files_to_process)
        for result in results_list:
            all_entities.extend(result)
    print(f"Processing complete. Extracted {len(all_entities)} entities.")
    print(f"Saving entities to {OUTPUT_DIR}...")
    for entity in all_entities:
        save_entity(entity)
    print("\n\nAll tasks finished successfully!")
    print(f"Results are saved in the '{OUTPUT_DIR}' folder, organized by entity type (class, function, constant).")


if __name__ == "__main__":
    raise SystemExit(main())
