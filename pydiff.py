#!/data/data/com.termux/files/usr/bin/env python

"""Compare two Python files: shared/unique functions, classes, constants, and lines."""

import sys


def is_constant_name(name: str) -> bool:
    """A constant is a name whose letters are all uppercase, e.g. MAX_SIZE or _DEBUG."""
    stripped = name.strip("_")
    return bool(stripped) and stripped.isupper()


def extract_symbols(source: str, filename: str) -> dict[str, set[str]]:
    """Collect top-level functions, classes, and constants from Python source."""
    import ast

    tree = ast.parse(source, filename=filename)
    symbols = {"functions": set(), "classes": set(), "constants": set()}

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbols["functions"].add(node.name)
        elif isinstance(node, ast.ClassDef):
            symbols["classes"].add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and is_constant_name(target.id):
                    symbols["constants"].add(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if is_constant_name(node.target.id):
                symbols["constants"].add(node.target.id)

    return symbols


def significant_lines(source: str) -> set[str]:
    """Unique, stripped, non-blank, non-comment lines."""
    lines = set()
    for line in source.splitlines():
        text = line.strip()
        if text and not text.startswith("#"):
            lines.add(text)
    return lines


def load_file(path: str) -> str:
    from pathlib import Path

    file_path = Path(path)
    if file_path.suffix != ".py":
        raise ValueError(f"'{path}' is not a .py file")
    if not file_path.is_file():
        raise FileNotFoundError(f"'{path}' does not exist")
    return file_path.read_text(encoding="utf-8")


def compare(path1: str, path2: str) -> None:
    src1 = load_file(path1)
    src2 = load_file(path2)

    sym1 = extract_symbols(src1, path1)
    sym2 = extract_symbols(src2, path2)

    print(f"Comparing:\n  A: {path1}\n  B: {path2}\n")

    print("Symbols (top-level):")
    for category in ("functions", "classes", "constants"):
        a, b = sym1[category], sym2[category]
        common = a & b
        only_a = a - b
        only_b = b - a
        print(f"  {category.capitalize()}:")
        print(f"    common:       {len(common)}")
        print(f"    only in A:    {len(only_a)}")
        print(f"    only in B:    {len(only_b)}")
        if common:
            print(f"    names common: {', '.join(sorted(common))}")
    print()

    lines1 = significant_lines(src1)
    lines2 = significant_lines(src2)
    print("Lines (unique, non-blank, non-comment):")
    print(f"  common:       {len(lines1 & lines2)}")
    print(f"  only in A:    {len(lines1 - lines2)}")
    print(f"  only in B:    {len(lines2 - lines1)}")


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Compare two Python files.")
    parser.add_argument("file1", help="first .py file")
    parser.add_argument("file2", help="second .py file")
    args = parser.parse_args()

    try:
        compare(args.file1, args.file2)
    except (ValueError, FileNotFoundError, SyntaxError, UnicodeDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
