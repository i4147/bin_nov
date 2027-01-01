#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Indent or unindent a line range of a text file in place, keeping a .bak backup.

## Interface
- main(): the whole CLI; entry raise SystemExit(main()). No argparse, no __future__ import.

## Behavior & Invariants
- CLI: python indenter_unindenter.py [+] filename.py <fromline> <toline> (1-based, inclusive). Default mode is unindent; a literal "+" as the first argument switches to indent mode and is consumed.
- Exactly 3 remaining arguments are required (or -h/--help triggers help); otherwise print the usage block, including the note "(default: unindent; add + to indent)", and exit 1.
- Line numbers must parse as integers ("Error: line numbers must be integers." exit 1). The file is read fully with readlines (utf-8) before range validation: start below 1, end beyond the file length, or start above end prints "Error: invalid range {start}-{end} (file has {n} lines)." and exits 1.
- Backup: shutil.copyfile to filename + ".bak" BEFORE any modification, after validation passes.
- Indent mode prefixes each line in range with exactly 4 spaces. Unindent mode removes one leading tab, or otherwise removes up to 4 leading spaces (whichever is smaller), leaving any deeper indentation intact.
- The file is rewritten utf-8 and "{Indented|Unindented} lines {start}-{end} in {filename}. Backup saved as {filename}.bak" is printed; exit code 0.

## Constraints
Stdlib only: shutil, sys. Termux shebang.
"""

import shutil
import sys


def main():
    args = sys.argv[1:]

    # Indent only when "+" is the first argument; otherwise default to unindent
    mode = "unindent"
    if args and args[0] == "+":
        mode = "indent"
        args = args[1:]

    if len(args) != 3 or args[0] in ("-h", "--help"):
        print("Usage: python indenter_unindenter.py [+] filename.py <fromline> <toline>")
        print("  (default: unindent; add + to indent)")
        sys.exit(1)

    filename = args[0]

    try:
        start, end = int(args[1]), int(args[2])
    except ValueError:
        print("Error: line numbers must be integers.")
        sys.exit(1)

    with open(filename, "r", encoding="utf-8") as f:
        lines = f.readlines()

    if start < 1 or end > len(lines) or start > end:
        print(f"Error: invalid range {start}-{end} (file has {len(lines)} lines).")
        sys.exit(1)

    # Keep a backup before modifying the file
    shutil.copyfile(filename, filename + ".bak")

    for i in range(start - 1, end):
        line = lines[i]
        if mode == "indent":
            lines[i] = "    " + line
        else:
            # Remove up to 4 leading spaces (or one leading tab)
            if line.startswith("\t"):
                lines[i] = line[1:]
            else:
                spaces = len(line) - len(line.lstrip(" "))
                lines[i] = line[min(spaces, 4) :]

    with open(filename, "w", encoding="utf-8") as f:
        f.writelines(lines)

    action = "Indented" if mode == "indent" else "Unindented"
    print(f"{action} lines {start}-{end} in {filename}. Backup saved as {filename}.bak")


if __name__ == "__main__":
    raise SystemExit(main())
