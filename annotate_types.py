#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a LibCST-based CLI that adds type annotations to a Python source file by applying a .pyi stub, generating the stub with stubgen when absent, validating syntax, and updating the file in place.

## Goal
Given a .py file, produce a type-annotated version of it: take type information from a .pyi stub (an explicit one, or <file>.pyi beside the target; if the default stub is missing, generate it by running mypy's stubgen), apply the stub to the source with LibCST's ApplyTypeAnnotationsVisitor codemod, verify the result still parses, and rewrite the file atomically. Intended for Termux single-file workflows; requires the third-party packages libcst and mypy (stubgen).

## Interface
- class TypeshedSanitizer(cst.CSTTransformer): stub normalizer. In an ImportFrom whose module is _typeshed, replace the whole statement with an ImportFrom of typing importing only Any. In a plain Import, rewrite any _typeshed alias to typing. An Attribute _typeshed.Incomplete becomes typing.Any, and any bare Name "Incomplete" becomes "Any". All other nodes pass through unchanged.
- sanitize_stub_cst(stub_cst: cst.Module) -> cst.Module: visit the stub with TypeshedSanitizer.
- generate_stub(py_path: Path, output_stub_path: Path, verbose: bool = False) -> None: run "[sys.executable, -c, from mypy.stubgen import main; main(), --include-private, --include-docstrings, -o, <temp dir>, str(py_path)]" capturing output, check=False. Failure modes, all RuntimeError: subprocess could not start ("Failed to execute stubgen: {e}"); nonzero exit ("stubgen failed with exit code {rc}:" plus stripped stderr or stdout); no .pyi produced ("stubgen finished but no .pyi file was generated in output directory. Output: ..."). The stub whose stem equals the source stem is chosen, else the first found; output_stub_path's parent is created and the stub copied there with shutil.copyfile. The temp directory is removed afterwards. Verbose prints "[*] Generating stub for '{name}' using stubgen..." before and "[+] Created stub file at: {path}" after.
- apply_type_annotations(source_code: str, stub_code: str, overwrite_existing: bool = True, use_future_annotations: bool = False) -> str: parse source and stub with cst.parse_module (unparseable input raises ValueError "Failed to parse source file with LibCST: {e}" or the stub equivalent); sanitize the stub; build a fresh CodemodContext and store the stub in it via ApplyTypeAnnotationsVisitor.store_stub_in_context with the two boolean options forwarded; transform the source module and return its code.
- validate_python_code(code: str, filename: str) -> None: ast.parse; on SyntaxError raise SyntaxError("Resulting code has invalid Python syntax at line {lineno}, column {offset}: {msg}" plus a "Code snippet:" section containing the offending line).
- compute_diff(original: str, modified: str, filename: str) -> str: difflib.unified_diff with fromfile "{filename} (original)" and tofile "{filename} (annotated)".
- annotate_file(target_file: str | Path, stub_file: str | Path | None = None, overwrite_existing: bool = True, use_future_annotations: bool = False, dry_run: bool = False, show_diff: bool = False, verbose: bool = True) -> tuple[bool, str]: returns (changed, annotated code). Validation of inputs: missing target -> FileNotFoundError("Target file does not exist: {resolved}"); a directory -> IsADirectoryError("Target path is not a file: {resolved}"); extension other than .py -> ValueError("Target file must have a .py extension, got: {name}"); an explicitly given stub that is not a file -> FileNotFoundError("Specified stub file does not exist: {resolved}"). Default stub is target.with_suffix(".pyi"); if it does not exist it is generated first.
- main() -> int.
CLI: argparse with RawDescriptionHelpFormatter and a description explaining the workflow. Positional file ("Path to the .py source file to annotate"). Flags: -s/--stub-file default None; --no-overwrite store_true (do not overwrite existing annotations); --future-annotations store_true (enable from __future__ import annotations support); -d/--diff store_true; -n/--dry-run store_true; -q/--quiet store_true (suppress non-error output). main calls annotate_file with overwrite_existing = not --no-overwrite and verbose = not --quiet, returns 0 on success; any exception prints "Error: {e}" to stderr and returns 1. Entry raises SystemExit(main()).

## Behavior and Invariants
- The annotated result must parse both before (input sanity) and after (transformation sanity) via ast.parse; a post-transform SyntaxError aborts the update, never leaving corrupt output.
- Update is atomic: write the annotated code to "<target>.py.tmp" (target with suffix replaced to .py.tmp), then os-style replace onto the target; if any step fails the temp file is deleted and OSError("Failed to write updated file: {e}") is raised. A changed file in normal mode prints "[+] Successfully updated '{path}' in-place with type annotations."; dry run prints "[*] [Dry Run] '{path}' would be updated in-place." and writes nothing; unchanged code prints "[*] No annotation changes needed for '{path}'."
- Diff printing: the unified diff is computed when --diff is set or (verbose and the code changed), but it is only printed when --diff is set, framed by 60-character "="-separators and a "DIFF:" header.
- All reads use UTF-8. The function never mutates the stub; annotation application is pure on the source text until the atomic write.
- Exit codes: 0 success (including dry run and no-change), 1 on any error with the message on stderr; no tracebacks in CLI mode.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python. Include from __future__ import annotations.
- Stdlib: argparse, ast, difflib, fnmatch, os, pathlib, shutil, subprocess, sys, tempfile. Third-party: libcst imported at module top as cst; libcst.codemod (CodemodContext) and libcst.codemod.visitors (ApplyTypeAnnotationsVisitor) imported lazily inside apply_type_annotations; mypy is required at runtime only through stubgen invoked via subprocess.
- Design decisions to keep: LibCST (formatting-preserving) over regex/text rewriting; stub sanitization for _typeshed/Incomplete before application; stubgen run in a TemporaryDirectory and the matching .pyi copied out; validate-parse-write-validate ordering; temp-file-plus-replace atomic update.
"""

from __future__ import annotations
import argparse
import ast
import difflib
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import libcst as cst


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


class TypeshedSanitizer(cst.CSTTransformer):
    def leave_ImportFrom(self, original_node: cst.ImportFrom, updated_node: cst.ImportFrom) -> cst.CSTNode:
        if original_node.module and cst.helpers.get_full_name_for_node(original_node.module) == "_typeshed":
            return cst.ImportFrom(module=cst.Name("typing"), names=[cst.ImportAlias(name=cst.Name("Any"))])
        return updated_node

    def leave_Import(self, original_node: cst.Import, updated_node: cst.Import) -> cst.CSTNode:
        names = []
        for alias in original_node.names:
            if cst.helpers.get_full_name_for_node(alias.name) == "_typeshed":
                names.append(alias.with_changes(name=cst.Name("typing")))
            else:
                names.append(alias)
        return updated_node.with_changes(names=names)

    def leave_Attribute(self, original_node: cst.Attribute, updated_node: cst.Attribute) -> cst.CSTNode:
        if (
            isinstance(original_node.value, cst.Name) and original_node.value.value == "_typeshed"
        ) and original_node.attr.value == "Incomplete":
            return cst.Attribute(value=cst.Name("typing"), attr=cst.Name("Any"))
        return updated_node

    def leave_Name(self, original_node: cst.Name, updated_node: cst.Name) -> cst.CSTNode:
        if original_node.value == "Incomplete":
            return cst.Name("Any")
        return updated_node


def sanitize_stub_cst(stub_cst: cst.Module) -> cst.Module:
    return stub_cst.visit(TypeshedSanitizer())


def generate_stub(py_path: Path, output_stub_path: Path, verbose: bool = False) -> None:
    if verbose:
        print(f"[*] Generating stub for '{py_path.name}' using stubgen...")
    with tempfile.TemporaryDirectory() as tmp_out_dir:
        cmd = [
            sys.executable,
            "-c",
            "from mypy.stubgen import main; main()",
            "--include-private",
            "--include-docstrings",
            "-o",
            tmp_out_dir,
            str(py_path),
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        except Exception as e:
            raise RuntimeError(f"Failed to execute stubgen: {e}") from e
        if result.returncode != 0:
            error_msg = result.stderr.strip() or result.stdout.strip()
            raise RuntimeError(f"stubgen failed with exit code {result.returncode}:\n{error_msg}")
        generated_stubs = list(rglob(Path(tmp_out_dir), "*.pyi"))
        if not generated_stubs:
            raise RuntimeError(
                f"stubgen finished but no .pyi file was generated in output directory. Output: {result.stdout.strip()}"
            )
        target_stub = next((s for s in generated_stubs if s.stem == py_path.stem), generated_stubs[0])
        output_stub_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(target_stub, output_stub_path)
    if verbose:
        print(f"[+] Created stub file at: {output_stub_path}")


def apply_type_annotations(
    source_code: str, stub_code: str, overwrite_existing: bool = True, use_future_annotations: bool = False
) -> str:
    from libcst.codemod import CodemodContext
    from libcst.codemod.visitors import ApplyTypeAnnotationsVisitor

    try:
        source_cst = cst.parse_module(source_code)
    except Exception as e:
        raise ValueError(f"Failed to parse source file with LibCST: {e}") from e
    try:
        stub_cst = cst.parse_module(stub_code)
    except Exception as e:
        raise ValueError(f"Failed to parse stub file with LibCST: {e}") from e
    stub_cst = sanitize_stub_cst(stub_cst)
    context = CodemodContext()
    ApplyTypeAnnotationsVisitor.store_stub_in_context(
        context=context,
        stub=stub_cst,
        overwrite_existing_annotations=overwrite_existing,
        use_future_annotations=use_future_annotations,
    )
    transformer = ApplyTypeAnnotationsVisitor(context)
    annotated_cst = transformer.transform_module(source_cst)
    return annotated_cst.code


def validate_python_code(code: str, filename: str) -> None:
    try:
        ast.parse(code, filename=filename)
    except SyntaxError as e:
        raise SyntaxError(
            f"Resulting code has invalid Python syntax at line {e.lineno}, column {e.offset}: {e.msg}\n"
            f"Code snippet:\n{e.text}"
        ) from e


def compute_diff(original: str, modified: str, filename: str) -> str:
    diff = difflib.unified_diff(
        original.splitlines(keepends=True),
        modified.splitlines(keepends=True),
        fromfile=f"{filename} (original)",
        tofile=f"{filename} (annotated)",
    )
    return "".join(diff)


def annotate_file(
    target_file: str | Path,
    stub_file: str | Path | None = None,
    overwrite_existing: bool = True,
    use_future_annotations: bool = False,
    dry_run: bool = False,
    show_diff: bool = False,
    verbose: bool = True,
) -> tuple[bool, str]:
    py_path = Path(target_file).resolve()
    if not py_path.exists():
        raise FileNotFoundError(f"Target file does not exist: {py_path}")
    if not py_path.is_file():
        raise IsADirectoryError(f"Target path is not a file: {py_path}")
    if py_path.suffix != ".py":
        raise ValueError(f"Target file must have a .py extension, got: {py_path.name}")
    if stub_file is not None:
        stub_path = Path(stub_file).resolve()
        if not stub_path.is_file():
            raise FileNotFoundError(f"Specified stub file does not exist: {stub_path}")
    else:
        stub_path = py_path.with_suffix(".pyi")
        if not stub_path.is_file():
            generate_stub(py_path, stub_path, verbose=verbose)
    original_code = py_path.read_text(encoding="utf-8")
    stub_code = stub_path.read_text(encoding="utf-8")
    validate_python_code(original_code, filename=str(py_path))
    annotated_code = apply_type_annotations(
        source_code=original_code,
        stub_code=stub_code,
        overwrite_existing=overwrite_existing,
        use_future_annotations=use_future_annotations,
    )
    validate_python_code(annotated_code, filename=str(py_path))
    is_changed = annotated_code != original_code
    if show_diff or (verbose and is_changed):
        diff_text = compute_diff(original_code, annotated_code, str(py_path))
        if diff_text and show_diff:
            print("\n" + "=" * 60)
            print("DIFF:")
            print("=" * 60)
            print(diff_text, end="")
            print("=" * 60 + "\n")
    if is_changed:
        if not dry_run:
            temp_file = py_path.with_suffix(".py.tmp")
            try:
                temp_file.write_text(annotated_code, encoding="utf-8")
                temp_file.replace(py_path)
            except Exception as e:
                if temp_file.exists():
                    temp_file.unlink()
                raise OSError(f"Failed to write updated file: {e}") from e
            if verbose:
                print(f"[+] Successfully updated '{py_path}' in-place with type annotations.")
        else:
            if verbose:
                print(f"[*] [Dry Run] '{py_path}' would be updated in-place.")
    else:
        if verbose:
            print(f"[*] No annotation changes needed for '{py_path}'.")
    return is_changed, annotated_code


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Add type annotations to a Python (.py) file using its .pyi stub file and LibCST.\n"
            "If the stub file does not exist beside the original file, it is created using stubgen.\n"
            "Updates the file in-place after validating syntax with ast.parse."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("file", help="Path to the .py source file to annotate (input=sys.argv[1]).")
    parser.add_argument(
        "-s",
        "--stub-file",
        default=None,
        help="Path to custom .pyi stub file (defaults to <file>.pyi beside the target file).",
    )
    parser.add_argument(
        "--no-overwrite", action="store_true", help="Do not overwrite existing type annotations in the source code."
    )
    parser.add_argument(
        "--future-annotations", action="store_true", help="Enable 'from __future__ import annotations' support."
    )
    parser.add_argument("-d", "--diff", action="store_true", help="Show unified diff of modifications.")
    parser.add_argument(
        "-n", "--dry-run", action="store_true", help="Simulate the transformation without modifying the file."
    )
    parser.add_argument("-q", "--quiet", action="store_true", help="Suppress output messages except errors.")
    args = parser.parse_args()
    try:
        annotate_file(
            target_file=args.file,
            stub_file=args.stub_file,
            overwrite_existing=not args.no_overwrite,
            use_future_annotations=args.future_annotations,
            dry_run=args.dry_run,
            show_diff=args.diff,
            verbose=not args.quiet,
        )
        return 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
