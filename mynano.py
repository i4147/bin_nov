#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement mynano.py, a minimal Textual TUI text editor for Termux with open, save, and quit actions and a status log.

## Goal
A keyboard-driven full-screen editor: a large text area, a two-row status log panel, header and footer chrome, an optional file loaded from argv, dirty-state tracking, and confirmation before losing unsaved changes.

## Interface
Class BasicEditor(App) with:
- BINDINGS: list of (key, action, description) triples: o opens a file, s saves, q quits.
- __init__(self, filename: str | None = None) -> None: stores filename; is_dirty False.
- setup_readline(self) -> None: bind tab to completion and install an rlcompleter.Completer over sys.modules as the readline completer (vestigial but must exist).
- compose(self) -> ComposeResult: a Header; a Container holding a TextEditor widget (id editor, name editor) and a TextLog (id log, height 2, panel True, label Status); a Footer.
- on_mount(self) -> None
- action_open_file(self) -> None
- action_save_file(self) -> None
- action_app_quit(self) -> None
- on_text_editor_changed(self, event: TextEditor.Changed) -> None: marks the buffer dirty.
Container and TextLog are imported inside the methods that use them.
Entry: with an argument, argv[1] is the initial filename; construct BasicEditor(filename=...) and run it; no main() function, guarded by if __name__ == "__main__".

## Behavior & Invariants
- on_mount: with a filename, load it UTF-8 into the editor, set the title to "Basic Editor - {filename}" and log "Opened file: {filename}"; FileNotFoundError logs "Error: File '{filename}' not found." and titles "Basic Editor - New File"; any other error logs "Error opening file: {e}" and titles the new-file variant too. Without a filename, log "New file. Use Ctrl+O to open or Ctrl+S to save."
- Open action: prompt for a filename; empty input logs "Open cancelled."; a successful load resets is_dirty; missing or failing files are logged, never raised.
- Save action: without a filename, prompt for a save-as name (empty input logs "Save cancelled." and aborts); write the editor text UTF-8, set the title, log "Saved file: {filename}", clear dirty; write errors are logged.
- Quit action: when the editor holds text and is dirty, ask for confirmation; only an affirmative answer exits, otherwise log "Quit cancelled."; a clean buffer exits immediately.
- All I/O errors are surfaced in the status log; the app must not crash on them.

## Known Issues
- The source assigns and appends to Footer.key_display inside the change handler; Footer has no such writable attribute, so the first keystroke would raise. Fixed behavior: track is_dirty only (plus any standard textual footer mechanism), no direct attribute manipulation.
- Handlers use blocking builtin input() prompts, which stall a running Textual app. Fixed behavior: implement prompts with Textual UI primitives (an input widget or modal screen) that integrate with the event loop.

## Spec Gaps
- TextEditor widget availability depends on the pinned textual version; if the installed textual lacks it, use its current editor widget (TextArea) with the same id and name.

## Constraints
 Stdlib: pathlib, readline, rlcompleter, sys. Third-party: textual (App, ComposeResult, widgets Footer, Header, and the editor widget, containers). No dh.
"""

from __future__ import annotations
from pathlib import Path
import readline
import rlcompleter
import sys

from textual.app import App, ComposeResult
from textual.widgets import Footer, Header, TextEditor


class BasicEditor(App):
    BINDINGS = [("o", "open_file", "Open"), ("s", "save_file", "Save"), ("q", "app_quit", "Quit")]

    def __init__(self, filename: str | None = None) -> None:
        super().__init__()
        self.filename = filename
        self.is_dirty = False

    def setup_readline(self) -> None:
        readline.parse_and_bind("tab: complete")
        readline.set_completer(rlcompleter.Completer(namespace=sys.modules).complete)

    def compose(self) -> ComposeResult:
        from textual.containers import Container
        from textual.log import TextLog

        self.setup_readline()
        yield Header()
        with Container():
            yield TextEditor(id="editor", name="editor")
            yield TextLog(id="log", height=2, panel=True, label="Status")
        yield Footer()

    def on_mount(self) -> None:
        from textual.log import TextLog

        editor = self.query_one(TextEditor)
        log = self.query_one(TextLog)
        if self.filename:
            try:
                with Path(self.filename).open("r", encoding="utf-8") as f:
                    editor.text = f.read()
                self.title = f"Basic Editor - {self.filename}"
                log.write(f"Opened file: {self.filename}")
            except FileNotFoundError:
                log.write(f"Error: File '{self.filename}' not found.")
                self.title = "Basic Editor - New File"
            except Exception as e:
                log.write(f"Error opening file: {e}")
                self.title = "Basic Editor - New File"
        else:
            log.write("New file. Use Ctrl+O to open or Ctrl+S to save.")

    def action_open_file(self) -> None:
        from textual.log import TextLog

        log = self.query_one(TextLog)
        editor = self.query_one(TextEditor)
        try:
            filename = input("Enter filename to open: ")
            if filename:
                self.filename = filename
                with Path(self.filename).open("r", encoding="utf-8") as f:
                    editor.text = f.read()
                self.title = f"Basic Editor - {self.filename}"
                log.write(f"Opened file: {self.filename}")
                self.is_dirty = False
            else:
                log.write("Open cancelled.")
        except FileNotFoundError:
            log.write(f"Error: File '{self.filename}' not found.")
        except Exception as e:
            log.write(f"Error opening file: {e}")

    def action_save_file(self) -> None:
        from textual.log import TextLog

        log = self.query_one(TextLog)
        editor = self.query_one(TextEditor)
        if not self.filename:
            try:
                filename = input("Enter filename to save as: ")
                if filename:
                    self.filename = filename
                else:
                    log.write("Save cancelled.")
                    return
            except Exception as e:
                log.write(f"Error getting filename: {e}")
                return
        try:
            Path(self.filename).write_text(editor.text, encoding="utf-8")
            self.title = f"Basic Editor - {self.filename}"
            log.write(f"Saved file: {self.filename}")
            self.is_dirty = False
        except Exception as e:
            log.write(f"Error saving file: {e}")

    def action_app_quit(self) -> None:
        from textual.log import TextLog

        log = self.query_one(TextLog)
        editor = self.query_one(TextEditor)
        if editor.text and self.is_dirty:
            try:
                confirm = input("You have unsaved changes. Are you sure you want to quit? (y/n): ")
                if confirm.lower() == "y":
                    self.exit()
                else:
                    log.write("Quit cancelled.")
            except Exception as e:
                log.write(f"Error during quit confirmation: {e}")
        else:
            self.exit()

    def on_text_editor_changed(self, event: TextEditor.Changed) -> None:
        self.is_dirty = True
        self.query_one(Footer).key_display = [
            ("o", "Open", "primary"),
            ("s", "Save", "primary"),
            ("q", "Quit", "primary"),
        ]
        if self.is_dirty:
            self.query_one(Footer).key_display.append(("Ctrl+S", "Save", "warning"))


if __name__ == "__main__":
    initial_filename = sys.argv[1] if len(sys.argv) > 1 else None
    app = BasicEditor(filename=initial_filename)
    app.run()
