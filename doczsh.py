#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement an annotator that appends short beginner-oriented zsh explanations as end-of-line comments to matching script lines, processing one file or a whole directory tree in parallel.

## Goal
Given a .zsh file or a directory, annotate every matching code line with a one-sentence comment explaining the construct, writing results to a sibling NAME.annotated.zsh (or overwriting in place with -i).

## Interface
- rglob(root, pattern="*", skip_dirs=None): os.scandir-based recursive matcher; never follows or matches symlinks; prunes skip_dirs names (default _RGLIB_SKIP_DIRS: .git .hg .svn __pycache__ .mypy_cache .pytest_cache .ruff_cache .tox .nox .venv venv env .env node_modules site-packages dist build target .idea .vscode .cache __pypackages__ .gradle); patterns containing a slash delegate to Path.rglob; OSError silently ends a branch.
- Pool alias: concurrent.futures.InterpreterPoolExecutor on Python 3.14+, else ProcessPoolExecutor.
- RULES: ordered list of (compiled regex, note) pairs; order matters, specific rules first. Full table in Behavior.
- ASSIGNMENT regex; has_comment(code: str) -> bool; explain(line: str) -> str | None; annotate_text(text: str) -> tuple[str, int]; process(src: str, dst: str) -> tuple[str, int, str | None]; collect(target: Path) -> Iterator[Path]; main() -> int.
- CLI (description "Annotate zsh scripts with beginner-friendly comments."): positional target (Path, "a .zsh file or a directory to scan"); -i/--in-place (store_true, overwrite the original files).

## Behavior & Invariants
- Rule table; triggers are start-anchored searches unless marked anywhere, with word boundaries so for example ifconfig does not trigger the if rule. The exact comment text after each trigger must be used verbatim:
  if -> "start of a conditional: runs the block below only if the test passes"
  elif -> "otherwise-if branch, checked when the previous test failed"
  else -> "fallback branch when no earlier test matched"
  then -> "begins the block that runs when the test passed"
  fi -> "end of the if block"
  for/while/until -> "loop: repeats the block below until its condition or list is finished"
  do -> "begins the loop body"
  done -> "end of the loop body"
  case -> "matches a value against several patterns"
  esac -> "end of the case statement"
  function NAME, or NAME followed by () -> "defines a reusable function"
  a line starting with a closing brace -> "end of a function or group block"
  [[ -> "conditional test (string or file checks, safer than single [)"
  print -P -> "prints formatted text; %F{n} sets colour, %f resets it"
  print or echo -> "prints text to the terminal"
  command -> "runs the real command, skipping any alias or function with the same name"
  mkdir -> "creates a folder; -p also creates missing parent folders"
  chmod -> "changes file permissions"
  git clone -> "downloads a git repository into a local folder"
  source, or a lone dot followed by space -> "loads and runs another script in the current shell"
  eval -> "runs the given text as shell code"
  alias -> "creates a shortcut name for a command"
  setopt -> "turns shell options on"
  unsetopt -> "turns shell options off"
  autoload -> "loads a zsh function on first use"
  zstyle -> "configures zsh completion or behaviour settings"
  bindkey -> "maps a key to a line-editor action"
  zinit or zplugin -> "zinit plugin manager command"
  local/typeset/declare -> "declares a variable, optionally limited to the current function"
  export -> "makes a variable visible to child processes"
  read -> "reads user input into a variable"
  return -> "leaves the current function with a status code"
  exit -> "stops the script with a status code"
  cd -> "changes the current directory"
  rm -> "deletes files; -r is recursive, -f skips prompts"
  cp or mv -> "copies or moves files"
  anywhere || -> "if the left part fails, the right part runs"
  anywhere && -> "the right part runs only if the left part succeeds"
- ASSIGNMENT matches optional assignment keywords (export local typeset readonly declare) with optional flag letters, then an identifier with optional bracketed index and optional plus sign, then the equals sign.
- has_comment scans character by character tracking quote state; a # starts a comment only when the previous character is nothing, space, tab, semicolon, ampersand, pipe, or an open paren.
- explain: strip the line; None for empty lines and lines whose first character is #; None for lines ending with the shell line-continuation character, assignment-shaped lines, or lines already containing a comment; otherwise the first matching rule's note.
- annotate_text: matching lines become right-stripped line + four spaces + "# " + note; the result is joined with newlines plus a final trailing newline; returns (text, count).
- process (worker): read utf-8, annotate, dh.atomic_write to dst; returns (src, count, None) or (src, 0, "ExcType: message"); never raises.
- collect: a directory yields rglob("*.zsh") regular files; anything else is the single target file.
- main: loguru reconfigured to stderr at INFO; each source maps to the same path (-i) or sibling NAME.annotated.zsh; no files -> logger.error "No .zsh files found at {target}" and return 1; all jobs are submitted, then futures are consumed in order: worker exception -> logger.exception "Worker crashed while processing {src}" and a failure; error string -> logger.error "Failed to annotate {src}: {err}" and a failure; success -> logger.success "{src}: added {n} comment(s)". Return 1 when any failure occurred, else 0.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required.
- Stdlib: argparse, collections.abc, fnmatch, os, pathlib, re, sys, typing, concurrent.futures.
- Third-party: dh.atomic_write(path, text, encoding) atomic replace; loguru imported lazily in main.
"""

from __future__ import annotations
import argparse
from collections.abc import Iterator
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING

from dh import atomic_write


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


if sys.version_info >= (3, 14):
    from concurrent.futures import InterpreterPoolExecutor as Pool  # Python 3.14+
else:  # fallback for older interpreters
    from concurrent.futures import ProcessPoolExecutor as Pool

# (pattern, note). Order matters: specific rules must come before generic ones.
RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(pattern), note)
    for pattern, note in [
        (r"^if\b", "start of a conditional: runs the block below only if the test passes"),
        (r"^elif\b", "otherwise-if branch, checked when the previous test failed"),
        (r"^else\b", "fallback branch when no earlier test matched"),
        (r"^then\b", "begins the block that runs when the test passed"),
        (r"^fi\b", "end of the if block"),
        (r"^(for|while|until)\b", "loop: repeats the block below until its condition or list is finished"),
        (r"^do\b", "begins the loop body"),
        (r"^done\b", "end of the loop body"),
        (r"^case\b", "matches a value against several patterns"),
        (r"^esac\b", "end of the case statement"),
        (r"^(function\s+\S+|\S+\s*\(\)\s*\{?)", "defines a reusable function"),
        (r"^\}", "end of a function or group block"),
        (r"^\[\[", "conditional test (string or file checks, safer than single [)"),
        (r"^print\s+-P\b", "prints formatted text; %F{n} sets colour, %f resets it"),
        (r"^(print|echo)\b", "prints text to the terminal"),
        (r"^command\b", "runs the real command, skipping any alias or function with the same name"),
        (r"^mkdir\b", "creates a folder; -p also creates missing parent folders"),
        (r"^chmod\b", "changes file permissions"),
        (r"^git\s+clone\b", "downloads a git repository into a local folder"),
        (r"^(source|\.)\s", "loads and runs another script in the current shell"),
        (r"^eval\b", "runs the given text as shell code"),
        (r"^alias\b", "creates a shortcut name for a command"),
        (r"^setopt\b", "turns shell options on"),
        (r"^unsetopt\b", "turns shell options off"),
        (r"^autoload\b", "loads a zsh function on first use"),
        (r"^zstyle\b", "configures zsh completion or behaviour settings"),
        (r"^bindkey\b", "maps a key to a line-editor action"),
        (r"^(zinit|zplugin)\b", "zinit plugin manager command"),
        (r"^(local|typeset|declare)\b", "declares a variable, optionally limited to the current function"),
        (r"^export\b", "makes a variable visible to child processes"),
        (r"^read\b", "reads user input into a variable"),
        (r"^return\b", "leaves the current function with a status code"),
        (r"^exit\b", "stops the script with a status code"),
        (r"^cd\b", "changes the current directory"),
        (r"^rm\b", "deletes files; -r is recursive, -f skips prompts"),
        (r"^(cp|mv)\b", "copies or moves files"),
        (r".*\|\|", "if the left part fails, the right part runs"),
        (r".*&&", "the right part runs only if the left part succeeds"),
    ]
]

# Variable assignments such as FOO=bar, export FOO=bar, local -a arr=(...)
ASSIGNMENT = re.compile(
    r"^(?:(?:export|local|typeset|readonly|declare)\s+(?:-\w+\s+)*)?" r"[A-Za-z_]\w*(?:\[[^\]]*\])?\+?="
)


def has_comment(code: str) -> bool:
    """Return True if the line already has a real (unquoted) # comment."""
    quote: str | None = None
    prev = ""
    for ch in code:
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "#" and prev in ("", " ", "\t", ";", "&", "|", "("):
            return True
        prev = ch
    return False


def explain(line: str) -> str | None:
    """Return a beginner note for a line, or None if it should be skipped."""
    code = line.strip()
    if not code or code.startswith("#"):
        return None
    if code.endswith("\\") or ASSIGNMENT.match(code) or has_comment(code):
        return None
    for pattern, note in RULES:
        if pattern.search(code):
            return note
    return None


def annotate_text(text: str) -> tuple[str, int]:
    """Return the annotated text and the number of comments added."""
    out: list[str] = []
    count = 0
    for line in text.splitlines():
        note = explain(line)
        if note:
            out.append(f"{line.rstrip()}    # {note}")
            count += 1
        else:
            out.append(line)
    return "\n".join(out) + "\n", count


def process(src: str, dst: str) -> tuple[str, int, str | None]:
    """Worker: annotate one file. Errors are returned, not logged, so the main process logs them."""

    try:
        text = Path(src).read_text(encoding="utf-8")
        result, count = annotate_text(text)
        atomic_write(Path(dst), result, encoding="utf-8")
        return src, count, None
    except Exception as exc:  # reported via loguru in the main process
        return src, 0, f"{type(exc).__name__}: {exc}"


def collect(target: Path) -> Iterator[Path]:
    """Yield the target file, or every .zsh file below a directory."""
    if target.is_dir():
        yield from (p for p in rglob(target, "*.zsh") if p.is_file())
    else:
        yield target


def main() -> int:

    from loguru import logger

    parser = argparse.ArgumentParser(description="Annotate zsh scripts with beginner-friendly comments.")
    parser.add_argument("target", type=Path, help="a .zsh file or a directory to scan")
    parser.add_argument("-i", "--in-place", action="store_true", help="overwrite the original files")
    args = parser.parse_args()

    logger.remove()
    logger.add(sys.stderr, level="INFO")

    files = list(collect(args.target))
    if not files:
        logger.error("No .zsh files found at {}", args.target)
        return 1

    jobs = [
        (str(src), str(src if args.in_place else src.with_name(f"{src.stem}.annotated{src.suffix}"))) for src in files
    ]

    failures = 0
    with Pool() as pool:
        futures = [pool.submit(process, src, dst) for src, dst in jobs]
        for (src, _), future in zip(jobs, futures):
            try:
                _, count, error = future.result()
            except Exception:
                failures += 1
                logger.exception("Worker crashed while processing {}", src)
                continue
            if error:
                failures += 1
                logger.error("Failed to annotate {}: {}", src, error)
            else:
                logger.success("{}: added {} comment(s)", src, count)

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
