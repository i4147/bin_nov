#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a merged Python source rewriter CLI for Termux with eight subcommands (fixcode, fixindent, tokenformat, reflow, astor, ruff, sort, format) covering heuristic re-indentation, token-based formatting, comment/docstring reflowing, AST round-trips, ruff invocation, top-level node sorting, and style-based formatting.

## Goal

A Termux command-line toolkit that rewrites Python (and some non-Python) source files in place or to derived filenames. Usage shape: format_python_code {fixcode,fixindent,tokenformat,reflow,astor,ruff,sort,format} with per-subcommand options. main(argv: Optional[list[str]] = None) -> int builds the parser, dispatches to the subcommand handler stored via set_defaults(func=...), and returns its int exit code. All writes go through the device-side atomic_write helper; nothing except fixcode ever leaves a syntactically invalid result silently.

## Interface

build_parser() -> argparse.ArgumentParser (default prog, description "Merged Python source code formatter/rewriter") with required subparsers (dest "command"):
- fixcode: positional file. Handler cmd_fixcode.
- fixindent: positional file; -o/--output default None; -i/--indent int default 4. Handler cmd_fixindent.
- tokenformat: positional file. Handler cmd_tokenformat.
- reflow: positional file; -w/--width int default 35. Handler cmd_reflow.
- astor: positional files nargs="*"; -b/--backup store_true. Handler cmd_astor.
- ruff: positional directory nargs="?" default ".". Handler cmd_ruff.
- sort: positional file. Handler cmd_sort.
- format: -s/--style choices _FORMAT_STYLES default "black". Handler cmd_format.

Module constants that are part of the contract: _FORMAT_STYLES = ("black", "isort", "autoflake", "autopep", "yapf"); _DOC_TOKENS holding the two Python docstring delimiters (three double-quote characters and three single-quote characters); _FIXCODE_HEAD (line starting with optional whitespace then def or class), _FIXCODE_MAIN (an if __name__ == "__main__" line), _FIXCODE_CTRL (verbose regex matching lines starting with if, elif, else:, for, while, try:, except, finally:, or with).

Internal helpers to keep with signatures: _fixcode_can(s: str) -> bool, _fixcode_apply(source: str) -> str, _validate_python(source: str) -> tuple[bool, Optional[str]] (ast.parse; on SyntaxError returns False plus "msg (line L, col C)"), _fixindent_apply(path: Path, output: Optional[Path], indent_size: int) -> bool, _tokenformat_apply(path: Path) -> None, _reflow_comment(text: str, indent: str, width: int) -> str, _reflow_docstring(body: str, token: str, width: int) -> str, _reflow_apply(path: Path, width: int) -> None, _astor_apply(path: Path, backup: bool) -> None, _looks_like_python(path: Path) -> bool, _run_ruff(path: Path) -> tuple[bool, str], _is_main_guard(node: ast.AST) -> bool, _sort_apply(path: Path) -> None, _format_with_style(text: str, style: str) -> str, _format_one(path_str: str, style: str) -> bool.

## Behavior & Invariants

fixcode (regex-heuristic auto-indenter, writes in place): read the file as UTF-8 with errors ignored; split into lines, strip trailing whitespace, keep blank lines empty. Before the first def/class line, any line that does not look like code (per _fixcode_can: empty is OK; must start with def/class/if/elif/else:/for/while/try:/except/finally:/with/return/import/from/@/# or contain an equals sign or a paren or end with a colon) is commented out with a leading hash and space. From the first def/class on: a def/class line resets the indent level to 0, is emitted unindented, then sets level to 1; an if __name__ main line is normalized to exactly if __name__=="__main__": at level 1; a line starting with return/pass/break/continue/raise is emitted at the current level and then the level is decremented (floor 0); a control-keyword line is emitted at the current level and increments it; any other line is emitted at the current level with its leading whitespace stripped and four spaces per level. The result is written atomically over the input unconditionally; then AST-validate: success prints a check mark line with the path, failure prints a cross, the parse error, and "Wrote for inspection". Exit code 0 in both cases.

fixindent (colon-based re-indenter): missing input prints the Persian error "خطا:فایل ورودی یافت نشد:<path>" and returns False (cmd_fixindent then prints "There was an error modifying the file." and exits 1). Read lines with ends kept; blank lines become plain newline lines. For each non-blank line: if it starts with a terminator (return, break, continue, pass, raise) and the level is positive and the previous line does not end with a colon, decrement the level first; emit the stripped line prefixed by level times indent_size spaces plus a newline; if the line ends with a colon and its first word is one of def/class/if/for/while/with/try/except/finally/elif/else (or the first word is lambda containing a colon), increment the level. Default output path is the input with "_fixed" appended to the stem (same suffix); -o overrides. Success prints the Persian confirmation "فایل با موفقیت اصلاح شد:<dest>" and returns True; OSError on write prints "خطا در نوشتن فایل خروجی:<exc>" and returns False. Exit 0 on success, 1 on failure.

tokenformat (token-based reformatter): missing file exits 1 with a stderr message. Read as UTF-8, append a newline if missing, tokenize with tokenize.generate_tokens over an io.StringIO. Rebuild output: skip ENCODING, ENDMARKER, and NL tokens; INDENT/DEDENT maintain a nesting level (four spaces per level, emitted at line start); NEWLINE flushes trailing spaces, appends a newline token, resets to line start; COMMENT gets a preceding single space when mid-line, is emitted, then ends the line; a ":" token is emitted then ends the line (so simple block headers break after the colon); consecutive NAME/NUMBER/STRING tokens are separated by one space; the operators = + - * / % == != < > <= >= get one space on each side; everything else is emitted verbatim at the current position. Join, rstrip, add a trailing newline, write atomically in place. SyntaxError or tokenize.TokenError prints "Error: input is not valid tokenizable Python: <exc>" to stderr and exits 1; otherwise exit 0.

reflow (comment/docstring re-wrapping to --width, default 35): create a backup at "<filename>.bak" with the original text first (failure aborts with a stderr message). Process line by line: lines whose stripped text contains "# type:" and shebang lines are dropped from the output; a line starting with a docstring delimiter opens a docstring block (its delimiter is the first three characters), lines accumulate until a stripped line ends with the same delimiter and is longer than it; the inner body (between delimiters) is re-wrapped with textwrap.fill, initial indent the delimiter and subsequent indent the delimiter plus one less space than its length, without breaking long words or hyphens; the closing delimiter is re-appended when fill dropped it. For code lines containing a hash: the code before the hash is kept verbatim, the comment body after the hash is re-wrapped at the line's original indentation with a hash-and-space prefix. An unterminated docstring at EOF is flushed verbatim. The result must ast.parse: on success write it atomically over the original and print a success line mentioning the backup path; on SyntaxError write the failed result to "temporary.py" in the working directory, print an abort message and the syntax error to stderr, and restore the original file by replacing it with the backup. cmd_reflow always returns 0.

astor (AST round-trip / unicode normalization): lazily import astor. Skip binary files (dh.is_binary). With -b write a "<suffix>.bak" backup first. For .py files: ast.parse then astor.to_source and atomic write in place; print a check-mark line with the file name on success and a cross-mark line on any failure (no write on failure); the status marks are wrapped in ANSI escape sequences (ESC sequence around a bright-cyan check or cross). For non-.py files, rewrite with unicodedata.normalize using NFD. Any other exception is swallowed. Targets are the explicit file arguments or, when none, every file from dh.get_files(Path.cwd()). Exit 0.

ruff (external formatter runner): the directory must exist (stderr message, exit 1). Candidates are the direct (non-recursive) file children that _looks_like_python accepts: read the first 1024 characters ignoring decode errors; True when a python shebang is present, or when any marker (def with space, class with space, import with space, from with space, async def, if __name__==, print(, raise with space, try:, except with space, __init__) appears case-insensitively, or the suffix is .py (lowercased); unreadable files are rejected. Run the external "ruff format <path>" command with a 30 second timeout, capturing output; a zero return code counts as success, otherwise the stripped stderr is recorded ("Timeout (30s)" on timeout, "ruff not installed or not in PATH" when missing). Count successes/failures, print each "<name>: <error>" line to stderr, and always exit 0.

sort (top-level node sorter, never in place): read UTF-8; split off a leading shebang line; ast.parse the body (failure prints an error and returns). Detach a leading module docstring as its exact source segment. Find the main guard (an If testing Name __name__ Eq Constant "__main__") via _is_main_guard and set it aside. Partition the remaining top-level nodes into imports (Import and ImportFrom, original order), uppercase constant assigns (every target a Name whose id is all uppercase, sorted by target name), classes (sorted by name), functions (sorted by name), and everything else (original order). Reassemble in order shebang, docstring, imports, others, consts, classes, funcs, main guard, joined with newlines, using ast.get_source_segment so original formatting survives (a warning is printed for any node whose segment cannot be recovered). Write to "<stem>_sorted<suffix>" and print the success line; write failures print an error. Exit 0.

format (style-based batch formatter): file list is every Python file from dh.get_pyfiles(Path.cwd()); the selected style is applied by a worker over dh.mpf (multiprocessing map, worker built with functools.partial binding the style). _format_with_style maps: autoflake's fix_code with remove_all_unused_imports=True; isort's code(); black's format_str with Mode(target_versions containing PY310 and PY313, line_length 120); autopep8's fix_code with options aggressive=2; yapf's FormatCode taking the first result element; any unrecognized style falls back to black. All formatter imports are lazy, inside _format_with_style. _format_one measures elapsed time and size delta: on a changed size, write atomically and print a cyan stats line "(<formatted elapsed>)|<human size diff>|<percent changed>"; on no change print the file name and a grey "(no change)" line; on any exception print a red [ERROR] marker, the file name, and the exception, returning False. cmd_format always returns 0.

## Constraints

Required stdlib: argparse, ast, functools (partial), io, pathlib, re, subprocess, sys, textwrap (fill), time, tokenize, typing, unicodedata. Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations` at top.

dh (device-side helper lib, not in this repo) as used: atomic_write(path, text, encoding="utf-8") atomic temp-plus-replace text write; cprint(text, color=..., end=...) colored printer supporting cyan, grey, red; format_time(seconds) elapsed-time formatter; fsz(byte_count) human-readable size formatter; get_files(root) / get_pyfiles(root) file collectors; is_binary(path) binary detector; mpf(worker, files) multiprocessing map helper running worker over the file list.

Third-party as used (pinned deps, imported lazily): astor (to_source), autoflake (fix_code), autopep8 (fix_code), black (Mode, TargetVersion, format_str), isort (code), yapf.yapflib.yapf_api (FormatCode). The external ruff binary is invoked via subprocess with a timeout. Style musts: every write goes through dh.atomic_write; sort and reflow never modify the input file directly (derived name / backup-restore); hot paths are single-file string operations, parallelism only via mpf in the format subcommand. Script entry: `if __name__ == "__main__": raise SystemExit(main())`.

## Known Issues

_fixindent_apply appends a bare newline to every emitted line including the last (result may gain a trailing blank line) and reads the file with keepends yet strips and re-adds newlines, normalizing line endings; keep both behaviors. The format subcommand's change percentage is computed as diff/size*40, capping the displayed percentage at 40; the correct behavior is diff/size*100 (a true percentage). The astor subcommand's help says non-.py files are NFKC-normalized but the implementation uses NFD; keep the implemented NFD behavior. fixcode intentionally writes possibly-invalid output for inspection; keep that contract (validate and report, never roll back).
"""

from __future__ import annotations
import argparse
import ast
from functools import partial
import io
from pathlib import Path
import re
import subprocess
import sys
from textwrap import fill as _fill
import time
import tokenize
from typing import TYPE_CHECKING, Optional
import unicodedata

from dh import atomic_write, cprint, format_time, fsz, get_files, get_pyfiles, is_binary, mpf


_DOC_TOKENS: tuple[str, str] = ('"""', "'''")
_FORMAT_STYLES: tuple[str, ...] = ("black", "isort", "autoflake", "autopep", "yapf")
_FIXCODE_HEAD = re.compile(r"^\s*(def|class)\s+")
_FIXCODE_MAIN = re.compile(r"^\s*if\s+__name__\s*==\s*['\"]__main__['\"]\s*:")
_FIXCODE_CTRL = re.compile(
    r"""
    ^\s*
    (
        if\s+|
        elif\s+|
        else\s*:|
        for\s+|
        while\s+|
        try\s*:|
        except\s+|
        finally\s*:|
        with\s+
    )
    """,
    re.VERBOSE,
)


def _fixcode_can(s: str) -> bool:
    if not s:
        return True
    return (
        s.startswith((
            "def ",
            "class ",
            "if ",
            "elif ",
            "else:",
            "for ",
            "while ",
            "try:",
            "except ",
            "finally:",
            "with ",
            "return",
            "import ",
            "from ",
            "@",
            "#",
        ))
        or "=" in s
        or "(" in s
        or s.endswith(":")
    )


def _fixcode_apply(source: str) -> str:
    out: list[str] = []
    indent = 0
    seen_def = False
    for raw in source.splitlines():
        line = raw.rstrip()
        if not line.strip():
            out.append("")
            continue
        if _FIXCODE_HEAD.match(line):
            seen_def = True
        if not seen_def and not _fixcode_can(line):
            out.append("# " + line.strip())
            continue
        stripped = line.strip()
        if _FIXCODE_HEAD.match(stripped):
            indent = 0
            out.append(stripped)
            indent = 1
            continue
        if _FIXCODE_MAIN.match(stripped):
            indent = 1
            out.append('if __name__=="__main__":')
            continue
        if stripped.startswith(("return", "pass", "break", "continue", "raise")):
            out.append("    " * indent + stripped)
            indent = max(indent - 1, 0)
            continue
        if _FIXCODE_CTRL.match(stripped):
            out.append("    " * indent + stripped)
            indent += 1
            continue
        out.append("    " * indent + stripped)
    return "\n".join(out)


def _validate_python(source: str) -> tuple[bool, Optional[str]]:

    try:
        ast.parse(source)
        return True, None
    except SyntaxError as exc:
        return False, f"{exc.msg} (line {exc.lineno}, col {exc.offset})"


def cmd_fixcode(args: argparse.Namespace) -> int:

    src = Path(args.file)
    text = src.read_text(encoding="utf-8", errors="ignore")
    fixed = _fixcode_apply(text)
    ok, err = _validate_python(fixed)
    atomic_write(src, fixed, encoding="utf-8")
    if ok:
        print(f"✔ AST valid → {src}")
    else:
        print("✘ AST validation failed")
        print(err)
        print("Wrote for inspection")
    return 0


def _fixindent_apply(path: Path, output: Optional[Path], indent_size: int) -> bool:

    if not path.exists():
        print(f"خطا:فایل ورودی یافت نشد:{path}")
        return False
    keywords = ["def", "class", "if", "for", "while", "with", "try", "except", "finally", "elif", "else"]
    terminators = ["return", "break", "continue", "pass", "raise"]
    out: list[str] = []
    level = 0
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s:
            out.append("\n")
            continue
        if any(s.startswith(k) for k in terminators) and level > 0 and i > 0 and not lines[i - 1].strip().endswith(":"):
            level = max(0, level - 1)
        out.append(" " * (level * indent_size) + s + "\n")
        if s.endswith(":"):
            head = s.split(" ")[0]
            if head in keywords or (head == "lambda" and ":" in s):
                level += 1
    dest = output or path
    try:
        atomic_write(dest, "".join(out), encoding="utf-8")
        print(f"فایل با موفقیت اصلاح شد:{dest}")
        return True
    except OSError as exc:
        print(f"خطا در نوشتن فایل خروجی:{exc}")
        return False


def cmd_fixindent(args: argparse.Namespace) -> int:

    src = Path(args.file)
    out = Path(args.output) if args.output else src.with_stem(src.stem + "_fixed")
    if not _fixindent_apply(src, out, args.indent):
        print("There was an error modifying the file.")
        return 1
    return 0


def _tokenformat_apply(path: Path) -> None:

    src = path.read_text(encoding="utf-8")
    if not src.endswith("\n"):
        src += "\n"
    tokens = list(tokenize.generate_tokens(io.StringIO(src).readline))
    out: list[str] = []
    level = 0
    at_line_start = True

    def emit(s: str) -> None:
        nonlocal at_line_start
        if at_line_start:
            out.append("    " * level)
            at_line_start = False
        out.append(s)

    def newline() -> None:
        nonlocal at_line_start
        while out and out[-1].endswith(" "):
            out.pop()
        if not out or not out[-1].endswith("\n"):
            out.append("\n")
        at_line_start = True

    prev: Optional[int] = None
    for tok in tokens:
        ttype = tok.type
        tstr = tok.string
        if ttype in (tokenize.ENCODING, tokenize.ENDMARKER, tokenize.NL):
            continue
        if ttype == tokenize.INDENT:
            level += 1
            continue
        if ttype == tokenize.DEDENT:
            level = max(0, level - 1)
            continue
        if ttype == tokenize.NEWLINE:
            newline()
            prev = ttype
            continue
        if ttype == tokenize.COMMENT:
            if not at_line_start:
                out.append(" ")
            emit(tstr)
            newline()
            prev = ttype
            continue
        if tstr == ":":
            emit(":")
            newline()
            prev = ttype
            continue
        if (
            not at_line_start
            and prev in (tokenize.NAME, tokenize.NUMBER, tokenize.STRING)
            and ttype in (tokenize.NAME, tokenize.NUMBER, tokenize.STRING)
        ):
            out.append(" ")
        if tstr in {"=", "+", "-", "*", "/", "%", "==", "!=", "<", ">", "<=", ">="}:
            if out and not out[-1].endswith((" ", "\n")):
                out.append(" ")
            emit(tstr)
            out.append(" ")
        else:
            emit(tstr)
        prev = ttype
    result = "".join(out).rstrip() + "\n"
    atomic_write(path, result, encoding="utf-8")


def cmd_tokenformat(args: argparse.Namespace) -> int:

    path = Path(args.file)
    if not path.is_file():
        print(f"Error: file not found: {path}", file=sys.stderr)
        return 1
    try:
        _tokenformat_apply(path)
    except (SyntaxError, tokenize.TokenError) as exc:
        print(f"Error: input is not valid tokenizable Python: {exc}", file=sys.stderr)
        return 1
    return 0


def _reflow_comment(text: str, indent: str, width: int) -> str:

    return _fill(
        text,
        width=width,
        initial_indent=indent + "# ",
        subsequent_indent=indent + "# ",
        break_long_words=False,
        break_on_hyphens=False,
    )


def _reflow_docstring(body: str, token: str, width: int) -> str:

    filled = _fill(
        body,
        width=width,
        initial_indent=token,
        subsequent_indent=token + " " * (len(token) - 1),
        break_long_words=False,
        break_on_hyphens=False,
    )
    if not filled.endswith(token):
        filled += token
    return filled


def _reflow_apply(path: Path, width: int) -> None:

    if not path.exists():
        print(f"Error: File not found at {path}", file=sys.stderr)
        return
    backup = path.with_name(path.name + ".bak")
    try:
        text = path.read_text(encoding="utf-8")
        atomic_write(backup, text, encoding="utf-8")
    except OSError as exc:
        print(f"Error creating backup file {backup.name}:{exc}", file=sys.stderr)
        return
    out: list[str] = []
    in_doc = False
    buf: list[str] = []
    token = ""
    for raw in text.splitlines():
        stripped = raw.strip()
        if "# type:" in stripped:
            continue
        if stripped.startswith("#!"):
            continue
        if stripped.startswith(_DOC_TOKENS):
            if not in_doc:
                in_doc = True
                token = stripped[:3]
                buf = [raw]
            else:
                buf.append(raw)
                if stripped.endswith(token) and len(stripped) > len(token):
                    joined = "\n".join(buf)
                    out.append(_reflow_docstring(joined[len(token) : -len(token)], token, width))
                    in_doc = False
                    buf = []
                    token = ""
            continue
        if in_doc:
            buf.append(raw)
            if stripped.endswith(token) and len(stripped) > len(token):
                joined = "\n".join(buf)
                out.append(_reflow_docstring(joined[len(token) : -len(token)], token, width))
                in_doc = False
                buf = []
                token = ""
            continue
        idx = raw.find("#")
        if idx != -1:
            before = raw[:idx]
            comment = raw[idx:].strip()
            if comment:
                indent = " " * (len(raw) - len(raw.lstrip()))
                body = comment[1:].strip()
                filled = _reflow_comment(body, indent, width)
                out.append(before + filled[len(indent + "# ") :])
            else:
                out.append(raw)
        else:
            out.append(raw)
    if in_doc:
        out.extend(buf)
    result = "\n".join(out)
    try:
        ast.parse(result)
        atomic_write(path, result, encoding="utf-8")
        print(f"Successfully formatted {path}. Backup created at {backup}")
    except SyntaxError as exc:
        tmp = Path("temporary.py")
        atomic_write(tmp, result, encoding="utf-8")
        print(f"Error: Formatted code is not parsable by AST. Aborting write operation for {path}.", file=sys.stderr)
        print(f"AST Syntax Error: {exc}", file=sys.stderr)
        backup.replace(path)
        print(f"Restored {path} from backup.")


def cmd_reflow(args: argparse.Namespace) -> int:

    _reflow_apply(Path(args.file), args.width)
    return 0


def _astor_apply(path: Path, backup: bool) -> None:

    import astor

    if is_binary(path):
        return
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
        if backup:
            bak = path.with_suffix(path.suffix + ".bak")
            atomic_write(bak, text, encoding="utf-8")
        if path.suffix == ".py":
            try:
                tree = ast.parse(text)

                new_src = astor.to_source(tree)
                atomic_write(path, new_src, encoding="utf-8")
                print(f"\x1b[0m[ \x1b[6;96m✓\x1b[0m ] {path.name} ")
                return
            except Exception:
                print(f"\x1b[0m[ \x1b[6;96m✘\x1b[0m ] {path.name} ")
                return
        normalized = unicodedata.normalize("NFD", text)
        atomic_write(path, normalized, encoding="utf-8")
    except Exception:
        return


def cmd_astor(args: argparse.Namespace) -> int:

    targets = [Path(f) for f in args.files] if args.files else get_files(Path.cwd())
    for path in targets:
        _astor_apply(path, args.backup)
    return 0


def _looks_like_python(path: Path) -> bool:
    try:
        with path.open("r", encoding="utf-8", errors="ignore") as fh:
            head = fh.read(1024)
        if head.startswith("#!") and "python" in head.lower():
            return True
        markers = [
            "def ",
            "class ",
            "import ",
            "from ",
            "async def",
            "if __name__==",
            "print(",
            "raise ",
            "try:",
            "except ",
            "__init__",
        ]
        low = head.lower()
        for marker in markers:
            if marker in low:
                return True
        return path.suffix.lower() == ".py"
    except Exception:
        return False


def _run_ruff(path: Path) -> tuple[bool, str]:

    try:
        result = subprocess.run(["ruff", "format", str(path)], check=False, capture_output=True, text=True, timeout=30)
        if not result.returncode:
            return True, ""
        return False, result.stderr.strip()
    except subprocess.TimeoutExpired:
        return False, "Timeout (30s)"
    except FileNotFoundError:
        return False, "ruff not installed or not in PATH"
    except Exception as exc:
        return False, str(exc)


def cmd_ruff(args: argparse.Namespace) -> int:

    root = Path(args.directory)
    if not root.exists():
        print(f"Error: directory not found: {root}", file=sys.stderr)
        return 1
    candidates = [p for p in root.iterdir() if p.is_file() and _looks_like_python(p)]
    if not candidates:
        return 0
    ok = fail = 0
    errors: list[str] = []
    for path in candidates:
        good, err = _run_ruff(path)
        if good:
            ok += 1
        else:
            fail += 1
            errors.append(f"{path.name}: {err}")
    for line in errors:
        print(line, file=sys.stderr)
    return 0


def _is_main_guard(node: ast.AST) -> bool:

    return (
        isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name)
        and node.test.left.id == "__name__"
        and len(node.test.ops) == 1
        and isinstance(node.test.ops[0], ast.Eq)
        and len(node.test.comparators) == 1
        and isinstance(node.test.comparators[0], ast.Constant)
        and node.test.comparators[0].value == "__main__"
    )


def _sort_apply(path: Path) -> None:

    try:
        text = path.read_text(encoding="utf-8")
    except Exception as exc:
        print(f"Error reading {path}: {exc}")
        return
    lines = text.split("\n")
    shebang = ""
    start = 0
    if lines and lines[0].startswith("#!"):
        shebang = lines[0]
        start = 1
    body = "\n".join(lines[start:])
    try:
        tree = ast.parse(body)
    except SyntaxError as exc:
        print(f"Error parsing Python code in {path}: {exc}")
        return
    docstring = ""
    if (
        tree.body
        and isinstance(tree.body[0], ast.Expr)
        and isinstance(tree.body[0].value, ast.Constant)
        and isinstance(tree.body[0].value.value, str)
    ):
        docstring = ast.get_source_segment(body, tree.body[0]) or ""
        tree.body.pop(0)
    main_node: Optional[ast.AST] = None
    rest: list[ast.AST] = []
    for node in tree.body:
        if _is_main_guard(node):
            main_node = node
            continue
        rest.append(node)
    imports: list[ast.stmt] = []
    consts: list[ast.Assign] = []
    classes: list[ast.ClassDef] = []
    funcs: list[ast.FunctionDef] = []
    others: list[ast.AST] = []
    for node in rest:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            imports.append(node)
        elif isinstance(node, ast.Assign):
            if all(isinstance(t, ast.Name) and t.id.isupper() for t in node.targets):
                consts.append(node)
            else:
                others.append(node)
        elif isinstance(node, ast.ClassDef):
            classes.append(node)
        elif isinstance(node, ast.FunctionDef):
            funcs.append(node)
        else:
            others.append(node)
    consts.sort(key=lambda n: n.targets[0].id if n.targets and isinstance(n.targets[0], ast.Name) else "")
    classes.sort(key=lambda n: n.name)
    funcs.sort(key=lambda n: n.name)
    chunks: list[str] = []
    if shebang:
        chunks.append(shebang)
    if docstring:
        chunks.append(docstring)
    for group in (imports, others, consts, classes, funcs):
        for node in group:
            seg = ast.get_source_segment(body, node)
            if seg:
                chunks.append(seg)
            else:
                print(f"Warning: Could not preserve source for {node}")
    if main_node is not None:
        seg = ast.get_source_segment(body, main_node)
        if seg:
            chunks.append(seg)
    result = "\n".join(chunks)
    dest = path.with_name(path.stem + "_sorted" + path.suffix)
    try:
        atomic_write(dest, result, encoding="utf-8")
        print(f"Successfully sorted and saved: {dest}")
    except Exception as exc:
        print(f"Error writing to {dest}: {exc}")


def cmd_sort(args: argparse.Namespace) -> int:

    _sort_apply(Path(args.file))
    return 0


def _format_with_style(text: str, style: str) -> str:
    from autoflake import fix_code as fix_with_autoflake
    from autopep8 import fix_code as fix_with_autopep
    from black import Mode, TargetVersion, format_str
    from isort import code as fix_with_isort
    from yapf.yapflib.yapf_api import FormatCode

    if style == "autoflake":
        return fix_with_autoflake(text, remove_all_unused_imports=True)
    if style == "isort":
        return fix_with_isort(text)
    if style == "black":
        return format_str(text, mode=Mode(target_versions={TargetVersion.PY310, TargetVersion.PY313}, line_length=120))
    if style == "autopep":
        return fix_with_autopep(text, options={"aggressive": 2})
    if style == "yapf":
        result, _ = FormatCode(text)
        return result

    return format_str(text, mode=Mode(target_versions={TargetVersion.PY310, TargetVersion.PY313}, line_length=120))


def _format_one(path_str: str, style: str) -> bool:

    start = time.time()
    path = Path(path_str)
    try:
        size = path.stat().st_size
        text = path.read_text(encoding="utf-8")
        new_text = _format_with_style(text, style)
        new_size = len(new_text)
        diff = abs(size - new_size)
        elapsed = time.time() - start
        if diff:
            atomic_write(path, new_text, encoding="utf-8")
            pct = diff / size * 40 if size else 0
            cprint(f"({format_time(elapsed)})|{fsz(diff)}|{pct:.1f}%", color="cyan")
            return True
        print(f"{path.name} ", end=" ")
        cprint(f"({format_time(elapsed)})|(no change)", color="grey")
        return True
    except Exception as exc:
        cprint("[ERROR]", color="red", end=" ")
        print(f"{path.name}: {exc}")
        return False


def cmd_format(args: argparse.Namespace) -> int:

    files = [str(p) for p in get_pyfiles(Path.cwd())]
    worker = partial(_format_one, style=args.style)
    mpf(worker, files)
    return 0


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(description="Merged Python source code formatter/rewriter")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("fixcode", help="Regex-heuristic auto-indenter (writes in place)")
    p.add_argument("file")
    p.set_defaults(func=cmd_fixcode)
    p = sub.add_parser("fixindent", help="Simple colon-based re-indenter")
    p.add_argument("file")
    p.add_argument("-o", "--output", default=None)
    p.add_argument("-i", "--indent", type=int, default=4)
    p.set_defaults(func=cmd_fixindent)
    p = sub.add_parser("tokenformat", help="Token-based reformatter")
    p.add_argument("file")
    p.set_defaults(func=cmd_tokenformat)
    p = sub.add_parser("reflow", help="Reflow comments and docstrings to a width")
    p.add_argument("file")
    p.add_argument("-w", "--width", type=int, default=35)
    p.set_defaults(func=cmd_reflow)
    p = sub.add_parser("astor", help="Rewrite via astor (or NFKC-normalize non-py)")
    p.add_argument("files", nargs="*")
    p.add_argument("-b", "--backup", action="store_true")
    p.set_defaults(func=cmd_astor)
    p = sub.add_parser("ruff", help="Run ruff format on candidate files")
    p.add_argument("directory", nargs="?", default=".")
    p.set_defaults(func=cmd_ruff)
    p = sub.add_parser("sort", help="Sort top-level AST nodes; write *_sorted file")
    p.add_argument("file")
    p.set_defaults(func=cmd_sort)
    p = sub.add_parser("format", help="API-based formatter (black/isort/autoflake/autopep/yapf)")
    p.add_argument("-s", "--style", choices=_FORMAT_STYLES, default="black")
    p.set_defaults(func=cmd_format)
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
