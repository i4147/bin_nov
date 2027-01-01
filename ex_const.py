#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a tool that harvests uppercase module-level constant assignments from every Python file under the current directory and generates a consolidated constants file, hashing files with xxhash and parallelizing with joblib.

## Goal
Scan all .py files below the working directory, extract module-level ALL-CAPS constants (source-preserving via ast.unparse), deduplicate identical files by content hash, and write output/const.py: executable "NAME = value" lines each preceded by a "# Type: ..." comment. Errors are logged to output/error.log.

## Interface
- OUTPUT_DIR = Path("output"), OUTPUT_FILE = OUTPUT_DIR / "const.py", LOG_FILE = OUTPUT_DIR / "error.log". At import time: OUTPUT_DIR created (exist_ok) and logging configured (default handlers removed; LOG_FILE handler, level ERROR, format "{time:YYYY-MM-DD HH:mm:ss,SSS} - {level} - {message}").
- get_file_hash(path): xxh64 hex digest over the file read in fixed-size binary chunks.
- extract_constants(path) -> list[(name, source, type_name)]: ast.walk over the parsed file; ast.Assign whose targets are all Names and whose value is a Constant contributes (target.id, ast.unparse(value), type of the literal) for every all-uppercase target; ast.AnnAssign with a Name target and a value contributes the same, typed with the literal's type name or "unknown" when the value is not a Constant. SyntaxError logs "Syntax error in {path}: {e}"; other exceptions log "Error processing {path}: {e}"; the list (possibly empty) is returned in walk order.
- process_file(path) -> (hash, constants).
- main() -> None, exit 0.

## Behavior & Invariants
- No .py files: prints "No Python files found in the current directory." and returns.
- Files are processed with joblib.Parallel(n_jobs=-1).
- Results are grouped by file hash, so identical files contribute once; within a hash, a repeated (name, value) pair only refreshes its stored type. The final list is sorted by constant name; identical "NAME = value" lines are written once. const.py starts with "# Automatically generated constants file" and "# Based on files in the current directory", then per constant a "# Type: {ctype}" line, the assignment, and a blank line.
- Closing prints: "Found {n} Python files. Processing...", "Successfully extracted {n} unique constants to {OUTPUT_FILE}", and "Errors logged to {LOG_FILE}" when the log exists.

## Known Issues
- The source used an undefined CHUNK_SIZE in get_file_hash and called an undefined get_pyfiles in main (both NameError). Fixed behavior: define a chunk-size constant (e.g. 65536) for hashed reads, and collect candidates with a recursive *.py glob of the current directory.

## Constraints
- ; no __future__ import. stdlib: ast, operator, pathlib.
- Third-party: loguru (configured as above), xxhash.xxh64 (lazy in get_file_hash), joblib.Parallel and delayed (lazy in main).
- Entry: raise SystemExit(main()).
"""

import ast
import operator
from pathlib import Path

from dh import get_pyfiles
from loguru import logger

CHUNK_SIZE = 1024 * 1024


OUTPUT_DIR = Path("output")
OUTPUT_FILE = OUTPUT_DIR / "const.py"
LOG_FILE = OUTPUT_DIR / "error.log"
OUTPUT_DIR.mkdir(exist_ok=True)
logger.remove()
logger.add(LOG_FILE, level="ERROR", format="{time:YYYY-MM-DD HH:mm:ss,SSS} - {level} - {message}")


def get_file_hash(path):
    from xxhash import xxh64

    hasher = xxh64()
    with Path(path).open("rb") as f:
        while chunk := f.read(CHUNK_SIZE):
            hasher.update(chunk)
    return hasher.hexdigest()


def extract_constants(path):
    constants = []
    try:
        with Path(path).open("r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                is_simple_assign = all(isinstance(t, ast.Name) for t in node.targets)
                if is_simple_assign and isinstance(node.value, ast.Constant):
                    for target in node.targets:
                        const_name = target.id
                        if const_name.isupper():
                            const_value = ast.unparse(node.value)
                            const_type = type(node.value.value).__name__
                            constants.append((const_name, const_value, const_type))
            elif isinstance(node, ast.AnnAssign):
                if isinstance(node.target, ast.Name) and node.value is not None:
                    if node.target.id.isupper():
                        const_name = node.target.id
                        const_value = ast.unparse(node.value)
                        const_type = (
                            type(node.value.value).__name__ if isinstance(node.value, ast.Constant) else "unknown"
                        )
                        constants.append((const_name, const_value, const_type))
    except SyntaxError as e:
        logger.error(f"Syntax error in {path}: {e}")
    except Exception as e:
        logger.error(f"Error processing {path}: {e}")
    return constants


def process_file(path):
    file_hash = get_file_hash(path)
    Path(path)
    constants = extract_constants(path)
    return file_hash, constants


def main():
    from joblib import Parallel, delayed

    cwd = Path.cwd()
    python_files = list(get_pyfiles(cwd))
    if not python_files:
        print("No Python files found in the current directory.")
        return
    print(f"Found {len(python_files)} Python files. Processing...")
    results = Parallel(n_jobs=-1)(delayed(process_file)(f) for f in python_files)
    processed_hashes = set()
    all_constants_by_hash = {}
    for file_hash, constants in results:
        if constants is None:
            continue
        if file_hash not in processed_hashes:
            processed_hashes.add(file_hash)
            for name, value, ctype in constants:
                if file_hash not in all_constants_by_hash:
                    all_constants_by_hash[file_hash] = []
                found = False
                for idx, (existing_name, existing_value, _existing_type) in enumerate(all_constants_by_hash[file_hash]):
                    if existing_name == name and existing_value == value:
                        all_constants_by_hash[file_hash][idx] = name, value, ctype
                        found = True
                        break
                if not found:
                    all_constants_by_hash[file_hash].append((name, value, ctype))
    final_constants = []
    for file_hash, const_list in all_constants_by_hash.items():
        final_constants.extend(const_list)
    final_constants.sort(key=operator.itemgetter(0))
    with Path(OUTPUT_FILE).open("w", encoding="utf-8") as f:
        f.write("# Automatically generated constants file\n")
        f.write("# Based on files in the current directory\n\n")
        written_consts = set()
        for name, value, ctype in final_constants:
            constant_line = f"{name} = {value}"
            if constant_line not in written_consts:
                f.write(f"# Type: {ctype}\n")
                f.write(f"{constant_line}\n\n")
                written_consts.add(constant_line)
    print(f"Successfully extracted {len(written_consts)} unique constants to {OUTPUT_FILE}")
    if LOG_FILE.exists():
        print(f"Errors logged to {LOG_FILE}")


if __name__ == "__main__":
    raise SystemExit(main())
