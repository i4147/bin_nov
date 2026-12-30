#!/data/data/com.termux/files/usr/bin/env python
import argparse
from fnmatch import fnmatchcase
import io
import os
import pathlib
from pathlib import Path
import re
import sys
import tokenize
import warnings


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


RED = "\033[91m"
CYAN = "\033[96m"
RESET = "\033[0m"


def check_and_fix_file(args):
    filepath_str, fix = args
    filepath = pathlib.Path(filepath_str)

    try:
        with open(filepath, "r", encoding="utf-8") as f:
            source_text = f.read()
    except Exception as e:
        return (filepath_str, False, [f"{RED}Error reading {filepath_str}: {e}{RESET}"], None)

    has_warning = False
    has_syntax_error = False

    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always", SyntaxWarning)
        try:
            compile(source_text, str(filepath), "exec")
        except SyntaxError:
            has_syntax_error = True
        except Exception:
            pass

        has_warning = any("invalid escape sequence" in str(warn.message) for warn in w)

    if not has_warning and not has_syntax_error:
        return filepath_str, False, [], None

    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source_text).readline))
    except tokenize.TokenError:
        pass

    issues = []
    replacements = []

    for tok in tokens:
        if tok.type == tokenize.STRING:
            with warnings.catch_warnings(record=True) as w2:
                warnings.simplefilter("always", SyntaxWarning)
                try:
                    compile(tok.string, "<string>", "eval")
                except Exception:
                    pass

                if any("invalid escape sequence" in str(warn.message) for warn in w2):
                    m = re.match(r'^([a-zA-Z_]*)(["\'].*)$', tok.string, re.DOTALL)
                    if m:
                        prefix = m.group(1)
                        rest = m.group(2)

                        if "r" not in prefix.lower():
                            prefix = prefix.replace("u", "").replace("U", "")
                            new_string = prefix + "r" + rest

                            replacements.append((tok.start[0], tok.start[1], tok.end[0], tok.end[1], new_string))
                            issues.append((tok.start[0], tok.string, new_string))

    if not issues:
        return filepath_str, False, [], None

    lines = source_text.splitlines(keepends=True)
    output = []
    output.append(f"{CYAN}File: {filepath}{RESET}")

    issue_lines = sorted(list(set(line_num for line_num, _, _ in issues)))
    for lineno in issue_lines:
        idx = lineno - 1

        if idx - 1 >= 0:
            output.append(f"  {idx}: {lines[idx - 1].rstrip('\n')}")

        output.append(f"{RED}> {idx + 1}: {lines[idx].rstrip('\n')}{RESET}")

        if idx + 1 < len(lines):
            output.append(f"  {idx + 2}: {lines[idx + 1].rstrip('\n')}")

        output.append("-" * 40)

    new_content = None
    if fix and replacements:
        replacements.sort(key=lambda x: (x[0], x[1]), reverse=True)
        text_lines = source_text.splitlines(keepends=True)

        for r_start, c_start, r_end, c_end, new_string in replacements:
            r1 = r_start - 1
            r2 = r_end - 1

            if r1 == r2:
                line = text_lines[r1]
                text_lines[r1] = line[:c_start] + new_string + line[c_end:]
            else:
                first_line = text_lines[r1]
                last_line = text_lines[r2]
                text_lines[r1] = first_line[:c_start] + new_string + last_line[c_end:]

                for i in range(r2, r1, -1):
                    del text_lines[i]

        new_content = "".join(text_lines)

    return filepath_str, True, output, new_content


def main():
    import multiprocessing as mp

    parser = argparse.ArgumentParser(
        description="Recursively find and fix 'invalid escape sequence' SyntaxWarnings in Python code."
    )
    parser.add_argument(
        "-w", "--write", action="store_true", help="Update inplace in -a mode to fix issues (convert to raw regex)"
    )
    parser.add_argument("path", nargs="?", default=".", help="Directory to scan (default: current directory)")
    args = parser.parse_args()

    base_path = pathlib.Path(args.path)

    if base_path.is_file():
        files = [base_path]
    else:
        files = [
            f
            for f in rglob(base_path, "*.py")
            if not any(part.startswith(".") for part in f.parts[:-1])
            and "venv" not in f.parts
            and "__pycache__" not in f.parts
        ]

    if not files:
        print("No Python files found.")
        sys.exit(0)

    tasks = [(str(f), args.write) for f in files]

    with mp.Pool(8) as pool:
        for filepath_str, has_issues, output_lines, new_content in pool.imap_unordered(check_and_fix_file, tasks):
            if has_issues:
                for line in output_lines:
                    print(line)

                if args.write and new_content is not None:
                    try:
                        with open(filepath_str, "w", encoding="utf-8") as f:
                            f.write(new_content)
                        print(f"{CYAN}Fixed inplace: {filepath_str}{RESET}\n")
                    except Exception as e:
                        print(f"{RED}Failed to write {filepath_str}: {e}{RESET}\n")


if __name__ == "__main__":
    raise SystemExit(main())
