#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a LibCST-based Python entity extractor that scans the current directory recursively for Python files (with or without extension) and archives, pulls out top-level functions, classes, and UPPER_CASE constants, and saves each one as its own .py file under an output directory organized by entity type.

## Goal
Build a corpus of code entities from a directory tree on Termux: every top-level function, class, and constant found in candidate sources is written to "output/{function|class|constant}/{Name}.py", each file prefixed with a comment recording the original path of the source. Sources include plain .py files, extensionless Python scripts detected by shebang or content, and Python members inside archives (.whl, .zip, .tar.gz, .tgz, .tar.zst, .tar.xz, .tar, .zst). Extraction uses LibCST with position metadata so the sliced code preserves original formatting exactly. Work is distributed over a CPU-sized multiprocessing pool; no CLI options.

## Interface
Constants (part of the contract):
- OUTPUT_DIR = Path("output").
- ARCHIVE_EXTENSIONS: tuple (".whl", ".zip", ".tar.gz", ".tgz", ".tar.zst", ".tar.xz", ".tar", ".zst").
- ALLOWED_PYTHON_EXTENSIONS: tuple (".py", "").

Functions and classes:
- class EntityExtractor(cst.CSTVisitor) with METADATA_DEPENDENCIES = (PositionProvider,):
  - __init__(source_content: str, original_path: Path): keeps the source split into lines with line endings, the original path (used as the entity's "path"), an empty entities list, and a scope depth of 0.
  - _get_source_slice(node: cst.CSTNode) -> str: using PositionProvider metadata, slice the original source lines from the node's start line/column to its end line/column (single-line nodes sliced by column, multi-line nodes keep the first line from the start column and the last line up to the end column); any failure falls back to whole lines for simple-statement suites and otherwise returns "".
  - _extract_and_save(node, entity_type: str, name: str): append a dict with keys name, full_name (both the name), type (entity_type), code (the source slice), path (str of original_path), and boolean flags is_constant, is_class, is_function derived from entity_type.
  - visit_FunctionDef / visit_ClassDef: at scope depth 0 record the entity and return False (do not descend into nested definitions); otherwise return True. visit_Assign: at depth 0, a single target that is a bare Name matching the uppercase convention (first char a letter or underscore, rest uppercase letters, digits, underscores) is recorded as a "constant"; visit_AnnAssign handles the annotated form the same way. visit_IndentedBlock / leave_IndentedBlock increment and decrement the scope depth.
  - Net effect: only module-level definitions and constants are captured; anything inside a function or class body is skipped.
- get_unique_path(base_path: Path) -> Path: return base_path when it does not exist; otherwise try "{stem}_{i}{suffix}" for i = 1, 2, 3 ... until free.
- save_entity(entity: dict[str, Any]) -> None: target is OUTPUT_DIR / entity type / "{full_name}.py"; create parents; content is a first line "# Original path: {entity path}" followed by a newline and the entity code; write through get_unique_path as UTF-8; write failures print "Error saving {path}: {e}" and do not raise.
- extract_entities_from_content(content: str, path: Path) -> list[dict[str, Any]]: parse with cst.parse_module, wrap in libcst.metadata.MetadataWrapper, visit an EntityExtractor and return its entities; a ParserSyntaxError yields an empty list silently; any other exception prints "Error parsing CST for {path}: {e}" and yields an empty list.
- is_python_file_no_extension(path: Path) -> bool: only for paths with no suffix; reads up to roughly the first kilobyte and returns True when it sees a python shebang (hash-bang, optional whitespace, a path, then python) or the first lines contain "def ", "class ", or "import "; errors return False.
- process_single_file(path: Path) -> list[dict[str, Any]]: when the suffix is .py or the file qualifies as extensionless Python, read it as UTF-8 with errors ignored and extract; otherwise return []; read failures print "Error reading file {path}: {e}".
- process_archive(path: Path) -> list[dict[str, Any]]: for .zip/.whl iterate zipfile members, for the tar family open with the right mode (".tar.gz" and ".tgz" gzip, ".tar.zst" zstd, ".tar.xz" xz, ".tar" plain) and iterate members; only regular members whose name ends in .py are decoded as UTF-8 with errors ignored and extracted under a virtual path "{archive}/{member}" so saved headers still identify the true origin. ZIP-level exceptions print "Error processing ZIP/WHL archive {path}: {e}"; tarfile.ReadError is silently ignored; other tar exceptions print "Error processing TAR archive {path}: {e}".
- worker_process(path_str: str) -> list[dict[str, Any]]: dispatch on the file name ending with any archive extension -> process_archive, else process_single_file. Top-level and picklable for pool.map.
- main() -> int.

## Behavior and Invariants
- Output dir is reset each run: if OUTPUT_DIR exists it is removed with shutil.rmtree (printing "Cleaned previous output directory: {dir}"), then created. This makes runs repeatable, never appending to stale results.
- Candidate collection uses os.walk from the current directory: a path is an archive when its suffix or full name ends with any ARCHIVE_EXTENSIONS entry, and is Python when its suffix is .py or empty (empty checked through is_python_file_no_extension); anything already under OUTPUT_DIR is skipped. With no candidates print "No Python files or archives found to process." and return 0.
- Banner prints: "Starting analysis in {cwd}...", "Found {n} relevant files/archives. Starting multiprocessing pool...", "Processing complete. Extracted {n} entities.", "Saving entities to {dir}...", then after saving two closing lines: "All tasks finished successfully!" (preceded by two blank lines) and "Results are saved in the '{dir}' folder, organized by entity type (class, function, constant)."
- Extraction runs in a multiprocessing Pool sized to cpu_count via pool.map over worker_process; workers return entity dicts, and all saving happens in the parent process sequentially (workers never write).
- Each extracted file must compile-plausible: it is the verbatim source slice plus one comment line, so re-parsing it as Python is expected to work for valid sources.
- Entry raises SystemExit(main()); exit code 0 on completion (including the no-candidates case).

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python. Include from __future__ import annotations.
- Stdlib: os, pathlib, re, shutil, typing; tarfile and zipfile imported lazily inside process_archive; multiprocessing (Pool, cpu_count) imported lazily inside main. Third-party: libcst (module import plus libcst.metadata MetadataWrapper and PositionProvider), exactly that.
- Keep: the metadata-driven exact source slicing, the scope-depth model restricting results to top-level entities, the uppercase-name constant convention, virtual archive member paths, and the pool-for-extraction / parent-only-writing split.
"""

from __future__ import annotations
import os
from pathlib import Path
import re
import shutil
from typing import Any

import libcst as cst
from libcst.metadata import MetadataWrapper, PositionProvider


OUTPUT_DIR = Path("output")
ARCHIVE_EXTENSIONS = (".whl", ".zip", ".tar.gz", ".tgz", ".tar.zst", ".tar.xz", ".tar", ".zst")
ALLOWED_PYTHON_EXTENSIONS = (".py", "")


class EntityExtractor(cst.CSTVisitor):
    METADATA_DEPENDENCIES = (PositionProvider,)

    def __init__(self, source_content: str, original_path: Path):
        self.entities: list[dict[str, Any]] = []
        self.source_lines = source_content.splitlines(keepends=True)
        self.original_path = original_path
        self.scope_depth = 0

    def _get_source_slice(self, node: cst.CSTNode) -> str:
        try:
            position = self.get_metadata(PositionProvider, node)
            start_line = position.start.line - 1
            end_line = position.end.line
            start_col = position.start.column
            end_col = position.end.column

            code_lines = self.source_lines[start_line:end_line].copy()
            if not code_lines:
                return ""

            if start_line == end_line - 1:
                return code_lines[0][start_col:end_col]

            code_lines[0] = code_lines[0][start_col:]
            if end_col > 0 and len(code_lines) > 1:
                code_lines[-1] = code_lines[-1][:end_col]

            return "".join(code_lines)
        except Exception:
            if hasattr(node, "body") and isinstance(node.body, cst.SimpleStatementSuite):
                return "".join(
                    self.source_lines[
                        self.get_metadata(PositionProvider, node).start.line - 1 : self.get_metadata(
                            PositionProvider, node
                        ).end.line
                    ]
                )
            return ""

    def _extract_and_save(self, node: cst.CSTNode, entity_type: str, name: str):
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

    def visit_FunctionDef(self, node: cst.FunctionDef) -> bool | None:
        if self.scope_depth == 0:
            self._extract_and_save(node, "function", node.name.value)

            return False
        return True

    def visit_ClassDef(self, node: cst.ClassDef) -> bool | None:
        if self.scope_depth == 0:
            self._extract_and_save(node, "class", node.name.value)

            return False
        return True

    def visit_Assign(self, node: cst.Assign) -> bool | None:
        if self.scope_depth == 0 and len(node.targets) == 1:
            target = node.targets[0].target
            if isinstance(target, cst.Name):
                target_name = target.value

                if re.match(r"^[A-Z_][A-Z0-9_]*$", target_name):
                    self._extract_and_save(node, "constant", target_name)
        return True

    def visit_AnnAssign(self, node: cst.AnnAssign) -> bool | None:
        if self.scope_depth == 0:
            target = node.target
            if isinstance(target, cst.Name):
                target_name = target.value
                if re.match(r"^[A-Z_][A-Z0-9_]*$", target_name):
                    self._extract_and_save(node, "constant", target_name)
        return True

    def visit_IndentedBlock(self, node: cst.IndentedBlock) -> bool | None:
        self.scope_depth += 1
        return True

    def leave_IndentedBlock(self, original_node: cst.IndentedBlock) -> None:
        self.scope_depth -= 1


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


def save_entity(entity: dict[str, Any]) -> None:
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
        tree = cst.parse_module(content)
        wrapper = MetadataWrapper(tree)
        extractor = EntityExtractor(content, path)
        wrapper.visit(extractor)
        return extractor.entities
    except cst.ParserSyntaxError:
        return []
    except Exception as e:
        print(f"Error parsing CST for {path}: {e}")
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
    except Exception:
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

    entities: list[dict[str, Any]] = []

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


def main() -> int:
    from multiprocessing import Pool, cpu_count

    print(f"Starting analysis in {Path.cwd()}...")

    if OUTPUT_DIR.exists():
        shutil.rmtree(OUTPUT_DIR)
        print(f"Cleaned previous output directory: {OUTPUT_DIR}")
    OUTPUT_DIR.mkdir(exist_ok=True)

    files_to_process: list[str] = []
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
        return 0

    print(f"Found {len(files_to_process)} relevant files/archives. Starting multiprocessing pool...")

    num_cpus = cpu_count()
    all_entities: list[dict[str, Any]] = []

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

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
