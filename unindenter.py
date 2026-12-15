#!/data/data/com.termux/files/usr/bin/env python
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
