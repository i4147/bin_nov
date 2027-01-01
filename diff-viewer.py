#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Git diff viewer that saves the diff between HEAD~N and HEAD as a .diff file and optionally browses it in a colored, searchable curses pager.

## Goal
Termux CLI (python diff-viewer.py [N] [options]) on pygit2 only, never shelling out to git. It diffs HEAD against N first-parent commits back, writes the patch to a .diff file by default, and can list changed paths, print a diffstat, or open a full-screen pager with search. Exit 0 on success; setup failures exit 1 via the parser.

## Interface
prog "diff_viewer.py", version "2.0.0" (action version printing "{prog} {version}"), RawDescriptionHelpFormatter, epilog listing examples and viewer keys (PgUp/PgDn page, Up/Down line, g/G top/bottom, slash search, n/N next/previous match, q/Esc quit).
Positional n nargs "?" type positive_int default 1 metavar N. Flags: -r/--repo Path default Path.cwd() (path inside the repository); -o/--output Path (default "{new short sha}_vs_{base label}.diff" in the CWD); -U/--context type non_negative_int default 3 metavar LINES; -b/--brief, -s/--stat, -n/--no-save, -N/--no-pager, -O/--no-color, all store_true; -v/--version.
Types: positive_int/non_negative_int raise argparse.ArgumentTypeError with "expected a whole number, got {value!r}", "N must be 1 or greater", "value must be 0 or greater".
Constants: PAIR_ADD/DEL/HUNK/HEADER = 1..4; HEADER_PREFIXES is the tuple diff --git, "index ", "--- ", "+++ ", new file, deleted file, similarity, "rename ", "copy ", old mode, new mode, Binary files; KIND_TO_PAIR maps add, del, hunk, header to those pairs.
Functions: positive_int(value: str) -> int; non_negative_int(value: str) -> int; open_repo(path: Path) -> pygit2.Repository; resolve_base(head: pygit2.Commit, n: int); head_diff(repo: pygit2.Repository, n: int, context: int) -> tuple; save_patch(patch: str, path: Path) -> None; brief_report(diff: pygit2.Diff, repo: pygit2.Repository) -> list[str]; stat_report(diff: pygit2.Diff, use_color: bool) -> str; classify(line: str) -> str; init_colors() -> bool; prompt(stdscr: Any, text: str) -> str; viewer(stdscr: Any, lines: list[str], use_color: bool) -> None; main(argv: list[str] | None = None) -> int.

## Behavior and Invariants
open_repo uses pygit2.discover_repository (searches upward); none found raises pygit2.GitError "no git repository found at or above {path}".
resolve_base walks first parents N times; returning None means before the first commit; stepping past the root raises GitError "HEAD~{n} is beyond the start of history (at most {step} step(s) back are possible)".
head_diff: an unresolvable HEAD raises GitError "cannot resolve HEAD: {cause}"; a None base diffs HEAD's tree against an empty tree, base label "empty"; otherwise the base commit's tree and short id are used; the diff is created with context_lines, returning (head commit, base label, diff).
main: GitError during setup exits via parser.exit(1, "error: {exc}" plus a newline). patch is diff.patch or "". Unless -n, save the patch to the output path (parents created, UTF-8 with errors=replace) and print "saved diff to {resolved path}" before brief, stat, and viewer modes. -b prints one line per delta: "R {old} -> {new}", "D {old}", else the status letter plus the new path, all relative to the CWD; none means "no changes between HEAD~{n} and HEAD". -s prints diff.stats.format(GIT_DIFF_STATS_FULL, 80) or the no-changes line; use_color is accepted but the diffstat is never ANSI-colored. The viewer runs only when stdout is a TTY, -N unset, neither -b nor -s; an empty patch prints the no-changes line instead. Returns 0 after successful setup.
classify order: header prefixes first, then @@ hunks, then + adds, then - deletions, else context.
curses viewer: hidden cursor (failure ignored); colors only when supported, default colors with black background fallback; green adds, red deletions, cyan hunks, yellow bold headers; -O disables color entirely. Lines render truncated to width minus one. Status bar on the last line in reverse video: " {top+1}-{end}/{total}  q quit  / search  n/N next/prev" plus "{k}/{m} '{query}'" or "no match '{query}'". Keys: q/Q/Escape quit; arrow and page keys scroll; g/G jump top/bottom; slash prompts on the last line (echo on, input decoded with errors=replace), gathering case-sensitive substring matches, jumping so the match sits about a third of a page down; n/N cycle matches; resize and unknown keys just redraw. Scroll stays clamped.
The viewer gets the patch with tabs expanded to four spaces, split into lines.

## Constraints
Stdlib: argparse, curses, functools, os, pathlib, sys, typing. Third-party: pygit2 (discover_repository, Repository, head peeling to Commit and Tree, TreeBuilder for the empty tree, diff with context_lines, stats.format, deltas with status_char and paths, GitError). Shebang and annotations future import required.
"""

from __future__ import annotations
import argparse
import curses
import functools
import os
from pathlib import Path
import sys
from typing import Any

import pygit2


__version__: str = "2.0.0"

PAIR_ADD: int = 1
PAIR_DEL: int = 2
PAIR_HUNK: int = 3
PAIR_HEADER: int = 4

HEADER_PREFIXES: tuple[str, ...] = (
    "diff --git",
    "index ",
    "--- ",
    "+++ ",
    "new file",
    "deleted file",
    "similarity",
    "rename ",
    "copy ",
    "old mode",
    "new mode",
    "Binary files",
)

EPILOG: str = """\
examples:
  %(prog)s                       diff HEAD~1 against HEAD and open the viewer
  %(prog)s 3                     diff HEAD~3 against HEAD
  %(prog)s 5 -b                  list changed files between HEAD~5 and HEAD
  %(prog)s 2 --stat              show a diffstat summary and exit
  %(prog)s -U 10 -o review.diff  save with 10 lines of context, no viewer
  %(prog)s --no-save             open the viewer without writing a file

viewer keys:
  PgUp/PgDn  scroll one page       Up/Down   scroll one line
  g / G      jump to top/bottom    /         search (Enter to confirm)
  n / N      next / previous match q / Esc   quit
"""

# ---------------------------------------------------------------- argument types


def positive_int(value: str) -> int:

    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a whole number, got {value!r}")
    if number < 1:
        raise argparse.ArgumentTypeError("N must be 1 or greater")
    return number


def non_negative_int(value: str) -> int:

    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a whole number, got {value!r}")
    if number < 0:
        raise argparse.ArgumentTypeError("value must be 0 or greater")
    return number


# ---------------------------------------------------------------- repository


def open_repo(path: Path) -> pygit2.Repository:
    found = pygit2.discover_repository(str(path))
    if found is None:
        raise pygit2.GitError(f"no git repository found at or above {path}")
    return pygit2.Repository(found)


def resolve_base(head: pygit2.Commit, n: int):
    """Walk N first-parent steps back from HEAD.

    Returns the target commit, or None when the walk passes the root commit
    by exactly one step (the empty tree, i.e. "before the first commit").
    """
    cur = head
    for step in range(n):
        if cur is None:
            raise pygit2.GitError(f"HEAD~{n} is beyond the start of history (at most {step} step(s) back are possible)")
        cur = cur.parents[0] if cur.parents else None
    return cur


def head_diff(repo: pygit2.Repository, n: int, context: int) -> tuple[str,]:
    """Return (head_commit, base_label, diff) for HEAD~N -> HEAD."""
    try:
        head = repo.head.peel(pygit2.Commit)
    except (pygit2.GitError, KeyError) as exc:
        raise pygit2.GitError(f"cannot resolve HEAD: {exc}") from exc

    base = resolve_base(head, n)
    if base is None:
        # Before the first commit: every file in HEAD shows as added.
        old_tree = repo.get(repo.TreeBuilder().write())
        base_label = "empty"
    else:
        old_tree = base.peel(pygit2.Tree)
        base_label = base.short_id

    diff = repo.diff(old_tree, head.peel(pygit2.Tree), context_lines=context)
    return head, base_label, diff


# ---------------------------------------------------------------- output


def save_patch(patch: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(patch, encoding="utf-8", errors="replace")


def brief_report(diff: pygit2.Diff, repo: pygit2.Repository) -> list[str]:
    """One line per changed file: status letter and path relative to the CWD."""
    cwd = Path.cwd()
    workdir = Path(repo.workdir or cwd)
    rows = []

    def rel(path: str) -> str:

        return os.path.relpath(workdir / path, cwd)

    for delta in diff.deltas:
        status = delta.status_char()
        if status == "R":
            rows.append(f"R {rel(delta.old_file.path)} -> {rel(delta.new_file.path)}")
        elif status == "D":
            rows.append(f"D {rel(delta.old_file.path)}")
        else:
            rows.append(f"{status} {rel(delta.new_file.path)}")
    return rows


def stat_report(diff: pygit2.Diff, use_color: bool) -> str:
    return diff.stats.format(pygit2.GIT_DIFF_STATS_FULL, 80)


# ---------------------------------------------------------------- viewer


def classify(line: str) -> str:
    """Return one of: header, hunk, add, del, context."""
    if line.startswith(HEADER_PREFIXES):
        return "header"
    if line.startswith("@@"):
        return "hunk"
    if line.startswith("+"):
        return "add"
    if line.startswith("-"):
        return "del"
    return "context"


def init_colors() -> bool:

    if not curses.has_colors():
        return False
    curses.start_color()
    try:
        curses.use_default_colors()
        bg = -1
    except curses.error:
        bg = curses.COLOR_BLACK
    curses.init_pair(PAIR_ADD, curses.COLOR_GREEN, bg)
    curses.init_pair(PAIR_DEL, curses.COLOR_RED, bg)
    curses.init_pair(PAIR_HUNK, curses.COLOR_CYAN, bg)
    curses.init_pair(PAIR_HEADER, curses.COLOR_YELLOW, bg)
    return True


KIND_TO_PAIR: dict[str, int] = {"add": PAIR_ADD, "del": PAIR_DEL, "hunk": PAIR_HUNK, "header": PAIR_HEADER}


def prompt(stdscr: Any, text: str) -> str:

    h, w = stdscr.getmaxyx()
    curses.echo()
    try:
        stdscr.move(h - 1, 0)
        stdscr.clrtoeol()
        stdscr.addnstr(h - 1, 0, text, w - 1)
        raw = stdscr.getstr(h - 1, len(text), max(1, w - len(text) - 1))
    finally:
        curses.noecho()
    return raw.decode(errors="replace")


def viewer(stdscr: Any, lines: list[str], use_color: bool) -> None:

    try:
        curses.curs_set(0)
    except curses.error:
        pass
    colored = use_color and init_colors()
    stdscr.keypad(True)

    top = 0
    query = ""
    matches: list[int] = []
    match_idx = -1

    def jump_to(line_no: int, page: int) -> int:
        return max(0, min(line_no - page // 3, max(0, len(lines) - page)))

    while True:
        h, w = stdscr.getmaxyx()
        page = max(1, h - 1)
        max_top = max(0, len(lines) - page)
        top = min(max(top, 0), max_top)

        stdscr.erase()
        for row, line in enumerate(lines[top : top + page]):
            attr = curses.color_pair(KIND_TO_PAIR.get(classify(line), 0)) if colored else 0
            if classify(line) == "header" and colored:
                attr |= curses.A_BOLD
            stdscr.addnstr(row, 0, line, w - 1, attr)

        end = min(top + page, len(lines))
        status = f" {top + 1}-{end}/{len(lines)}  q quit  / search  n/N next/prev"
        if query:
            status += f"  [{match_idx + 1}/{len(matches)} '{query}']" if matches else f"  no match '{query}'"
        stdscr.addnstr(h - 1, 0, status.ljust(w - 1), w - 1, curses.A_REVERSE)
        stdscr.refresh()

        key = stdscr.getch()
        if key in (ord("q"), ord("Q"), 27):
            break
        elif key == curses.KEY_DOWN:
            top += 1
        elif key == curses.KEY_UP:
            top -= 1
        elif key == curses.KEY_NPAGE:
            top += page
        elif key == curses.KEY_PPAGE:
            top -= page
        elif key == ord("g"):
            top = 0
        elif key == ord("G"):
            top = max_top
        elif key == ord("/"):
            query = prompt(stdscr, "/")
            matches = [i for i, l in enumerate(lines) if query and query in l]
            match_idx = 0 if matches else -1
            if matches:
                top = jump_to(matches[0], page)
        elif key in (ord("n"), ord("N")) and matches:
            step = 1 if key == ord("n") else -1
            match_idx = (match_idx + step) % len(matches)
            top = jump_to(matches[match_idx], page)
        # KEY_RESIZE and unknown keys just trigger a redraw.


# ---------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:

    parser = argparse.ArgumentParser(
        prog="diff_viewer.py",
        description="Save the diff between HEAD~N and HEAD as a .diff file, then browse it.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "n",
        nargs="?",
        type=positive_int,
        default=1,
        metavar="N",
        help="number of first-parent commits to go back from HEAD (default: 1)",
    )
    parser.add_argument(
        "-r",
        "--repo",
        type=Path,
        default=Path.cwd(),
        help="path inside the repository to inspect (default: current directory)",
    )
    parser.add_argument(
        "-o", "--output", type=Path, help="output file (default: <newsha>_vs_<oldsha>.diff in the current directory)"
    )
    parser.add_argument(
        "-U",
        "--context",
        type=non_negative_int,
        default=3,
        metavar="LINES",
        help="lines of context around each change (default: 3)",
    )
    parser.add_argument(
        "-b",
        "--brief",
        action="store_true",
        help="list only the paths of added, removed, and changed files; skips the viewer",
    )
    parser.add_argument("-s", "--stat", action="store_true", help="print a diffstat summary and exit; skips the viewer")
    parser.add_argument("-n", "--no-save", action="store_true", help="do not write a .diff file")
    parser.add_argument("-N", "--no-pager", action="store_true", help="save the file without opening the viewer")
    parser.add_argument(
        "-O", "--no-color", action="store_true", help="disable colors in the viewer and diffstat output"
    )
    parser.add_argument("-v", "--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)

    try:
        repo = open_repo(args.repo)
        head, base_label, diff = head_diff(repo, args.n, args.context)
    except pygit2.GitError as exc:
        parser.exit(1, f"error: {exc}\n")

    patch = diff.patch or ""

    if not args.no_save:
        out_path = args.output or Path.cwd() / f"{head.short_id}_vs_{base_label}.diff"
        save_patch(patch, out_path)
        print(f"saved diff to {out_path.resolve()}")

    if args.brief:
        rows = brief_report(diff, repo)
        print("\n".join(rows) if rows else f"no changes between HEAD~{args.n} and HEAD")
        return 0

    if args.stat:
        print(stat_report(diff, not args.no_color) or f"no changes between HEAD~{args.n} and HEAD")
        return 0

    if not args.no_pager and sys.stdout.isatty():
        lines = patch.expandtabs(4).splitlines()
        if not lines:
            print(f"no changes between HEAD~{args.n} and HEAD")
            return 0
        curses.wrapper(functools.partial(viewer, lines=lines, use_color=not args.no_color))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
