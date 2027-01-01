#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Harvest every top-level import statement from the Python files of the current directory into one sorted file under ~/tmp/output.

## Interface
Module constants: OUTPUT_DIR = Path.home() / "tmp" / "output"; parser = a tree_sitter Parser configured for Python; VALID = {"import_statement", "import_from_statement"}.
Language setup: try tspack.get_language("python"); on ImportError or LookupError fall back to Language(tree_sitter_python.language()).
- def process_file(path): read the file as bytes, parse it with the shared parser, and return the decoded source text of each direct child of the syntax-tree root whose node type is in VALID (the import lines).
- def main() -> None.
Third-party: tree_sitter (Language, Parser); tspack or tree_sitter_python for the grammar. dh: get_files(root, ext=[...]), mpf (parallel map), unique_path(path) returns a non-conflicting variant when the path exists.

## Behavior
Collect .py files of the cwd via get_files and parse them in parallel. Concatenate the collected import statements, dropping relative imports (those starting with "from .") and duplicates, sort them, and write them joined by newlines in UTF-8 to OUTPUT_DIR / "{cwd.name}_importz.py"; when that name exists, unique_path supplies a free variant. Print "done." at the end. Files with no imports contribute nothing.

## Constraints
; from __future__ import annotations; stdlib pathlib; dh.get_files, dh.mpf, dh.unique_path; tree_sitter plus the grammar package as above. Exit 0.
"""

from __future__ import annotations
from pathlib import Path

from dh import get_files, mpf, unique_path
from tree_sitter import Language, Parser


try:
    import tspack

    _LANGUAGE = tspack.get_language("python")
except (ImportError, LookupError):
    import tree_sitter_python as tsp

    _LANGUAGE = Language(tsp.language())

OUTPUT_DIR = Path.home() / "tmp" / "output"
parser = Parser()
parser.language = _LANGUAGE
VALID = {"import_statement", "import_from_statement"}


def process_file(path):
    path = Path(path)
    src = path.read_bytes()
    tree = parser.parse(src)
    root = tree.root_node
    return [src[node.start_byte : node.end_byte].decode() for node in root.children if node.type in VALID]


def main() -> None:
    cwd = Path.cwd()
    outfile = OUTPUT_DIR / f"{cwd.name}_importz.py"
    if outfile.exists():
        outfile = unique_path(outfile)
    all_imports = []
    files = get_files(cwd, ext=[".py"])
    results = mpf(process_file, files)
    for imports in results:
        if imports:
            for k in imports:
                if not k.startswith("from .") and k not in all_imports:
                    all_imports.append(k)
    all_imports = sorted(set(all_imports))
    outfile.write_text("\n".join(all_imports), encoding="utf-8")
    print("done.")


if __name__ == "__main__":
    raise SystemExit(main())
