#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a CLI tool that recursively scans the current directory for HTML files, checks whether their tags are balanced, prints a per-file report with exact positions of unbalanced tags, and can auto-fix files in place by removing unexpected closing tags and appending missing ones.

## Goal
Given no arguments, check every .html and .htm file under the current directory (recursively, skipping heavy and symlinked directories) and report balance problems: tags opened but never closed and closing tags with no matching open tag. With -a/--autofix, rewrite unbalanced files in place: unexpected closing tags are deleted from the source and missing closing tags are inserted before the document tail (before the final body or html close tag when present, otherwise at end of file).

## Interface
Constants: _RGLIB_SKIP_DIRS (skip set: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); VOID_ELEMENTS, a frozenset of the HTML void elements: area, base, br, col, embed, hr, img, input, link, meta, param, source, track, wbr.

- rglob(root, pattern="*", skip_dirs=None): recursive os.scandir walk collecting fnmatch matches, never following symlinks, pruning skip_dirs names (defaults to _RGLIB_SKIP_DIRS), silently skipping unreadable directories; slash-containing patterns delegate to Path.rglob; returns list[Path].
- class TagBalanceChecker(html.parser.HTMLParser): maintains a stack of (lowercased tag, getpos() position) for open non-void elements, an errors list of ("unexpected_closing", tag, position) tuples, a raw_source attribute set via set_source(source: str) -> None, and a fix_needed flag. handle_starttag ignores void elements and pushes otherwise; handle_startendtag ignores self-closing tags; handle_endtag pops the stack when the top matches, and on a mismatch searches down the stack: when a matching open tag exists deeper it pops that entry (the inner tags remain, and will later be reported as missing), otherwise records an unexpected_closing error and sets fix_needed.
- check_html_file(path: Path) -> tuple[bool, list[str]]: returns (is_balanced, issue strings). Unreadable files return (False, ["Could not read file: <e>" prefixed with a warning emoji]); feed errors return (False, ["Parsing error: <e>" prefixed with a warning emoji]). Otherwise issues are: for each leftover stack entry "Missing </<tag>> (opened at line L, col C)"; for each error "Unexpected </<tag>> at line L, col C"; balanced when the list is empty.
- fix_html_file(path: Path) -> bool: read the file (UTF-8, errors replaced) and feed it to a checker (read and parse failures print an error-prefixed message to stderr and return False). Then: locate each unexpected closing tag in the raw text by searching for the literal "</tag>" starting a few characters before the reported position (column minus five, clamped to zero), first case-sensitively then case-insensitively; merge overlapping removal ranges and delete them. Compute the missing closing tags from the remaining open stack in reverse open order, find the insertion point as just after the last occurrence of "</body>" or "</html>" (whichever is found first, searching for body before html), or the end of the file, and insert the concatenated closing tags there. Write the result back with UTF-8 write_text and return True; write failures print an error message to stderr and return False.
- main() -> None: the driver.

CLI: -a/--autofix, store_true, help "Fix files in-place (append missing closing tags, remove unexpected ones)".

## Behavior and Invariants
- File discovery: rglob "*.html" plus rglob "*.htm" on the current directory, deduplicated and sorted. No files found prints an info emoji line "No HTML files found in current directory (recursively)." and returns.
- After discovery print a magnifier emoji line "Found N HTML file(s). Checking...".
- Per file: balanced files print an OK emoji line "<path> - OK"; unbalanced files increment the problem count, print "<path> - <N> issue(s):" followed by one bullet line per issue ("   <bullet> <issue>"), and, when autofixing, either print "   Fixed in-place." (wrench emoji) and increment the fixed count, or print "   Fix failed.".
- Summary: a blank line then "Summary: <ok count> OK, <problem count> with issues"; with autofix also "   <arrow> Fixed <N> file(s) in-place.".
- The checker never raises: read, parse, and write failures are converted into reported messages; a failed autofix leaves the file unmodified.
- Positions come from html.parser getpos() (1-based line, column); the fixer tolerates minor position drift by searching near the reported spot rather than trusting exact offsets.

## Constraints
- ; from __future__ import annotations; typed signatures.
- Stdlib only: argparse, contextlib, fnmatch (fnmatchcase), html.parser (HTMLParser), os, pathlib, re, sys. No third-party dependencies.
- Keep the design: stack-and-errors HTMLParser subclass shared by check and fix; void-element awareness; text-search-based removal ranges merged before deletion; document-tail insertion honoring the last body/html close tag; emoji-decorated report lines.
- Entrypoint: under if __name__ == "__main__", raise SystemExit(main()).

## Known Issues
- The original contained a no-op loop over the error list and an unused token-scanning helper class that was fed but whose results were never read; neither is required by this contract (the fixer works from the checker's error positions and raw string search).
"""

from __future__ import annotations
import argparse
import contextlib
from fnmatch import fnmatchcase
from html.parser import HTMLParser
import os
from pathlib import Path
import re
import sys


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


VOID_ELEMENTS = frozenset({
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
})


class TagBalanceChecker(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.stack = []
        self.errors = []
        self.raw_source = ""
        self.fix_needed = False

    def set_source(self, source: str) -> None:
        self.raw_source = source

    def handle_starttag(self, tag, attrs) -> None:
        if tag.lower() in VOID_ELEMENTS:
            return
        self.stack.append((tag.lower(), self.getpos()))

    def handle_endtag(self, tag) -> None:
        tag = tag.lower()
        if not self.stack or self.stack[-1][0] != tag:
            try:
                idx = len(self.stack) - 1
                while idx >= 0 and self.stack[idx][0] != tag:
                    idx -= 1
                if idx >= 0:
                    self.stack.pop(idx)
                else:
                    self.errors.append(("unexpected_closing", tag, self.getpos()))
                    self.fix_needed = True
            except Exception:
                self.errors.append(("unexpected_closing", tag, self.getpos()))
                self.fix_needed = True
        else:
            self.stack.pop()

    def handle_startendtag(self, tag, attrs) -> None:
        pass


def check_html_file(path: Path) -> tuple[bool, list[str]]:
    try:
        source = path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return False, [f"⚠️  Could not read file: {e}"]
    parser = TagBalanceChecker()
    parser.set_source(source)
    try:
        parser.feed(source)
    except Exception as e:
        return False, [f"⚠️  Parsing error: {e}"]
    missing_closings = [f"Missing </{tag}> (opened at line {pos[0]}, col {pos[1]})" for tag, pos in parser.stack]
    unexpected_closings = [f"Unexpected </{tag}> at line {pos[0]}, col {pos[1]}" for _, tag, pos in parser.errors]
    issues = missing_closings + unexpected_closings
    is_balanced = len(issues) == 0
    return is_balanced, issues


def fix_html_file(path: Path) -> bool:
    try:
        source = path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        print(f"❌ Cannot read '{path}': {e}", file=sys.stderr)
        return False
    parser = TagBalanceChecker()
    parser.set_source(source)
    try:
        parser.feed(source)
    except Exception as e:
        print(f"❌ Parsing error in '{path}': {e}", file=sys.stderr)
        return False
    for _, tag, pos in parser.errors:
        line, col = pos

    class TagScanner(HTMLParser):
        def __init__(self, source) -> None:
            super().__init__()
            self.source = source
            self.chars = list(source)
            self.tokens = []

        def get_char_pos(self, line, col):
            lines = self.source.splitlines(keepends=True)
            idx = 0
            for i in range(line - 1):
                if i < len(lines):
                    idx += len(lines[i])
            return idx + col

        def handle_starttag(self, tag, attrs) -> None:
            if tag.lower() not in VOID_ELEMENTS:
                pos = self.getpos()
                start = self.get_char_pos(*pos)
                end = self.source.find(">", start)
                if end != -1:
                    self.tokens.append(("start", tag, start, end + 1))
                else:
                    self.tokens.append(("start", tag, start, start + len(f"<{tag}")))

        def handle_endtag(self, tag) -> None:
            pos = self.getpos()
            tag_str = f"</{tag}>"
            start = self.source.find(tag_str, self.get_char_pos(*pos))
            if start == -1:
                m = re.search(f"</\\s*{tag}\\s*>", self.source, re.IGNORECASE)
                if m:
                    start = m.start()
            if start != -1:
                self.tokens.append(("end", tag, start, start + len(tag_str)))

        def handle_startendtag(self, tag, attrs) -> None:
            pos = self.getpos()
            start = self.get_char_pos(*pos)
            end = self.source.find(">", start)
            if end != -1:
                self.tokens.append(("startend", tag, start, end + 1))

    scanner = TagScanner(source)
    with contextlib.suppress(Exception):
        scanner.feed(source)
    ranges_to_remove = []
    for _, tag, pos in parser.errors:
        line, col = pos
        base_idx = 0
        for _ in range(line - 1):
            idx = source.find("\n", base_idx)
            if idx == -1:
                break
            base_idx = idx + 1
        target = f"</{tag}>"
        search_start = max(0, base_idx + col - 5)
        idx = source.find(target, search_start)
        if idx != -1:
            ranges_to_remove.append((idx, idx + len(target)))
        else:
            target_lower = target.lower()
            idx = source.lower().find(target_lower, search_start)
            if idx != -1:
                ranges_to_remove.append((idx, idx + len(target)))
    ranges_to_remove.sort()
    merged = []
    for r in ranges_to_remove:
        if merged and r[0] <= merged[-1][1]:
            merged[-1] = merged[-1][0], max(merged[-1][1], r[1])
        else:
            merged.append(r)
    new_source = source
    if merged:
        for start, end in reversed(merged):
            new_source = new_source[:start] + new_source[end:]
    missing_tags = [tag for tag, _ in parser.stack]
    missing_tags.reverse()
    insert_pos = len(new_source)
    for end_tag in ("</body>", "</html>"):
        idx = new_source.rfind(end_tag)
        if idx != -1:
            idx_end = new_source.find(">", idx)
            insert_pos = idx_end + 1 if idx_end != -1 else idx + len(end_tag)
            break
    if missing_tags:
        closing_html = "".join(f"</{tag}>" for tag in missing_tags)
        new_source = new_source[:insert_pos] + closing_html + new_source[insert_pos:]
    try:
        path.write_text(new_source, encoding="utf-8")
        return True
    except Exception as e:
        print(f"❌ Cannot write '{path}': {e}", file=sys.stderr)
        return False


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Check and optionally fix HTML tag balance in files recursively.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "-a",
        "--autofix",
        action="store_true",
        help="Fix files in-place (append missing closing tags, remove unexpected ones)",
    )
    args = parser.parse_args()
    cwd = Path()
    html_files = list(rglob(cwd, "*.html")) + list(rglob(cwd, "*.htm"))
    html_files = sorted(set(html_files))
    if not html_files:
        print("ℹ️  No HTML files found in current directory (recursively).")
        return
    print(f"🔍 Found {len(html_files)} HTML file(s). Checking...")
    fixed_count = 0
    problem_count = 0
    for path in html_files:
        is_balanced, issues = check_html_file(path)
        if is_balanced:
            print(f"✅ {path} — OK")
        else:
            problem_count += 1
            print(f"❌ {path} — {len(issues)} issue(s):")
            for issue in issues:
                print(f"   • {issue}")
            if args.autofix:
                if fix_html_file(path):
                    print("   🔧 Fixed in-place.")
                    fixed_count += 1
                else:
                    print("   ⚠️  Fix failed.")
    print()
    print(f"Summary: {len(html_files) - problem_count} OK, {problem_count} with issues")
    if args.autofix:
        print(f"   → Fixed {fixed_count} file(s) in-place.")


if __name__ == "__main__":
    raise SystemExit(main())
