#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a multi-command Termux cleaning tool with five subcommands: strip real ANSI/control sequences from transcripts, literal-clean log files in parallel, deduplicate shell history, import Midnight Commander history, and trim the tail of an audio file.

## Goal
Merges several older cleaners into one CLI. Transcript mode removes genuine terminal escape/control bytes; logs mode removes literal escape-like text (the visible leftover sequences) from every .log file under a root; history mode deduplicates a shell history while dropping junk lines; mc-import appends Midnight Commander's command-line history to the bash history; trim-audio keeps only the last N minutes of an audio file. All file writes use dh.atomic_write (temp file plus rename) except the history append, which appends in place.

## Interface
Constants: DEFAULT_DROP is the string: cd "`printf (a backtick-printf junk pattern); MC_HISTORY = HOME/.local/share/mc/history; BASH_HISTORY = HOME/.bash_history; _RGLIB_SKIP_DIRS is the standard prune-set; ANSI_RE and CONTROL_RE are compiled patterns (CSI and OSC sequences plus charset selectors; and the set of C0 control bytes excluding tab, newline, carriage return); LITERAL_PATTERNS is an ordered tuple of regexes targeting literal escape text: caret-bracket-ESC markers, bracketed SGR sequences like bracket-digits-letters-m, cursor moves, caret-M, charset selectors (B and 0), real ESC-based sequences, carriage returns, and the shift-in/shift-out bytes.

Functions (exact signatures):
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive matcher; never follows symlinks; prunes skip_dirs; fnmatchcase on names; slashed patterns delegate to Path.rglob.
- clean_transcript_text(content: str) -> str: removes ANSI sequences; converts CRLF and lone CR to newline; applies backspace deletion terminal-style (repeatedly deletes the character preceding each backspace); strips NUL then remaining control characters; collapses runs of three or more newlines to two; right-strips each line; guarantees exactly one trailing newline.
- clean_literal_line(line: str) -> str: applies every LITERAL_PATTERNS substitution in order, then collapses runs of two or more spaces to one.
- clean_log_file(job: tuple[Path, bool]) -> tuple[Path, bool]: reads with encoding utf-8 errors ignore, cleans each line preserving line endings, writes back via atomic_write only when changed and not dry-run; OSError yields (path, False); returns (path, changed).
- cmd_transcript / cmd_logs / cmd_history / cmd_mc_import / cmd_trim_audio (each takes argparse.Namespace, returns int).
- dedup_preserving(lines: Sequence[str]) -> list[str]: first-seen-order dedup keyed on the line without its trailing newline; output lines always end with a newline.
- build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int dispatching to args.handler.

CLI: description "Transcript/log/history cleaning."; required subparsers (dest command). transcript: files (nargs="+", type=Path), -o/--output (Path, default None, single output file), -s/--stdout (store_true). logs: root (nargs="?", type=Path, default cwd), -n/--dry-run (store_true), -j/--workers (int, default 4). history: -f/--file (Path, default BASH_HISTORY), -d/--drop (nargs="*", default empty, metavar TEXT, drop lines containing TEXT), -k/--keep-cd-printf (store_true, keeps the DEFAULT_DROP pattern), -b/--backup (store_true), -n/--dry-run (store_true). mc-import: -S/--source (Path, default MC_HISTORY), -D/--dest (Path, default BASH_HISTORY), -a/--allow-dupes (store_true), -n/--dry-run (store_true). trim-audio: input (Path positional), -o/--output (Path, default None), -m/--minutes (float, default 5.0), -B/--bitrate (default 320k). Exit codes: 0 for all handled outcomes, 1 when the MC history source is missing or neither ffmpeg nor moviepy is available.

## Behavior & Invariants
- transcript: per input file read with errors replace; -s prints cleaned text to stdout verbatim (no added newline); -o writes the single output path and prints "Wrote PATH"; otherwise rewrites the input in place and prints "Cleaned: PATH".
- logs: file list is sorted rglob(root, "*.log") when root is a directory, else just root; empty list prints "No .log files found."; processing runs in a ProcessPoolExecutor with max(1, workers) workers; each changed file prints "cleaned: PATH" (or "would clean: PATH" in dry-run), unchanged files print "ok: PATH"; finishes with "Done: N/M file(s) changed."
- history: missing target prints "TARGET does not exist." and returns 0; prints "history length: N" first; drop list is the -d tokens plus DEFAULT_DROP unless -k; a line is dropped when any token is a substring; dry-run prints "Would remove R line(s) (J junk, rest duplicates)." and changes nothing; otherwise -b copies the original to TARGET.bak first, then atomically rewrites and prints "R line(s) removed; U remain."
- mc-import: parses the source for a "[cmdline]" section, capturing each stripped "key=command" value until a blank line or the next bracketed section; missing source prints "MC history not found: SOURCE" to stderr and returns 1; commands are deduplicated preserving order and, unless --allow-dupes, filtered against the destination's existing lines; dry-run prints the would-be commands to stdout and "# would append N command(s)" to stderr; otherwise appends and prints "Appended N command(s) to DEST".
- trim-audio: output defaults to last_MINUTES_minutes.mp3 (minutes formatted compactly); when both ffmpeg and ffprobe are on PATH it probes duration, computes start as max(0, duration minus seconds), and runs ffmpeg -y -ss START -i INPUT -b:a BITRATE OUTPUT, printing "Wrote OUTPUT (last M min of D min)"; otherwise falls back to moviepy's AudioFileClip, subclipped tail, and write_audiofile with the given bitrate at 44100 fps, printing "Wrote OUTPUT".

## Constraints
Stdlib: argparse, collections.abc, fnmatch, os, pathlib, re, shutil, subprocess, sys, typing. Third-party: dh (atomic_write only); moviepy imported lazily in trim-audio; concurrent.futures imported lazily in logs. from __future__ import annotations required. Shebang: #!/data/data/com.termux/files/usr/bin/env python. Keep the plan of small per-command handlers, the ProcessPoolExecutor batching for logs, and atomic writes for all rewrites. Entry point under a __main__ guard calling SystemExit(main()).

## Known Issues
- UNITS-free note not applicable; the trim-audio fallback contains a try/pass/except ImportError that cannot fire because the moviepy import sits outside it: when moviepy is missing the ImportError escapes uncaught. Correct behavior: guard the import so the message "Error: need ffmpeg/ffprobe or moviepy (pip install moviepy)." goes to stderr and the command returns 1 when neither tool path is available.
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import TYPE_CHECKING, Any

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


ANSI_RE: re.Pattern[str] = re.compile(r"\x1b(?:\[[0-9;]*[A-Za-z]|\][^\x07]*\x07|[()][AB012])")
CONTROL_RE: re.Pattern[str] = re.compile(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]")
LITERAL_PATTERNS: tuple[str, ...] = (
    r"\^\[",
    r"\[[\dA-Z;]+m",
    r"\[\d+[A-Z]",
    r"\[[\dA-Z;]+",
    r"\^M",
    r"\(B",
    r"\(0",
    r"\x1b\[[0-9;]*[A-Za-z]",
    r"\x1b\([0-9AB]",
    r"\r",
    r"\x0f",
    r"\x0e",
)
DEFAULT_DROP: str = 'cd "`printf'
MC_HISTORY: Path = Path.home() / ".local" / "share" / "mc" / "history"
BASH_HISTORY: Path = Path.home() / ".bash_history"


def clean_transcript_text(content: str) -> str:
    """Strip real ANSI escapes, CRs, backspaces and control chars."""
    content = ANSI_RE.sub("", content)
    content = content.replace("\r\n", "\n").replace("\r", "\n")
    while "\x08" in content:  # apply backspaces like a terminal would
        content = re.sub(r".\x08", "", content, count=0)
    content = CONTROL_RE.sub("", content.replace("\x00", ""))
    content = re.sub(r"\n{3,}", "\n\n", content)
    lines: list[str] = [line.rstrip() for line in content.splitlines()]
    return "\n".join(lines).rstrip("\n") + "\n"


def clean_literal_line(line: str) -> str:
    """Strip literal ``^[[…``-style escape *text* from one log line."""
    cleaned: str = line
    for pattern in LITERAL_PATTERNS:
        cleaned = re.sub(pattern, "", cleaned)
    return re.sub(r" {2,}", " ", cleaned)


def clean_log_file(job: tuple[Path, bool]) -> tuple[Path, bool]:
    """Literal-clean one .log file; return (path, changed)."""

    path, dry_run = job
    try:
        original: str = path.read_text(encoding="utf-8", errors="ignore")
        updated: str = "".join(clean_literal_line(ln) for ln in original.splitlines(keepends=True))
        if updated != original and not dry_run:
            atomic_write(path, updated, encoding="utf-8")
        return path, updated != original
    except OSError:
        return path, False


def cmd_transcript(args: argparse.Namespace) -> int:
    """Clean ANSI/control sequences from transcript file(s)."""

    for path in args.files:
        original: str = path.read_text(encoding="utf-8", errors="replace")
        cleaned: str = clean_transcript_text(original)
        if args.stdout:
            print(cleaned, end="")
        elif args.output is not None:
            atomic_write(args.output, cleaned, encoding="utf-8")
            print(f"Wrote {args.output}")
        else:
            atomic_write(path, cleaned, encoding="utf-8")
            print(f"Cleaned: {path}")
    return 0


def cmd_logs(args: argparse.Namespace) -> int:
    """Literal-clean every ``*.log`` under a root."""

    from concurrent.futures import ProcessPoolExecutor

    files: list[Path] = sorted(rglob(args.root, "*.log")) if args.root.is_dir() else [args.root]
    if not files:
        print("No .log files found.")
        return 0
    jobs: list[tuple[Path, bool]] = [(p, args.dry_run) for p in files]
    changed: int = 0
    with ProcessPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for path, did_change in pool.map(clean_log_file, jobs):
            changed += 1 if did_change else 0
            print(f"{'would clean' if args.dry_run else 'cleaned'}: {path}" if did_change else f"ok: {path}")
    print(f"Done: {changed}/{len(files)} file(s) changed.")
    return 0


def dedup_preserving(lines: Sequence[str]) -> list[str]:
    """Unique lines in first-seen order."""
    seen: set[str] = set()
    out: list[str] = []
    for line in lines:
        key: str = line.rstrip("\n")
        if key not in seen:
            seen.add(key)
            out.append(line if line.endswith("\n") else line + "\n")
    return out


def cmd_history(args: argparse.Namespace) -> int:
    """Deduplicate a history file, optionally dropping junk lines."""

    target: Path = args.file.expanduser()
    if not target.is_file():
        print(f"{target} does not exist.")
        return 0
    lines: list[str] = target.read_text(encoding="utf-8", errors="ignore").splitlines(keepends=True)
    print(f"history length: {len(lines)}")
    drops: list[str] = list(args.drop) + ([] if args.keep_cd_printf else [DEFAULT_DROP])
    kept: list[str] = [ln for ln in lines if not any(token in ln for token in drops)]
    unique: list[str] = dedup_preserving(kept)
    removed: int = len(lines) - len(unique)
    if args.dry_run:
        print(f"Would remove {removed} line(s) ({len(lines) - len(kept)} junk, rest duplicates).")
        return 0
    if args.backup:
        shutil.copy2(target, target.with_suffix(target.suffix + ".bak"))
    atomic_write(target, "".join(unique), encoding="utf-8")
    print(f"{removed} line(s) removed; {len(unique)} remain.")
    return 0


def cmd_mc_import(args: argparse.Namespace) -> int:
    """Append Midnight Commander's [cmdline] history to bash history."""

    if not args.source.is_file():
        print(f"MC history not found: {args.source}", file=sys.stderr)
        return 1
    capture: bool = False
    commands: list[str] = []
    for raw in args.source.read_text(encoding="utf-8", errors="ignore").splitlines():
        line: str = raw.strip()
        if line == "[cmdline]":
            capture = True
            continue
        if capture:
            if not line or line.startswith("["):
                break
            commands.append(line.split("=", 1)[-1].strip())
    unique: list[str] = dedup_preserving([cmd + "\n" for cmd in commands if cmd])
    existing: set[str] = set()
    if args.dest.is_file() and not args.allow_dupes:
        existing = {ln.rstrip("\n") for ln in args.dest.read_text(errors="ignore").splitlines()}
    fresh: list[str] = [ln for ln in unique if ln.rstrip("\n") not in existing]
    if args.dry_run:
        print("".join(fresh), end="")
        print(f"# would append {len(fresh)} command(s)", file=sys.stderr)
        return 0
    with args.dest.open("a", encoding="utf-8") as sink:
        sink.writelines(fresh)
    print(f"Appended {len(fresh)} command(s) to {args.dest}")
    return 0


def cmd_trim_audio(args: argparse.Namespace) -> int:
    """Keep only the last N minutes of an audio file."""

    from moviepy import AudioFileClip

    output: Path = args.output or Path(f"last_{args.minutes:g}_minutes.mp3")
    seconds: float = args.minutes * 60
    ffmpeg: str | None = shutil.which("ffmpeg")
    ffprobe: str | None = shutil.which("ffprobe")
    if ffmpeg and ffprobe:
        probe = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(args.input),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        duration: float = float(probe.stdout.strip())
        start: float = max(0.0, duration - seconds)
        subprocess.run(
            [ffmpeg, "-y", "-ss", str(start), "-i", str(args.input), "-b:a", args.bitrate, str(output)],
            check=True,
            capture_output=True,
        )
        print(f"Wrote {output} (last {args.minutes:g} min of {duration / 60:.1f} min)")
        return 0
    try:
        pass
    except ImportError:
        print("Error: need ffmpeg/ffprobe or moviepy (pip install moviepy).", file=sys.stderr)
        return 1
    clip: Any = AudioFileClip(str(args.input))
    start_at: float = max(0.0, float(clip.duration) - seconds)
    tail: Any = clip.subclipped(start_at, clip.duration)
    tail.write_audiofile(str(output), bitrate=args.bitrate, fps=44100)
    print(f"Wrote {output}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="Transcript/log/history cleaning.")
    sub = parser.add_subparsers(dest="command", required=True)
    tr = sub.add_parser("transcript", help="Strip real ANSI escapes from a transcript")
    tr.add_argument("files", nargs="+", type=Path)
    tr.add_argument("-o", "--output", type=Path, default=None, help="Output (single file)")
    tr.add_argument("-s", "--stdout", action="store_true")
    tr.set_defaults(handler=cmd_transcript)
    lo = sub.add_parser("logs", help="Strip literal escape text from *.log files")
    lo.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    lo.add_argument("-n", "--dry-run", action="store_true")
    lo.add_argument("-j", "--workers", type=int, default=4)
    lo.set_defaults(handler=cmd_logs)
    hi = sub.add_parser("history", help="Deduplicate + de-junk a shell history file")
    hi.add_argument("-f", "--file", type=Path, default=BASH_HISTORY)
    hi.add_argument("-d", "--drop", nargs="*", default=[], metavar="TEXT", help="Drop lines containing TEXT")
    hi.add_argument(
        "-k", "--keep-cd-printf", action="store_true", help=f"Keep the original junk pattern {DEFAULT_DROP!r}"
    )
    hi.add_argument("-b", "--backup", action="store_true")
    hi.add_argument("-n", "--dry-run", action="store_true")
    hi.set_defaults(handler=cmd_history)
    mc = sub.add_parser("mc-import", help="MC [cmdline] history -> bash history")
    mc.add_argument("-S", "--source", type=Path, default=MC_HISTORY)
    mc.add_argument("-D", "--dest", type=Path, default=BASH_HISTORY)
    mc.add_argument("-a", "--allow-dupes", action="store_true")
    mc.add_argument("-n", "--dry-run", action="store_true")
    mc.set_defaults(handler=cmd_mc_import)
    ta = sub.add_parser("trim-audio", help="Keep the last N minutes of audio")
    ta.add_argument("input", type=Path)
    ta.add_argument("-o", "--output", type=Path, default=None)
    ta.add_argument("-m", "--minutes", type=float, default=5.0)
    ta.add_argument("-B", "--bitrate", default="320k")
    ta.set_defaults(handler=cmd_trim_audio)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
