#!/data/data/com.termux/files/usr/bin/env python
import sys


def main():
    if len(sys.argv) != 4:
        print(f"Usage: python {sys.argv[0]} <input_file> <start_line> <end_line>")
        sys.exit(1)

    path = sys.argv[1]
    try:
        start = int(sys.argv[2])
        end = int(sys.argv[3])
    except ValueError:
        print("Error: start and end line numbers must be integers.")
        sys.exit(1)

    if start < 1 or end < start:
        print("Error: line numbers must satisfy 1 <= start <= end.")
        sys.exit(1)

    with open(path, "r", encoding="utf-8") as f:
        lines = f.readlines()

    end = min(end, len(lines))

    for i in range(start - 1, end):
        line = lines[i]
        leading_spaces = len(line) - len(line.lstrip(" "))
        lines[i] = line[min(4, leading_spaces) :]

    with open(path, "w", encoding="utf-8") as f:
        f.writelines(lines)

    print(f"Removed up to 4 leading spaces from lines {start} to {end} of {path}.")


if __name__ == "__main__":
    main()
