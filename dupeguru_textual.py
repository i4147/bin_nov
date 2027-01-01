#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement dupeguru-ng, a Textual TUI duplicate-file finder that groups duplicates by content hash or by exact and fuzzy filename matching.

## Goal
An interactive duplicate finder for Termux/Android. The user picks a directory in the TUI (or passes one on the command line), chooses a scan mode and thresholds, and gets a table of duplicate groups with wasted-space statistics. Two strategies: contents mode buckets files by size and then confirms equality with SHA-256; filename mode groups identical lowercase names and additionally links near-identical names with a fuzzy word score.

## Interface
CLI wrapper: argparse (description "dupeguru-ng: Find duplicate files", epilog with usage examples). Positional path, nargs "?", type Path, default Path.cwd(), help "Directory to scan (default: current directory)". A nonexistent path prints "Error: Path does not exist: <path>" to stderr and exits 1; a non-directory prints "Error: Not a directory: <path>" and exits 1. Otherwise launch the app. main() -> None; entry point raise SystemExit(main()) under the main guard.

Helpers (module-level, part of the contract):
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive scandir walk. Skips every symlinked entry; descends only into directory names not in skip_dirs (default _RGLIB_SKIP_DIRS); appends any entry whose name matches pattern via fnmatchcase (directories included); unreadable directories are silently skipped; a pattern containing a slash delegates to Path.rglob.
- format_size(size_bytes: int) -> str: divide by 1024 through B, KB, MB, GB, TB; values past TB fall through to a PB label; always two decimals.
- compute_file_hash(path: Path, chunk_size: int = 8192) -> str: SHA-256 hex digest over the file read in chunks.
- normalize_filename(filename: str) -> list[str]: lowercase stem of the path, split on runs of whitespace, hyphen, underscore, and dot, empty pieces dropped.
- fuzzy_match_score(words1: list[str], words2: list[str], similarity_threshold: float = 0.8) -> float: a word matches when any opposite word has a difflib SequenceMatcher ratio of at least the threshold; score is (2 * matches / (len(words1) + len(words2))) * 100; 0.0 when either list is empty.

_RGLIB_SKIP_DIRS: the standard 23-entry heavy-directory set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

Dataclasses:
- FileEntry(path: Path, size: int, hash: str | None = None, filename_normalized: str = ""); post-init sets filename_normalized to path.name.lower().
- DuplicateGroup(files: list[FileEntry] defaulting to empty, match_score: float = 100.0, reason: str = "exact"); property total_size returns files[0].size * (len(files) - 1), 0 when empty; property size_str formats total_size.

DuplicateFinder(scan_mode: str = "contents", min_size: int = 0, fuzzy_threshold: float = 80.0) with attributes files, duplicates, progress_callback:
- scan_directory(root, progress_callback=None): enumerate rglob(root, "*"), invoke the callback as (index, total, "Scanning: <path>"), keep regular files whose stat size is at least min_size; OSError and PermissionError entries are skipped silently.
- find_duplicates(progress_callback=None) -> list[DuplicateGroup]: resets duplicates and dispatches ("filename" selects filename mode, anything else contents).
- Filename strategy: exact groups keyed by lowercase name (reason "filename_exact", score 100); when fuzzy_threshold > 0, compare every distinct pair of keys (memoized in a set): score from fuzzy_match_score; a pair scoring at least the threshold but below 100 produces one combined group containing the members of both keys (reason "filename_fuzzy").
- Contents strategy: bucket by size, hash only buckets holding more than one file, group by hash (reason "contents", score 100); hash failures (OSError, PermissionError, IOError) are skipped; the callback reports (processed, total_candidates, "Hashing: <path>").

TUI widgets (Textual):
- ScanSettings(Widget): holds scan_mode ("contents"), fuzzy_threshold (80.0), min_size (0). A RadioSet with options Contents and Filename (id scan-mode; index 0 means contents); an integer Input id fuzzy-input defaulting to "80", parsed as float, invalid input resets to 80.0; an integer Input id minsize-input defaulting to "0", parsed as int, invalid resets to 0. Handlers registered with the @on decorator filtered by widget id.
- ResultsTable(Widget): a DataTable (id results-table, row cursor, zebra stripes, header). Columns: Group, Files, Size Each, Wasted Space, Match %, Reason, Sample Path. update_results(duplicates) clears the table and adds one row per non-empty group (row key "group-<n>"); the sample is the first file; sample paths longer than 60 characters are truncated to their last 58 behind an ellipsis; match score prints with one decimal and a percent sign.
- ScanProgress(ModalScreen): centered box with a status Label (id status), a ProgressBar (id progress, no ETA), and a Cancel button (id cancel-btn, error variant) that pops the screen. update_progress(current, total, message="") sets the bar to the percentage (0 when total is not positive) and the status to "<current>/<total> <message>", with messages longer than 50 characters tail-truncated to their last 47 behind an ellipsis.
- DupeGuruApp(App): TITLE "dupeguru-ng", SUB_TITLE "Duplicate File Finder"; bindings q quit, s scan, r refresh, c clear, all shown. Layout: Header; a horizontal split with a 30-wide sidebar (bold Directory label, DirectoryTree rooted at ".", Scan Selected and Clear Results buttons, three statistics labels) and a content pane (path display Static, ScanSettings, results container). Selecting a file sets the selected path to its parent; selecting a directory sets it directly; the display truncates to its last 67 characters behind an ellipsis past 70. Scanning with no selection notifies a warning "Please select a directory first". action_scan builds a fresh DuplicateFinder from the settings widget, pushes ScanProgress, runs scan and find synchronously with a callback marshalled to the UI thread via call_after_refresh, displays results, and always pops the progress screen in a finally block. Statistics labels show files scanned, duplicate-group count, and total wasted space; a completion notification reports the group count. Clear empties the table and stats and notifies "Results cleared". Refresh re-renders when results exist, else warns "No results to refresh".

## Behavior & Invariants
- rglob never follows symlinks; scans run synchronously inside the app with UI updates deferred through call_after_refresh.
- Wasted space per group equals one copy's size times (copies minus 1); total wasted space sums group values.
- Contents mode avoids hashing any size bucket that cannot contain duplicates; filename fuzzy matching is pairwise over distinct lowercase names with memoization, and scores of exactly 100 are excluded because exact groups already cover them.
- Unknown scan_mode values behave as contents mode.

## Constraints
- Third-party pinned dependency: textual (App, ComposeResult, Binding, ModalScreen, Widget, the @on decorator, widgets Button, DataTable, DirectoryTree, Footer, Header, Input, Label, OptionList, ProgressBar, RadioSet, Static, Switch, and containers Container, Horizontal, Vertical).
- Stdlib: argparse, collections, dataclasses, difflib, fnmatch, hashlib, os, pathlib, re, sys, typing.
-  and from __future__ import annotations are required.

## Known Issues
- The CLI validates args.path but never hands it to the app; the documented behavior ("Launch TUI with pre-selected path") requires seeding selected_path (and the path display) from the command-line argument at startup.
- Switch is imported but unused; the import may be kept or dropped.
"""

from __future__ import annotations
import argparse
from collections import defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from fnmatch import fnmatchcase
import hashlib
import os
from pathlib import Path
import re
import sys
from typing import ClassVar

from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import (
    Button,
    DataTable,
    DirectoryTree,
    Footer,
    Header,
    Input,
    Label,
    OptionList,
    ProgressBar,
    RadioSet,
    Static,
    Switch,
)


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


@dataclass
class FileEntry:
    path: Path
    size: int
    hash: str | None = None
    filename_normalized: str = ""

    def __post_init__(self) -> None:
        self.filename_normalized = self.path.name.lower()


@dataclass
class DuplicateGroup:
    files: list[FileEntry] = field(default_factory=list)
    match_score: float = 100.0
    reason: str = "exact"

    @property
    def total_size(self) -> int:
        if not self.files:
            return 0
        return self.files[0].size * (len(self.files) - 1)

    @property
    def size_str(self) -> str:
        return format_size(self.total_size)


def format_size(size_bytes: int) -> str:
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if size_bytes < 1024.0:
            return f"{size_bytes:.2f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.2f} PB"


def compute_file_hash(path: Path, chunk_size: int = 8192) -> str:
    sha256 = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(chunk_size):
            sha256.update(chunk)
    return sha256.hexdigest()


def normalize_filename(filename: str) -> list[str]:

    name = Path(filename).stem.lower()

    words = re.split(r"[\s\-_.]+", name)
    return [w for w in words if w]


def fuzzy_match_score(words1: list[str], words2: list[str], similarity_threshold: float = 0.8) -> float:
    if not words1 or not words2:
        return 0.0

    matches = 0
    for w1 in words1:
        for w2 in words2:
            if SequenceMatcher(None, w1, w2).ratio() >= similarity_threshold:
                matches += 1
                break

    total = len(words1) + len(words2)
    if total == 0:
        return 0.0

    return (2 * matches / total) * 100


class DuplicateFinder:
    # "filename" or "contents"
    def __init__(self, scan_mode: str = "contents", min_size: int = 0, fuzzy_threshold: float = 80.0) -> None:
        self.scan_mode = scan_mode
        self.min_size = min_size
        self.fuzzy_threshold = fuzzy_threshold
        self.files: list[FileEntry] = []
        self.duplicates: list[DuplicateGroup] = []
        self.progress_callback = None

    def scan_directory(self, root: Path, progress_callback=None) -> None:
        self.progress_callback = progress_callback
        self.files = []

        all_files = list(rglob(root, "*"))
        total = len(all_files)

        for i, path in enumerate(all_files):
            if progress_callback:
                progress_callback(i, total, f"Scanning: {path}")

            if not path.is_file():
                continue

            try:
                stat = path.stat()
                if stat.st_size < self.min_size:
                    continue

                self.files.append(FileEntry(path=path, size=stat.st_size, filename_normalized=path.name.lower()))
            except (OSError, PermissionError):
                continue

    def find_duplicates(self, progress_callback=None) -> list[DuplicateGroup]:
        self.duplicates = []

        if self.scan_mode == "filename":
            self._find_by_filename(progress_callback)
        else:
            self._find_by_contents(progress_callback)

        return self.duplicates

    def _find_by_filename(self, progress_callback=None) -> None:

        groups: dict[str, list[FileEntry]] = defaultdict(list)

        for file in self.files:
            key = file.filename_normalized
            groups[key].append(file)

        for key, files in groups.items():
            if len(files) > 1:
                self.duplicates.append(DuplicateGroup(files=files, match_score=100.0, reason="filename_exact"))

        if self.fuzzy_threshold > 0:
            keys = list(groups.keys())
            checked = set()

            for i, key1 in enumerate(keys):
                if progress_callback:
                    progress_callback(i, len(keys), f"Fuzzy matching: {key1}")

                words1 = normalize_filename(key1)
                if not words1:
                    continue

                for key2 in keys[i + 1 :]:
                    if (key1, key2) in checked or (key2, key1) in checked:
                        continue
                    checked.add((key1, key2))

                    words2 = normalize_filename(key2)
                    if not words2:
                        continue

                    score = fuzzy_match_score(words1, words2)
                    if score >= self.fuzzy_threshold and score < 100:
                        combined = groups[key1] + groups[key2]
                        self.duplicates.append(
                            DuplicateGroup(files=combined, match_score=score, reason="filename_fuzzy")
                        )

    def _find_by_contents(self, progress_callback=None) -> None:

        by_size: dict[int, list[FileEntry]] = defaultdict(list)
        for file in self.files:
            by_size[file.size].append(file)

        candidates = [files for files in by_size.values() if len(files) > 1]

        total_candidates = sum(len(c) for c in candidates)
        processed = 0

        for group in candidates:
            hash_groups: dict[str, list[FileEntry]] = defaultdict(list)

            for file in group:
                if progress_callback:
                    processed += 1
                    progress_callback(processed, total_candidates, f"Hashing: {file.path}")

                try:
                    file.hash = compute_file_hash(file.path)
                    hash_groups[file.hash].append(file)
                except (OSError, PermissionError, IOError):
                    continue

            for hash_val, files in hash_groups.items():
                if len(files) > 1:
                    self.duplicates.append(DuplicateGroup(files=files, match_score=100.0, reason="contents"))


class ScanSettings(Widget):
    DEFAULT_CSS = """
    ScanSettings {
        width: 100%;
        height: auto;
        padding: 1 2;
        background: $surface;
    }

    ScanSettings .setting-row {
        height: auto;
        margin: 1 0;
    }

    ScanSettings Label {
        width: 20;
        content-align: left middle;
    }

    ScanSettings RadioSet, ScanSettings Input, ScanSettings Switch {
        width: 1fr;
    }
    """

    scan_mode: str = "contents"
    fuzzy_threshold: float = 80.0
    min_size: int = 0

    def compose(self) -> ComposeResult:
        from textual.containers import Horizontal

        with Horizontal(classes="setting-row"):
            yield Label("Scan Mode:", id="mode-label")
            yield RadioSet(
                OptionList.Option("Contents", id="opt-contents"),
                OptionList.Option("Filename", id="opt-filename"),
                id="scan-mode",
            )

        with Horizontal(classes="setting-row"):
            yield Label("Fuzzy Threshold:", id="fuzzy-label")
            yield Input(value="80", id="fuzzy-input", type="integer")

        with Horizontal(classes="setting-row"):
            yield Label("Min File Size (bytes):", id="minsize-label")
            yield Input(value="0", id="minsize-input", type="integer")

    @on(RadioSet.Changed, "#scan-mode")
    def on_mode_changed(self, event: RadioSet.Changed) -> None:
        self.scan_mode = "contents" if event.value == 0 else "filename"

    @on(Input.Changed, "#fuzzy-input")
    def on_fuzzy_changed(self, event: Input.Changed) -> None:
        try:
            self.fuzzy_threshold = float(event.value)
        except ValueError:
            self.fuzzy_threshold = 80.0

    @on(Input.Changed, "#minsize-input")
    def on_minsize_changed(self, event: Input.Changed) -> None:
        try:
            self.min_size = int(event.value)
        except ValueError:
            self.min_size = 0


class ResultsTable(Widget):
    DEFAULT_CSS = """
    ResultsTable {
        width: 100%;
        height: 1fr;
    }

    ResultsTable DataTable {
        width: 100%;
        height: 100%;
    }
    """

    def compose(self) -> ComposeResult:
        table = DataTable(id="results-table")
        table.cursor_type = "row"
        table.zebra_stripes = True
        table.show_header = True
        yield table

    def update_results(self, duplicates: list[DuplicateGroup]) -> None:
        table = self.query_one("#results-table", DataTable)
        table.clear()

        if not table.columns:
            table.add_column("Group", width=8)
            table.add_column("Files", width=12)
            table.add_column("Size Each", width=12)
            table.add_column("Wasted Space", width=15)
            table.add_column("Match %", width=10)
            table.add_column("Reason", width=15)
            table.add_column("Sample Path", width=60)

        for i, group in enumerate(duplicates, 1):
            if not group.files:
                continue

            sample = group.files[0]
            table.add_row(
                str(i),
                str(len(group.files)),
                format_size(sample.size),
                group.size_str,
                f"{group.match_score:.1f}%",
                group.reason,
                str(sample.path)[:58] + "…" if len(str(sample.path)) > 60 else str(sample.path),
                key=f"group-{i}",
            )


class ScanProgress(ModalScreen):
    DEFAULT_CSS = """
    ScanProgress {
        align: center middle;
    }

    ScanProgress > Container {
        width: 60;
        height: auto;
        background: $surface;
        border: thick $primary;
        padding: 2 4;
    }

    ScanProgress #status {
        width: 100%;
        content-align: center middle;
        margin: 1 0;
    }

    ScanProgress #progress {
        width: 100%;
        margin: 1 0;
    }
    """

    def compose(self) -> ComposeResult:
        from textual.containers import Container

        with Container():
            yield Label("Scanning...", id="status")
            yield ProgressBar(id="progress", show_eta=False)
            yield Button("Cancel", id="cancel-btn", variant="error")

    def update_progress(self, current: int, total: int, message: str = "") -> None:
        progress = self.query_one("#progress", ProgressBar)
        status = self.query_one("#status", Label)

        if total > 0:
            progress.progress = (current / total) * 100
        else:
            progress.progress = 0

        if message:
            if len(message) > 50:
                message = "…" + message[-47:]
            status.update(f"[bold]{current}/{total}[/bold] {message}")

    @on(Button.Pressed, "#cancel-btn")
    def on_cancel(self) -> None:
        self.app.pop_screen()


class DupeGuruApp(App):
    TITLE = "dupeguru-ng"
    SUB_TITLE = "Duplicate File Finder"

    CSS = """
    Screen {
        background: $background;
    }

    #main-container {
        width: 100%;
        height: 100%;
    }

    #sidebar {
        width: 30;
        height: 100%;
        background: $surface;
        border-right: solid $primary;
        padding: 1;
    }

    #content {
        width: 1fr;
        height: 100%;
        padding: 1;
    }

    #path-display {
        width: 100%;
        height: auto;
        margin: 1 0;
        background: $primary-background;
        padding: 1;
        text-align: center;
    }

    #controls {
        height: auto;
        margin: 1 0;
    }

    #controls Button {
        width: 100%;
        margin: 1 0;
    }

    #stats {
        height: auto;
        margin: 1 0;
        padding: 1;
        background: $surface;
    }

    #results-container {
        width: 100%;
        height: 1fr;
    }
    """

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("q", "quit", "Quit", show=True),
        Binding("s", "scan", "Scan", show=True),
        Binding("r", "refresh", "Refresh", show=True),
        Binding("c", "clear", "Clear", show=True),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.finder = DuplicateFinder()
        self.selected_path: Path | None = None

    def compose(self) -> ComposeResult:
        from textual.containers import Container, Horizontal, Vertical

        yield Header()

        with Horizontal(id="main-container"):
            with Vertical(id="sidebar"):
                yield Label("[bold]Directory[/bold]", id="dir-label")
                yield DirectoryTree(".", id="dir-tree")

                with Vertical(id="controls"):
                    yield Button("Scan Selected", id="scan-btn", variant="primary")
                    yield Button("Clear Results", id="clear-btn", variant="warning")

                with Vertical(id="stats"):
                    yield Label("[bold]Statistics[/bold]")
                    yield Label("", id="stat-files")
                    yield Label("", id="stat-dupes")
                    yield Label("", id="stat-space")

            with Vertical(id="content"):
                yield Static("Select a directory to scan", id="path-display")
                yield ScanSettings(id="settings")
                with Container(id="results-container"):
                    yield ResultsTable(id="results")

        yield Footer()

    @on(DirectoryTree.FileSelected)
    def on_file_selected(self, event: DirectoryTree.FileSelected) -> None:
        self.selected_path = event.path.parent
        self._update_path_display()

    @on(DirectoryTree.DirectorySelected)
    def on_directory_selected(self, event: DirectoryTree.DirectorySelected) -> None:
        self.selected_path = event.path
        self._update_path_display()

    def _update_path_display(self) -> None:
        if self.selected_path:
            path_str = str(self.selected_path)
            if len(path_str) > 70:
                path_str = "…" + path_str[-67:]
            self.query_one("#path-display", Static).update(f"[bold]Path:[/bold] {path_str}")

    @on(Button.Pressed, "#scan-btn")
    def on_scan_pressed(self) -> None:
        if not self.selected_path:
            self.notify("Please select a directory first", severity="warning")
            return

        self.action_scan()

    @on(Button.Pressed, "#clear-btn")
    def on_clear_pressed(self) -> None:
        self.action_clear()

    def action_scan(self) -> None:
        if not self.selected_path:
            return

        settings = self.query_one("#settings", ScanSettings)
        self.finder = DuplicateFinder(
            scan_mode=settings.scan_mode, min_size=settings.min_size, fuzzy_threshold=settings.fuzzy_threshold
        )

        progress_screen = ScanProgress()
        self.push_screen(progress_screen)

        def progress_cb(current: int, total: int, message: str = "") -> None:

            self.call_after_refresh(progress_screen.update_progress, current, total, message)

        try:
            self.finder.scan_directory(self.selected_path, progress_cb)

            self.finder.find_duplicates(progress_cb)

            self.call_after_refresh(self._display_results)

        finally:
            self.call_after_refresh(self.pop_screen)

    def _display_results(self) -> None:
        results = self.query_one("#results", ResultsTable)
        results.update_results(self.finder.duplicates)

        total_files = len(self.finder.files)
        total_dupes = len(self.finder.duplicates)
        wasted = sum(g.total_size for g in self.finder.duplicates)

        self.query_one("#stat-files", Label).update(f"Files scanned: {total_files}")
        self.query_one("#stat-dupes", Label).update(f"Duplicate groups: {total_dupes}")
        self.query_one("#stat-space", Label).update(f"Wasted space: {format_size(wasted)}")

        self.notify(f"Found {total_dupes} duplicate groups", severity="information")

    def action_clear(self) -> None:
        results = self.query_one("#results", ResultsTable)
        results.update_results([])

        self.query_one("#stat-files", Label).update("")
        self.query_one("#stat-dupes", Label).update("")
        self.query_one("#stat-space", Label).update("")

        self.notify("Results cleared", severity="information")

    def action_refresh(self) -> None:
        if self.finder.duplicates:
            self._display_results()
        else:
            self.notify("No results to refresh", severity="warning")


def main() -> None:

    parser = argparse.ArgumentParser(
        description="dupeguru-ng: Find duplicate files",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  dupeguru-ng                     Launch TUI
  dupeguru-ng /path/to/scan       Launch TUI with pre-selected path
        """,
    )

    parser.add_argument(
        "path", nargs="?", type=Path, default=Path.cwd(), help="Directory to scan (default: current directory)"
    )

    args = parser.parse_args()

    if not args.path.exists():
        print(f"Error: Path does not exist: {args.path}", file=sys.stderr)
        sys.exit(1)

    if not args.path.is_dir():
        print(f"Error: Not a directory: {args.path}", file=sys.stderr)
        sys.exit(1)

    app = DupeGuruApp()
    app.run()


if __name__ == "__main__":
    raise SystemExit(main())
