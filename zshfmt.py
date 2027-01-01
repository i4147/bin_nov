#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an in-place .zsh formatter that trims trailing whitespace and collapses blank-line runs under tree-sitter syntax-error protection, reporting per-file byte deltas in a parallel, column-aligned rich table.

## Goal
Given command-line inputs (paths or directories; default "."), collect .zsh files and zsh dotfiles, format each in place, and print one line per file "[i/total]  name  delta" plus a summary; delta is bytes freed (positive), bytes added (negative), or 0. Requires Python 3.12+ (exit with a message otherwise).

## Interface
- _RGLIB_SKIP_DIRS: the standard skip set (VCS dirs, __pycache__, caches, venv/env variants, node_modules, site-packages, dist/build/target, IDE dirs, .gradle, __pypackages__, .env).
- rglob(root, pattern="*", skip_dirs=None): scandir-based recursive matcher returning matching paths; never follows symlinks (symlinked files and dirs are skipped), prunes skip_dirs names, swallows OSError on unreadable directories, and delegates to Path.rglob when the pattern contains a slash.
- ZSH_DOTFILES frozenset: .zshrc, .zshenv, .zprofile, .zlogin, .zlogout, .zpreztorc.
- format_zsh(content: str) -> str.
- process_file(path_str: str) -> tuple[str, int] (module-level so multiprocessing can pickle it).
- collect_files(inputs: list[str]) -> list[Path].
- main() -> int.

## Behavior & Invariants
- Dependency policy: import tree_sitter (Language, Parser) with tspack for the language (tspack.get_language("zsh")), falling back to tree_sitter_zsh via Language(tree_sitter_zsh.language()); a missing tree-sitter/tspack dependency exits with "Missing dependency: ... Install with: pip install tree-sitter tspack (or tree-sitter-zsh)"; a missing rich exits with "Missing dependency: ... Install with: pip install rich".
- format_zsh transformations: strip trailing spaces and tabs from every line; collapse runs of more than two blank lines down to two; guarantee exactly one final newline. Guard: parse the original with the zsh parser; if parsing fails at any point, or the reformatted text has parse errors where the original had none, return the original unchanged.
- process_file: read UTF-8 (OSError or UnicodeDecodeError returns (name, 0)); format; write back only when changed (write errors also yield delta 0); return the UTF-8 byte delta.
- collect_files: directories are scanned with sorted rglob("*") keeping files whose suffix is .zsh or whose name is in ZSH_DOTFILES; plain file arguments pass through; dedupe by resolved path preserving first-seen order.
- main: argument defaults to ["."]; multiprocessing Pool with imap so report order matches file order; column widths derive from console width (delta column right-justified in width 10, filename width max(8, remaining) truncated with an ellipsis); prefix "[{i}/{total}]" in cyan with four-space gutters; delta colored yellow when positive, green when negative, dim when zero; blank line then a summary line: bold yellow "Total space freed: {n:,} bytes", bold green "Total space occupied: {n:,} bytes more", or dim "Total: no change"; always returns 0. The main guard maps KeyboardInterrupt to printing "Interrupted." and exit 130.

## Constraints
Stdlib sys, fnmatch, os, pathlib, multiprocessing. Third-party exactly: tree-sitter with tspack (or tree-sitter-zsh fallback) and rich (Console, Text). No argparse. No from __future__ import.  required.
"""

import sys


if sys.version_info < (3, 12):
    sys.exit("This script requires Python 3.12+")

from fnmatch import fnmatchcase
import os
from pathlib import Path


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


try:
    from tree_sitter import Language, Parser
    import tspack
except ImportError as e:  # pragma: no cover
    try:
        from tree_sitter import Language, Parser
        import tree_sitter_zsh
    except ImportError as e:  # pragma: no cover
        sys.exit(f"Missing dependency: {e}\nInstall with: pip install tree-sitter tspack (or tree-sitter-zsh)")

try:
    from rich.console import Console
    from rich.text import Text
except ImportError as e:  # pragma: no cover
    sys.exit(f"Missing dependency: {e}\nInstall with: pip install rich")


# ---- tree-sitter setup ----------------------------------------------------

try:
    ZSH_LANGUAGE = tspack.get_language("zsh")
except (ImportError, LookupError, NameError):
    ZSH_LANGUAGE = Language(tree_sitter_zsh.language())

ZSH_DOTFILES = frozenset({".zshrc", ".zshenv", ".zprofile", ".zlogin", ".zlogout", ".zpreztorc"})


# ---- formatting -----------------------------------------------------------


def format_zsh(content: str) -> str:
    """
    Apply conservative, safe formatting:
      1. Trim trailing spaces / tabs from each line
      2. Collapse runs of >2 blank lines down to 2
      3. Ensure exactly one trailing newline

    Guarded by tree-sitter: if the reformat would introduce parse errors
    that weren't present in the original, the original text is returned
    unchanged.
    """
    parser = Parser(ZSH_LANGUAGE)

    # Parse the original (to know whether it was valid)
    try:
        orig_tree = parser.parse(content.encode("utf-8"))
        orig_has_err = orig_tree.root_node.has_error
    except Exception:
        return content

    # Line-based safe transformations
    out_lines: list[str] = []
    blank_run = 0
    for line in content.split("\n"):
        line = line.rstrip(" \t")
        if line == "":
            blank_run += 1
            if blank_run <= 2:
                out_lines.append("")
        else:
            blank_run = 0
            out_lines.append(line)

    result = "\n".join(out_lines).rstrip("\n") + "\n"

    # Verify we didn't introduce syntax errors
    try:
        new_tree = parser.parse(result.encode("utf-8"))
        if new_tree.root_node.has_error and not orig_has_err:
            return content
    except Exception:
        return content

    return result


# ---- per-file worker (module-level for multiprocessing) -------------------


def process_file(path_str: str) -> tuple[str, int]:
    """Return (filename, delta) where delta = bytes freed (negative = added)."""
    path = Path(path_str)

    try:
        original = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return (path.name, 0)

    try:
        formatted = format_zsh(original)
    except Exception:
        return (path.name, 0)

    if formatted != original:
        try:
            path.write_text(formatted, encoding="utf-8")
        except OSError:
            return (path.name, 0)

    delta = len(original.encode("utf-8")) - len(formatted.encode("utf-8"))
    return (path.name, delta)


# ---- file discovery -------------------------------------------------------


def collect_files(inputs: list[str]) -> list[Path]:
    files: list[Path] = []
    seen: set[Path] = set()

    for inp in inputs:
        p = Path(inp)
        if p.is_dir():
            for f in sorted(rglob(p, "*")):
                if f.is_file() and (f.suffix == ".zsh" or f.name in ZSH_DOTFILES):
                    rf = f.resolve()
                    if rf not in seen:
                        seen.add(rf)
                        files.append(f)
        elif p.is_file():
            rf = p.resolve()
            if rf not in seen:
                seen.add(rf)
                files.append(p)

    return files


# ---- main -----------------------------------------------------------------


def main() -> int:
    from multiprocessing import Pool

    console = Console()

    args = sys.argv[1:] or ["."]
    files = collect_files(args)
    total = len(files)

    if total == 0:
        console.print("[dim]No .zsh files found.[/dim]")
        return 0

    # Column layout — adapt to terminal width
    #   [i/total]    fname<pad>    delta<rjust>
    prefix_w = len(f"[{total}/{total}]")
    delta_w = 10
    fname_w = max(8, console.width - prefix_w - 4 - delta_w - 4)

    total_delta = 0

    with Pool() as pool:
        # imap keeps the output order stable (1, 2, 3, …) while
        # still running the formatter in parallel across workers.
        for i, (name, delta) in enumerate(pool.imap(process_file, [str(f) for f in files]), start=1):
            total_delta += delta
            prefix = f"[{i}/{total}]"

            disp = name if len(name) <= fname_w else name[: fname_w - 1] + "…"
            num = str(delta).rjust(delta_w)

            line = Text()
            line.append(prefix.ljust(prefix_w), style="cyan")
            line.append("    ")
            line.append(disp.ljust(fname_w))
            line.append("    ")
            if delta > 0:  # bytes reduced  → yellow
                line.append(num, style="yellow")
            elif delta < 0:  # bytes added    → green
                line.append(num, style="green")
            else:  # no change      → dim
                line.append(num, style="dim")

            console.print(line)

    # Summary
    console.print()
    if total_delta > 0:
        console.print(f"[bold yellow]Total space freed: {total_delta:,} bytes[/bold yellow]")
    elif total_delta < 0:
        console.print(f"[bold green]Total space occupied: {-total_delta:,} bytes more[/bold green]")
    else:
        console.print("[bold dim]Total: no change[/bold dim]")

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nInterrupted.")
        sys.exit(130)
