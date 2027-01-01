#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement cppnew.py, a Termux CLI script that creates a competitive-programming C++ starter file and opens it in an editor.

## Goal
Given a file name, create that file containing a fixed starter template, then open it in the user's editor. Exit code is the editor's return code, or 1 on usage/existence errors, or 130 on interrupt.

## Interface
- Module docstring stating the purpose and "Usage: cppnew <filename.cpp>".
- TEMPLATE: module constant with the starter content: an include of bits/stdc++.h, "using namespace std;", an empty main that sets ios::sync_with_stdio(false) and cin.tie(nullptr), a "// Your code here" comment, and "return 0;".
- cppnew(*args) -> int: args are the CLI words; returns the process exit code. Entry: sys.exit(cppnew(*sys.argv[1:])).

## Behavior
- No args: print "Usage: cppnew <filename.cpp>" and return 1.
- Path is expanded with expanduser. If it already exists: print "Error: {file} already exists" to stderr and return 1. Parent directories are never created.
- Write TEMPLATE and print "Created {file} with basic C++ template".
- Resolve the editor by running ["sh", "-c", 'printf %s "$EDITOR"'] with captured stdout; an empty value falls back to "nano".
- Run [editor, str(file)] inheriting the terminal and return its returncode. FileNotFoundError (editor not installed): print "Error: editor '{editor}' not found" to stderr and return 1. KeyboardInterrupt while editing: return 130.

## Constraints
; no future import; stdlib pathlib, subprocess, sys only.
"""

from pathlib import Path
import subprocess
import sys


TEMPLATE = """\
#include <bits/stdc++.h>
using namespace std;
int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    // Your code here
    return 0;
}
"""


def cppnew(*args):
    if not args:
        print("Usage: cppnew <filename.cpp>")
        return 1

    file = Path(args[0]).expanduser()

    if file.exists():
        print(f"Error: {file} already exists", file=sys.stderr)
        return 1

    file.write_text(TEMPLATE)
    print(f"Created {file} with basic C++ template")

    editor = (
        subprocess.run(["sh", "-c", 'printf %s "$EDITOR"'], capture_output=True, text=True).stdout.strip() or "nano"
    )
    try:
        return subprocess.run([editor, str(file)]).returncode
    except FileNotFoundError:
        print(f"Error: editor '{editor}' not found", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(cppnew(*sys.argv[1:]))
