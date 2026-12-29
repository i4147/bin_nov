#!/data/data/com.termux/files/usr/bin/env python
"""
Scan Lua files recursively and move files with syntax errors to an
'error' subdirectory in their parent folder.

"""

from pathlib import Path

from tree_sitter import Language, Parser


def make_parser() -> Parser:
    try:
        import tspack

        return tspack.get_parser("lua")
    except (ImportError, LookupError):
        import tree_sitter_lua

        language = Language(tree_sitter_lua.language())
        return Parser(language)


def has_syntax_error(parser: Parser, source: bytes) -> bool:
    tree = parser.parse(source)

    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.is_error or node.is_missing:
            return True
        stack.extend(node.children)
    return False


def move_to_error_dir(path: Path) -> None:
    error_dir = path.parent / "error"
    error_dir.mkdir(exist_ok=True)
    target = error_dir / path.name

    if target.exists():
        i = 1
        while True:
            candidate = error_dir / f"{path.stem}_{i}{path.suffix}"
            if not candidate.exists():
                target = candidate
                break
            i += 1
    path.rename(target)
    print(f"Moved: {path} -> {target}")


def main() -> None:
    parser = make_parser()
    cwd = Path.cwd()

    for lua_file in cwd.rglob("*.lua"):
        if "error" in lua_file.parts:
            continue
        try:
            source = lua_file.read_bytes()
        except OSError as e:
            print(f"Could not read {lua_file}: {e}")
            continue

        if has_syntax_error(parser, source):
            move_to_error_dir(lua_file)
        else:
            print(f"OK: {lua_file}")


if __name__ == "__main__":
    raise SystemExit(main())
