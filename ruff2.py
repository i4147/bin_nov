#!/data/data/com.termux/files/usr/bin/env python

"""
Ruff wrapper that adds support for extensionless files.

Ruff natively only processes files with known extensions (like .py, .pyi).
This wrapper detects extensionless files that look like Python source
(e.g. scripts with a shebang, or files ruff would otherwise skip) and
passes them to ruff via --stdin-filename so ruff treats them as Python.

Usage:
    Just call this script instead of `ruff`. All args are forwarded.

    ruff-wrapper check .
    ruff-wrapper format .
    ruff-wrapper check --fix .
"""

from pathlib import Path
from typing import Any, Iterator, Sequence

# Extensions that ruff already understands (non-exhaustive but covers defaults).
KNOWN_EXTENSIONS: set[str] = {
    ".py",
    ".pyi",
    ".pyw",
    ".ipynb",
}

# Files/dirs to skip while walking.
SKIP_DIRS: set[str] = {
    ".git",
    ".hg",
    ".svn",
    ".tox",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_cache",
    "build",
    "dist",
    ".eggs",
}


def looks_like_python(path: Path) -> bool:
    """Heuristic: file has no extension and looks like Python source."""
    if path.suffix:
        return False
    try:
        if not path.is_file():
            return False
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return False

    # Shebang pointing to python
    if head.startswith(b"#!"):
        first_line = head.split(b"\n", 1)[0].lower()
        if b"python" in first_line:
            return True

    # Fallback: if it parses as python, treat it as python.
    try:
        compile(head.decode("utf-8", errors="replace"), str(path), "exec")
        return True
    except SyntaxError:
        return False
    except (UnicodeDecodeError, ValueError):
        return False


def find_extensionless_python_files(root: Path) -> Iterator[Path]:
    """Yield extensionless python-like files under root (recursively)."""
    import os

    if root.is_file():
        if looks_like_python(root):
            yield root
        return

    for dirpath, dirnames, filenames in os.walk(root):
        # prune skip dirs in-place
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            p = Path(dirpath) / name
            if looks_like_python(p):
                yield p


def split_targets(args: list[Any]) -> tuple[list[Any], list[Any]]:
    """
    Split args into:
      - ruff_args: args to pass straight to ruff (minus our extensionless targets)
      - ext_files: extensionless python files we need to handle manually
    """
    ruff_args = []
    ext_files = []
    # ruff subcommands that accept paths as positionals
    path_taking_subcommands = {"check", "format", "rule", "clean", "config"}

    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("-"):
            # Option that may take a value; forward as-is. We can't easily know
            # arity, so just forward the flag and let ruff handle it. If the next
            # token is a path it will be considered separately.
            ruff_args.append(a)
            i += 1
            continue

        p = Path(a)
        if p.exists():
            if p.is_dir():
                # Keep dir in ruff args AND collect extless files under it
                ruff_args.append(a)
                for f in find_extensionless_python_files(p):
                    ext_files.append(f)
                i += 1
                continue
            elif p.suffix in KNOWN_EXTENSIONS:
                ruff_args.append(a)
                i += 1
                continue
            elif not p.suffix and looks_like_python(p):
                # extensionless python file: handle via stdin
                ext_files.append(p)
                i += 1
                continue
            else:
                # Unknown file type; pass through (ruff will decide)
                ruff_args.append(a)
                i += 1
                continue
        else:
            # Could be a glob, subcommand, or non-existing path. Pass through.
            ruff_args.append(a)
            i += 1

    return ruff_args, ext_files


def determine_subcommand(args: list[Any]):
    for a in args:
        if not a.startswith("-"):
            return a
    return None


def run_ruff(args: list[Any]) -> int:
    import subprocess

    return subprocess.run(["ruff", *args]).returncode


def handle_extensionless(subcommand: str, ext_files: Sequence[Path], extra_args: list[Any]) -> int:
    """
    For each extensionless file, invoke ruff with --stdin-filename so ruff
    applies all normal behavior (format / check --fix / etc.). If the
    subcommand is `format`, we capture stdout and rewrite the file.
    If the subcommand is `check` (possibly with --fix), we run the same way,
    letting ruff's own fix behavior apply via --fix and write-back.
    """
    import os
    import subprocess
    import sys

    rc = 0
    for f in ext_files:
        content = f.read_text(encoding="utf-8", errors="surrogateescape")

        if subcommand == "format":
            # ruff format reads stdin, writes formatted to stdout
            proc = subprocess.run(
                ["ruff", "format", "--stdin-filename", str(f), *extra_args],
                input=content,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="surrogateescape",
            )
            if proc.returncode != 0:
                sys.stderr.write(proc.stderr)
                rc = proc.returncode
                continue
            if proc.stdout != content:
                f.write_text(proc.stdout, encoding="utf-8", errors="surrogateescape")
        else:
            # check (with or without --fix) -- use --stdin-filename.
            # NOTE: ruff's --fix on stdin cannot write back, so we emulate by
            # capturing ruff's --fix output when it is requested.
            # Easiest: use `--fix-only` semantics via format-like capture is
            # complicated; instead run with --fix and `--diff` is not a thing.
            # Pragmatic approach: run check with --fix on a temp copy that has
            # the desired filename, then copy back.
            import tempfile

            with tempfile.NamedTemporaryFile(
                "w",
                suffix=".py",
                delete=False,
                encoding="utf-8",
                errors="surrogateescape",
            ) as tmp:
                tmp.write(content)
                tmp_path = tmp.name
            try:
                # find the subcommand args after the subcommand itself
                idx = extra_args.index(subcommand) if subcommand in extra_args else -1
                post = extra_args[idx + 1 :] if idx >= 0 else extra_args
                proc = subprocess.run(
                    ["ruff", subcommand, *post, tmp_path],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="surrogateescape",
                )
                sys.stderr.write(proc.stderr)
                if proc.returncode != 0 and proc.returncode != 1:
                    rc = proc.returncode
                # If --fix was requested, copy the (possibly fixed) tmp back.
                if "--fix" in extra_args or "--unsafe-fixes" in extra_args:
                    new_content = Path(tmp_path).read_text(encoding="utf-8", errors="surrogateescape")
                    if new_content != content:
                        f.write_text(new_content, encoding="utf-8", errors="surrogateescape")
            finally:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
    return rc


def main() -> None:
    import os
    import sys

    args = sys.argv[1:]
    if not args:
        os.execvp("ruff", ["ruff"])

    subcommand = determine_subcommand(args)
    if subcommand not in {"check", "format"}:
        # Not a subcommand that touches python source; forward verbatim.
        os.execvp("ruff", ["ruff", *args])

    ruff_args, ext_files = split_targets(args)

    rc = 0
    # Run ruff normally on non-extensionless targets
    if len(ruff_args) > 1 or (ruff_args and ruff_args[0] == subcommand and len(ruff_args) > 1):
        # Only run if we still have actual targets beyond the subcommand.
        has_targets = any(not a.startswith("-") and a != subcommand for a in ruff_args)
        if has_targets:
            rc = run_ruff(ruff_args)

    if ext_files:
        rc2 = handle_extensionless(subcommand, ext_files, ruff_args)
        rc = rc or rc2

    sys.exit(rc)


if __name__ == "__main__":
    main()
