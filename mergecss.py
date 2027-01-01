#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Merge and minify all CSS files of the working directory into merged.css.

## Goal
A Termux wrapper around the cleancss tool. Running the script in a directory combines every *.css file there into one minified stylesheet, merged.css, with duplicate rules removed.

## Interface
No functions; work happens under a main guard so the module can also be imported without side effects. Include a module docstring stating the purpose and that usage is simply running the script in the target directory.
Command executed: cleancss -O2 removeDuplicateRules:on *.css -o merged.css (the *.css glob is passed as a literal argument for cleancss itself to expand).

## Behavior & Invariants
- Run the command via dh.runcmd(cmd, show_output=True) so the tool's output is displayed; the returned (rc, stdout, stderr) tuple is ignored.
- No argument parsing and no check that CSS files exist; a missing cleancss binary surfaces as runcmd's nonzero rc and stderr content.
- Never read or write CSS files directly in Python; cleancss produces merged.css.

## Constraints

- External: dh, importing runcmd only — contract: dh.runcmd(cmd: list[str], show_output: bool = False) -> tuple[int, str, str] returning (rc, stdout, stderr); with show_output=True the command's output is shown.
"""

from __future__ import annotations

from dh import runcmd


if __name__ == "__main__":
    cmd = ["cleancss", "-O2", "removeDuplicateRules:on", "*.css", "-o", "merged.css"]
    runcmd(cmd, show_output=True)
