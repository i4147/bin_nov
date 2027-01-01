#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement batch_annotate, a Termux CLI tool that batch-adds type annotations to Python files from sibling .pyi stubs using LibCST, or strips all annotations and `# type:` comments using tree-sitter, with dry-run, diff, backup, atomic writes, and multiprocess execution.

## Goal

A command-line utility for Android/Termux that operates on .py files in two modes:
- annotate (default): add type annotations to each target file using a .pyi stub (sibling file with .pyi suffix, or one custom stub via --stub-file for a single input). Implemented on top of LibCST's ApplyTypeAnnotationsVisitor so formatting is preserved.
- remove (--remove/--strip): delete every type annotation (parameters, return types including the preceding arrow or colon, variable annotations) and every trailing `# type:` comment, byte-exactly, without needing stubs. Implemented with a tree-sitter Python parse.

Typical invocation: `batch_annotate -r -b path/to/pkg` or `batch_annotate file.py`. Exit code conveys overall success; per-file failures never abort the run.

## Interface

Module-level API (signatures are the contract):
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive fnmatch glob built on os.scandir; never follows symlinks; skips common heavy directories; a pattern containing "/" delegates to Path.rglob.
- sanitize_stub_cst(stub_cst: cst.Module) -> cst.Module: apply TypeshedSanitizer to a parsed stub.
- apply_type_annotations(source_code: str, stub_code: str, overwrite_existing: bool = True, use_future_annotations: bool = False) -> str: parse both with cst.parse_module, sanitize the stub, run ApplyTypeAnnotationsVisitor with the stub stored in a fresh CodemodContext; raise ValueError with a "Failed to parse source file with LibCST: ..." / "Failed to parse stub file with LibCST: ..." message on parse failure.
- strip_annotations_from_bytes(src_bytes: bytes, path: Path) -> tuple[bytes, list[str], Optional[str]]: return (new bytes, warnings, error); error is set only on tree-sitter parse failure.
- validate_python_code(code: str, filename: str) -> None: ast.parse or raise SyntaxError with "Invalid Python syntax at line L, col C: msg".
- compute_diff(original: str, modified: str, filename: str) -> str: difflib.unified_diff joined; headers are "<filename> (original)" and "<filename> (modified)".
- process_file(path_str: str, options: Options) -> Result: full per-file pipeline (validate, transform, backup, atomic write, mypy); must be picklable-safe (top-level, Options/Result picklable).
- gather_py_files(paths: list[str]) -> list[Path]: resolve targets to a sorted, deduplicated list of absolute .py paths.
- build_parser() -> argparse.ArgumentParser and main(argv: Optional[list[str]] = None) -> int.
- TypeshedSanitizer(cst.CSTTransformer): leave_ImportFrom rewrites `from _typeshed import ...` to `from typing import Any`; leave_Import rewrites an `import _typeshed` alias to `import typing`; leave_Attribute rewrites `_typeshed.Incomplete` to `typing.Any`; leave_Name rewrites a bare `Incomplete` name to `Any`.
- Options (dataclass): dry_run=False, backup=False, show_diff=False, quiet=False, validate_compile=False, validate_mypy=False, overwrite_existing=True, use_future_annotations=False, stub_file: Optional[str] = None, remove=False.
- Result (dataclass): path: Path, changed=False, error=None, warnings: list (fresh list per instance), diff="", backup_path=None, mode="annotate".

Internal helpers to keep (names and shape): _ensure_tree_sitter, _prev_nonspace, _next_nonspace, _collect_annotation_nodes, _remove_ranges_from_bytes, _annotate_file, _strip_file, _run_cmd. Module constants: _RGLIB_SKIP_DIRS (see Constraints), TYPE_COMMENT_RE (case-insensitive regex matching an optional leading whitespace, `#`, optional spaces, `type`, `:`, and the rest of the line, anchored at line end).

CLI (prog="batch_annotate", RawDescriptionHelpFormatter):
- paths, nargs="*" — files, directories, or globs; default current directory.
- -r/--remove/--strip (store_true, dest remove; sits in a mutually exclusive group) — strip mode.
- -s/--stub-file, default None — custom stub; annotate mode, single input file only.
- --no-overwrite (store_true) — keep existing annotations.
- --future-annotations (store_true) — emit `from __future__ import annotations`.
- -b/--backup, -d/--diff, -n/--dry-run, -q/--quiet — all store_true.
- --validate-compile, --validate-mypy — store_true.
- -j/--jobs, type int, default None — worker process count.

Exit codes: 0 success (even if some files were unchanged); 1 no .py files found; 2 invalid flag combination (see below) or at least one per-file error; 3 tree-sitter could not be loaded in remove mode (RuntimeError message printed to stderr).

## Behavior & Invariants

Flag validation (each violation prints an "Error: ..." line to stderr and exits 2): --stub-file with more than one gathered file; --stub-file together with --remove; --future-annotations with --remove; --no-overwrite with --remove. In remove mode, tree-sitter must load before any work; failure exits 3.

File gathering: empty paths means ["."]. For each entry: an existing file is taken only if its suffix is .py; an existing directory is walked recursively for *.py via rglob; anything else is treated as a glob pattern relative to the current directory and matching files with .py suffix are taken. All results are Path.resolve()d, deduplicated via a set, and sorted.

Annotate mode per file: stub path is --stub-file if given else the sibling with .pyi suffix; missing stub file yields error "missing stub file: <path>". Read source and stub as UTF-8 (failure -> "read error:"/"stub read error:"). The source must pass ast.parse before transformation (error "source has invalid syntax: ...") and the annotated result must pass ast.parse after (error "result has invalid syntax: ..."). With --validate-compile the result must also pass compile(..., "exec"). changed is true only when the text differs.

Remove mode per file: read raw bytes; parse with tree-sitter Python; parse failure returns an error and leaves the file untouched. Collect every `annotation` node. For each, compute the removal start: scan backwards over spaces/tabs/CR from the node start; if the preceding two bytes are "->" start there, else if the preceding byte is ":" start there, else start at the node itself. The removal is safe when the prefix was "->" (always safe) or when the next non-space byte after the node is one of "=", ",", ")", ":". Unsafe annotations are NOT removed; instead append a warning `skipped standalone annotation at <path>:<line>: "<snippet>"` (1-based line from the node start point, snippet is the stripped source line). Independently, remove every trailing `# type:` comment line-suffix matched by TYPE_COMMENT_RE (byte ranges computed per line, undecodable lines skipped). Merge all ranges (sorted, overlapping coalesced) and delete them from the bytes in reverse order. If the result decodes as UTF-8 and (when --validate-compile or --validate-mypy is set) passes ast.parse plus compile(), changed is true. Diff is computed only when --diff is set (undecodable originals decoded with errors="replace").

Writing (both modes, skipped on error, no change, or dry-run): if --backup, shutil.copy2 to "<name>.py.bak" first; backup failure is recorded as a warning and is not fatal. Write the new content to "<name>.py.tmp", copy the original file's permission bits onto the temp file (best effort), then atomically os.replace the temp onto the target. Any failure removes the temp file and records a "write error: ..." on the result. The transformed content is computed once and reused for the write.

Concurrency: when more than one file was gathered and --jobs is not 1, run multiprocessing.Pool with processes = --jobs or min(8, len(files)) and pool.starmap process_file over (path-string, Options) pairs; otherwise process sequentially in-process.

Post-write mypy: with --validate-mypy, run [sys.executable, "-m", "mypy", "--no-incremental", <path>]; a nonzero return code appends a "mypy reported issues:" warning (stdout plus stderr), never an error.

Output: unless --quiet, print one status line per changed file ("[dry-run] would strip|annotate: <path>" under dry-run, else "stripped:" or "updated:" plus an indented "  backup: <path>" line when a backup was made) and "no-change: <path>" per unchanged file. Failed files always print "error: <path> -> <msg>" to stderr regardless of quiet. With --diff, print each changed file's diff inside "=" x 60 banner blocks headed "DIFF: <path>". Print a "Warnings:" block when warnings exist and not quiet. Always end (unless quiet) with a summary line: mode=strip|annotate processed=N changed=N no-change=N errors=N warnings=N.

Edge cases: no matching files exits 1 with "No .py files found." on stderr; explicit non-.py files error per-file ("not a .py file"); missing paths error ("file not found"); unreadable/binary input surfaces as read or parse errors without crashing.

## Constraints

Required stdlib: argparse, ast, dataclasses, difflib, fnmatch (fnmatchcase), multiprocessing (imported inside main), os, pathlib, re, shutil, stat, subprocess, sys, tempfile, typing. Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations` at top.

Third-party (pinned deps, use exactly these touchpoints):
- libcst: cst.parse_module, cst.Module, cst.CSTTransformer, cst.Name, cst.Attribute, cst.ImportFrom, cst.ImportAlias, cst.helpers.get_full_name_for_node, libcst.codemod.CodemodContext, libcst.codemod.visitors.ApplyTypeAnnotationsVisitor (store_stub_in_context(context=..., stub=..., overwrite_existing_annotations=..., use_future_annotations=...) then transform_module). Codemod imports are done lazily inside apply_type_annotations.
- tspack.get_language("python") for the tree-sitter Python grammar, falling back to tree_sitter_languages.get_language("python"); tree_sitter.Parser with set_language(...) and parse(bytes) returning a tree whose root_node exposes children, type, start_byte, end_byte, start_point. Loaded lazily and cached in module globals by _ensure_tree_sitter; if neither grammar source works, raise RuntimeError telling the user to install tspack (or tree_sitter_languages).

Design decisions to keep: os.scandir-based rglob (skip symlink entries and skip-dir names; skip set: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); byte-level range-merge removal for stripping; temp-file-plus-replace atomic writes; multiprocessing only for multi-file runs; all per-file failures isolated into Result.error so one bad file never stops the batch. The module runs as a script via an `if __name__ == "__main__":` guard that exits with main()'s return code.

## Known Issues

The tree-sitter bootstrap contains a dead try/pass block with no effect; the correct behavior is simply to load the grammar via tspack with the tree_sitter_languages fallback as specified above (no behavior change, omit the dead code). The --validate-mypy help text says it applies to annotate mode, but the actual (correct) behavior runs mypy after writing in both modes; keep the implemented behavior.
"""

from __future__ import annotations
import argparse
import ast
from dataclasses import dataclass, field
import difflib
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from typing import Optional

import libcst as cst
import tspack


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
    def leave_ImportFrom(self, original_node, updated_node):
        if original_node.module and cst.helpers.get_full_name_for_node(original_node.module) == "_typeshed":
            return cst.ImportFrom(module=cst.Name("typing"), names=[cst.ImportAlias(name=cst.Name("Any"))])
        return updated_node

    def leave_Import(self, original_node, updated_node):
        names = []
        for alias in original_node.names:
            if cst.helpers.get_full_name_for_node(alias.name) == "_typeshed":
                names.append(alias.with_changes(name=cst.Name("typing")))
            else:
                names.append(alias)
        return updated_node.with_changes(names=names)

    def leave_Attribute(self, original_node, updated_node):
        if (
            isinstance(original_node.value, cst.Name)
            and original_node.value.value == "_typeshed"
            and original_node.attr.value == "Incomplete"
        ):
            return cst.Attribute(value=cst.Name("typing"), attr=cst.Name("Any"))
        return updated_node

    def leave_Name(self, original_node, updated_node):
        if original_node.value == "Incomplete":
            return cst.Name("Any")
        return updated_node


def sanitize_stub_cst(stub_cst: cst.Module) -> cst.Module:
    return stub_cst.visit(TypeshedSanitizer())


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


_PY_LANGUAGE = None
_TS_PARSER_FACTORY = None  # type: ignore[var-annotated]


def _ensure_tree_sitter() -> None:
    from tree_sitter import Parser
    from tree_sitter_languages import get_language

    global _PY_LANGUAGE, _TS_PARSER_FACTORY
    if _PY_LANGUAGE is not None:
        return
    try:
        pass
    except Exception as exc:  # pragma: no cover
        raise RuntimeError(
            "tree-sitter is required for --remove mode. Install with: pip install tree_sitter tspack"
        ) from exc

    try:
        _PY_LANGUAGE = tspack.get_language("python")
    except (ImportError, LookupError):
        try:
            _PY_LANGUAGE = get_language("python")
        except Exception as exc:  # pragma: no cover
            raise RuntimeError(
                "Failed to load prebuilt Python grammar from tspack or tree_sitter_languages. "
                "Install with: pip install tspack (or pip install tree_sitter_languages)"
            ) from exc

    _TS_PARSER_FACTORY = Parser


TYPE_COMMENT_RE = re.compile(r"\s*#\s*type\s*:\s*([^\n]*)$", flags=re.IGNORECASE)


def _prev_nonspace(buf: bytes, i: int) -> int:
    j = i - 1
    while j >= 0 and buf[j] in b" \t\r":
        j -= 1
    return j


def _next_nonspace(buf: bytes, i: int) -> int:
    n = len(buf)
    j = i
    while j < n and buf[j] in b" \t\r":
        j += 1
    return min(n, j)


def _collect_annotation_nodes(root):
    stack = [root]
    ann_nodes = []
    while stack:
        node = stack.pop()
        if node.type == "annotation":
            ann_nodes.append(node)
        for c in node.children:
            stack.append(c)
    return ann_nodes


def _remove_ranges_from_bytes(src: bytes, ranges: list[tuple[int, int]]) -> bytes:
    if not ranges:
        return src
    ranges_sorted = sorted(ranges, key=lambda r: r[0])
    merged = []
    cur_s, cur_e = ranges_sorted[0]
    for s, e in ranges_sorted[1:]:
        if s <= cur_e:
            cur_e = max(cur_e, e)
        else:
            merged.append((cur_s, cur_e))
            cur_s, cur_e = s, e
    merged.append((cur_s, cur_e))
    out = bytearray(src)
    for s, e in reversed(merged):
        del out[s:e]
    return bytes(out)


def strip_annotations_from_bytes(src_bytes: bytes, path: Path) -> tuple[bytes, list[str], Optional[str]]:
    _ensure_tree_sitter()
    parser = _TS_PARSER_FACTORY()
    parser.set_language(_PY_LANGUAGE)

    try:
        tree = parser.parse(src_bytes)
    except Exception as e:
        return src_bytes, [], f"parse error: {e}"

    root = tree.root_node
    ann_nodes = _collect_annotation_nodes(root)
    remove_ranges: list[tuple[int, int]] = []
    warnings: list[str] = []

    for node in ann_nodes:
        s = node.start_byte
        e = node.end_byte
        prev_i = _prev_nonspace(src_bytes, s)

        if prev_i >= 1 and src_bytes[prev_i - 1 : prev_i + 1] == b"->":
            removed_prefix_start = prev_i - 1
        elif prev_i >= 0 and src_bytes[prev_i] == ord(":"):
            removed_prefix_start = prev_i
        else:
            removed_prefix_start = s

        next_i = _next_nonspace(src_bytes, e)
        next_char = src_bytes[next_i : next_i + 1] if next_i < len(src_bytes) else b""
        safe_next = next_char in (b"=", b",", b")", b":")

        if src_bytes[removed_prefix_start : removed_prefix_start + 2] == b"->":
            safe = True
        else:
            safe = safe_next

        if not safe:
            line_start = src_bytes.rfind(b"\n", 0, s) + 1
            line_end = src_bytes.find(b"\n", e)
            if line_end == -1:
                line_end = len(src_bytes)
            snippet = src_bytes[line_start:line_end].decode(errors="replace").strip()
            warnings.append(f'skipped standalone annotation at {path}:{node.start_point[0] + 1}: "{snippet}"')
            continue

        remove_ranges.append((removed_prefix_start, e))

    type_comment_ranges: list[tuple[int, int]] = []
    lines = src_bytes.splitlines(keepends=True)
    offset = 0
    for ln in lines:
        try:
            text = ln.decode()
        except Exception:
            offset += len(ln)
            continue
        m = TYPE_COMMENT_RE.search(text)
        if m:
            byte_start = offset + len(text[: m.start(0)].encode())
            byte_end = offset + len(text[: m.end(0)].encode())
            type_comment_ranges.append((byte_start, byte_end))
        offset += len(ln)

    all_remove = remove_ranges + type_comment_ranges
    if not all_remove:
        return src_bytes, warnings, None

    new_bytes = _remove_ranges_from_bytes(src_bytes, all_remove)
    return new_bytes, warnings, None


def validate_python_code(code: str, filename: str) -> None:
    try:
        ast.parse(code, filename=filename)
    except SyntaxError as e:
        raise SyntaxError(f"Invalid Python syntax at line {e.lineno}, col {e.offset}: {e.msg}") from e


def compute_diff(original: str, modified: str, filename: str) -> str:
    diff = difflib.unified_diff(
        original.splitlines(keepends=True),
        modified.splitlines(keepends=True),
        fromfile=f"{filename} (original)",
        tofile=f"{filename} (modified)",
    )
    return "".join(diff)


def _run_cmd(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, text=True, capture_output=True, check=False)


@dataclass
class Options:
    # shared
    dry_run: bool = False
    backup: bool = False
    show_diff: bool = False
    quiet: bool = False
    validate_compile: bool = False
    validate_mypy: bool = False

    overwrite_existing: bool = True
    use_future_annotations: bool = False
    stub_file: Optional[str] = None
    # mode
    remove: bool = False


@dataclass
class Result:
    path: Path
    changed: bool = False
    error: Optional[str] = None
    warnings: list[str] = field(default_factory=list)
    diff: str = ""
    backup_path: Optional[Path] = None
    mode: str = "annotate"


def _annotate_file(path: Path, options: Options) -> Result:
    result = Result(path=path, mode="annotate")

    if options.stub_file:
        stub_path = Path(options.stub_file)
    else:
        stub_path = path.with_suffix(".pyi")

    if not stub_path.is_file():
        result.error = f"missing stub file: {stub_path}"
        return result

    try:
        original = path.read_text(encoding="utf-8")
    except Exception as e:
        result.error = f"read error: {e}"
        return result

    try:
        stub_code = stub_path.read_text(encoding="utf-8")
    except Exception as e:
        result.error = f"stub read error: {e}"
        return result

    try:
        validate_python_code(original, str(path))
    except SyntaxError as e:
        result.error = f"source has invalid syntax: {e}"
        return result

    try:
        modified = apply_type_annotations(
            source_code=original,
            stub_code=stub_code,
            overwrite_existing=options.overwrite_existing,
            use_future_annotations=options.use_future_annotations,
        )
    except Exception as e:
        result.error = f"annotation failed: {e}"
        return result

    try:
        validate_python_code(modified, str(path))
    except SyntaxError as e:
        result.error = f"result has invalid syntax: {e}"
        return result

    if options.validate_compile:
        try:
            compile(modified, str(path), "exec")
        except SyntaxError as e:
            result.error = f"compile() validation failed: {e}"
            return result

    result.changed = modified != original
    result.diff = compute_diff(original, modified, str(path))
    return result


def _strip_file(path: Path, options: Options) -> Result:
    result = Result(path=path, mode="remove")

    try:
        src_bytes = path.read_bytes()
    except Exception as e:
        result.error = f"read error: {e}"
        return result

    new_bytes, warnings, err = strip_annotations_from_bytes(src_bytes, path)
    result.warnings.extend(warnings)
    if err:
        result.error = err
        return result

    if new_bytes == src_bytes:
        return result

    try:
        new_text = new_bytes.decode("utf-8")
    except UnicodeDecodeError as e:
        result.error = f"decoded result is not utf-8: {e}"
        return result

    if options.validate_compile or options.validate_mypy:
        try:
            validate_python_code(new_text, str(path))
        except SyntaxError as e:
            result.error = f"result has invalid syntax: {e}"
            return result

    if options.validate_compile:
        try:
            compile(new_text, str(path), "exec")
        except SyntaxError as e:
            result.error = f"compile() validation failed: {e}"
            return result

    result.changed = True
    if options.show_diff:
        try:
            original_text = src_bytes.decode("utf-8")
        except UnicodeDecodeError:
            original_text = src_bytes.decode("utf-8", errors="replace")
        result.diff = compute_diff(original_text, new_text, str(path))

    result._new_text = new_text  # type: ignore[attr-defined]
    return result


def process_file(path_str: str, options: Options) -> Result:
    path = Path(path_str)
    if not path.exists() or not path.is_file():
        return Result(path=path, error="file not found", mode=("remove" if options.remove else "annotate"))
    if path.suffix != ".py":
        return Result(path=path, error="not a .py file", mode=("remove" if options.remove else "annotate"))

    result = _strip_file(path, options) if options.remove else _annotate_file(path, options)
    if result.error or not result.changed or options.dry_run:
        return result

    # Backup
    if options.backup:
        try:
            backup_path = path.with_suffix(path.suffix + ".bak")
            shutil.copy2(path, backup_path)
            result.backup_path = backup_path
        except Exception as e:
            result.warnings.append(f"failed to create backup: {e}")

    tmp_path = path.with_suffix(path.suffix + ".tmp")
    try:
        if hasattr(result, "_new_text"):
            tmp_path.write_text(result._new_text, encoding="utf-8")  # type: ignore[attr-defined]
        else:
            original = path.read_text(encoding="utf-8")
            stub_path = Path(options.stub_file) if options.stub_file else path.with_suffix(".pyi")
            stub_code = stub_path.read_text(encoding="utf-8")
            new_text = apply_type_annotations(
                source_code=original,
                stub_code=stub_code,
                overwrite_existing=options.overwrite_existing,
                use_future_annotations=options.use_future_annotations,
            )
            tmp_path.write_text(new_text, encoding="utf-8")

        try:
            st = path.stat()
            os.chmod(tmp_path, stat.S_IMODE(st.st_mode))
        except Exception:
            pass

        tmp_path.replace(path)
    except Exception as e:
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass
        result.error = f"write error: {e}"
        return result

    if options.validate_mypy:
        res = _run_cmd([sys.executable, "-m", "mypy", "--no-incremental", str(path)])
        if res.returncode != 0:
            result.warnings.append(f"mypy reported issues:\n{res.stdout}{res.stderr}")

    return result


def gather_py_files(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    provided = list(paths) if paths else ["."]
    for p in provided:
        path = Path(p)
        if path.is_file():
            if path.suffix == ".py":
                out.append(path.resolve())
        elif path.is_dir():
            for f in rglob(path, "*.py"):
                if f.is_file():
                    out.append(f.resolve())
        else:
            for f in Path(".").glob(p):
                if f.is_file() and f.suffix == ".py":
                    out.append(f.resolve())
    return sorted({p for p in out})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="batch_annotate",
        description=(
            "Add OR remove type annotations on Python (.py) files.\n\n"
            "  Default mode (annotate): uses a sibling .pyi stub (LibCST).\n"
            "                           A stub is REQUIRED for every target file.\n"
            "  --remove     mode:       strips all annotations + `# type:` comments\n"
            "                           (tree-sitter). No stub needed."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "paths", nargs="*", help="Files, directories, or globs to process (default: current directory)."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "-r",
        "--remove",
        "--strip",
        dest="remove",
        action="store_true",
        help="Remove all type annotations (and `# type:` comments) instead of adding them.",
    )
    parser.add_argument(
        "-s", "--stub-file", default=None, help="Custom .pyi stub (annotate mode only, single input file only)."
    )
    parser.add_argument(
        "--no-overwrite", action="store_true", help="(annotate) Do not overwrite existing type annotations."
    )
    parser.add_argument(
        "--future-annotations", action="store_true", help="(annotate) Emit `from __future__ import annotations`."
    )
    parser.add_argument("-b", "--backup", action="store_true", help="Write a '<file>.py.bak' backup before modifying.")
    parser.add_argument("-d", "--diff", action="store_true", help="Show a unified diff for each modified file.")
    parser.add_argument(
        "-n", "--dry-run", action="store_true", help="Report what would change without writing anything."
    )
    parser.add_argument("-q", "--quiet", action="store_true", help="Suppress normal output (errors are still printed).")
    parser.add_argument(
        "--validate-compile", action="store_true", help="Also run the built-in compile() on the modified output."
    )
    parser.add_argument(
        "--validate-mypy",
        action="store_true",
        help="After writing, run mypy on the updated file (slow, annotate mode).",
    )
    parser.add_argument(
        "-j", "--jobs", type=int, default=None, help="Number of parallel worker processes (default: min(8, n_files))."
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    import multiprocessing as mp

    parser = build_parser()
    args = parser.parse_args(argv)

    files = gather_py_files(args.paths)
    if not files:
        print("No .py files found.", file=sys.stderr)
        return 1

    if args.stub_file and len(files) > 1:
        print("Error: --stub-file is only valid with a single input file.", file=sys.stderr)
        return 2
    if args.stub_file and args.remove:
        print("Error: --stub-file is not valid with --remove.", file=sys.stderr)
        return 2
    if args.future_annotations and args.remove:
        print("Error: --future-annotations is not valid with --remove.", file=sys.stderr)
        return 2
    if args.no_overwrite and args.remove:
        print("Error: --no-overwrite is not valid with --remove.", file=sys.stderr)
        return 2

    options = Options(
        dry_run=args.dry_run,
        backup=args.backup,
        show_diff=args.diff,
        quiet=args.quiet,
        validate_compile=args.validate_compile,
        validate_mypy=args.validate_mypy,
        overwrite_existing=not args.no_overwrite,
        use_future_annotations=args.future_annotations,
        stub_file=args.stub_file,
        remove=args.remove,
    )

    if options.remove:
        try:
            _ensure_tree_sitter()
        except RuntimeError as e:
            print(f"Error: {e}", file=sys.stderr)
            return 3

    use_pool = len(files) > 1 and (args.jobs is None or args.jobs > 1)
    if use_pool:
        jobs = args.jobs or min(8, len(files))
        with mp.Pool(processes=jobs) as pool:
            results = pool.starmap(process_file, [(str(f), options) for f in files])
    else:
        results = [process_file(str(f), options) for f in files]

    changed = [r for r in results if r.changed and not r.error]
    unchanged = [r for r in results if not r.changed and not r.error]
    failed = [r for r in results if r.error]
    warnings = [w for r in results for w in r.warnings]

    verb = "strip" if options.remove else "annotate"
    if not args.quiet:
        for r in changed:
            if args.dry_run:
                print(f"[dry-run] would {verb}: {r.path}")
            else:
                print(f"{'stripped' if options.remove else 'updated'}: {r.path}")
                if r.backup_path is not None:
                    print(f"  backup: {r.backup_path}")
        for r in unchanged:
            print(f"no-change: {r.path}")

    for r in failed:
        print(f"error: {r.path} -> {r.error}", file=sys.stderr)

    if args.diff:
        for r in changed:
            if r.diff:
                print("\n" + "=" * 60)
                print(f"DIFF: {r.path}")
                print("=" * 60)
                print(r.diff, end="")
                print("=" * 60 + "\n")

    if warnings and not args.quiet:
        print("\nWarnings:")
        for w in warnings:
            print(f"  - {w}")

    if not args.quiet:
        print(
            f"\nSummary: mode={verb} processed={len(results)} "
            f"changed={len(changed)} "
            f"no-change={len(unchanged)} "
            f"errors={len(failed)} "
            f"warnings={len(warnings)}"
        )

    return 0 if not failed else 2


if __name__ == "__main__":
    raise SystemExit(main())
