#!/data/data/com.termux/files/usr/bin/env python
import ast
import os
import sys
import sysconfig


# Imports that are only "stdlib-only" if they don't resolve to site-packages
STDLIB = sys.stdlib_module_names | {"__future__", "__main__"}


def is_stdlib_import(name):
    top = name.split(".")[0]
    return top in STDLIB


def get_imports(path):
    with open(path, "rb") as f:
        tree = ast.parse(f.read(), filename=path)
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for n in node.names:
                imports.add(n.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                imports.add(node.module)
    return imports


def has_third_party(path):
    try:
        imports = get_imports(path)
    except (SyntaxError, ValueError) as e:
        print(f"SKIP (parse error): {path}: {e}", file=sys.stderr)
        return True
    for imp in imports:
        if not is_stdlib_import(imp):
            return True
    return False


def rewrite_shebang(path):
    with open(path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    if not lines or not lines[0].startswith("#!"):
        return False
    first = lines[0]
    # Only touch env python style shebangs
    if "python" not in first:
        return False
    if "python3.11" in first:
        return False
    lines[0] = "#!/usr/bin/env python3.11\n"
    with open(path, "w", encoding="utf-8") as f:
        f.writelines(lines)
    return True


def main():
    cwd = "."
    changed = []
    for name in sorted(os.listdir(cwd)):
        if not name.endswith(".py"):
            continue
        path = os.path.join(cwd, name)
        if not os.path.isfile(path):
            continue
        if has_third_party(path):
            print(f"SKIP (3rd-party): {name}")
            continue
        if rewrite_shebang(path):
            changed.append(name)
            print(f"UPDATED: {name}")
        else:
            print(f"SKIP (no change): {name}")
    print(f"\nDone. {len(changed)} file(s) updated.")


if __name__ == "__main__":
    raise SystemExit(main())
