#!/data/data/com.termux/files/usr/bin/env python
import re
import shlex
import sys
from pathlib import Path

ALIAS_RE = re.compile(r"^\s*alias\s+(.+?)=")
NAME_RE = re.compile(r"^[^\s=]+$")


def fail(message):
    print(f"Failure: {message}", file=sys.stderr)
    sys.exit(1)


if len(sys.argv) != 2 or "=" not in sys.argv[1]:
    fail('Usage: add-alias "name=command"')

name, command = sys.argv[1].split("=", 1)
if not NAME_RE.fullmatch(name):
    fail(f"Invalid alias name: {name!r}")
if not command:
    fail("The alias command cannot be empty")

path = Path.home() / ".config/zsh.d/aliases.zsh"
path.parent.mkdir(parents=True, exist_ok=True)

try:
    lines = path.read_text().splitlines() if path.exists() else []
except OSError as exc:
    fail(f"Cannot read {path}: {exc}")

aliases = {}
for line in lines:
    match = ALIAS_RE.match(line)
    if match:
        existing_name = match.group(1).strip()
        if existing_name in aliases:
            fail(f"File already contains duplicate alias names: {existing_name}")
        aliases[existing_name] = line.strip()
    elif line.strip() and not line.lstrip().startswith("#"):
        fail(f"Unexpected line in {path}; file was not changed:\n{line}")

if name in aliases:
    fail(f"Alias {name!r} already exists in {path}")

aliases[name] = f"alias {name}={shlex.quote(command)}"

groups = {"misc": []}
for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    groups[letter] = []

for alias_name, alias_line in aliases.items():
    first = alias_name[0]
    section = first.upper() if first.isalpha() else "misc"
    groups[section].append((alias_name, alias_line))

output = ["# misc (numbers, symbols)"]
output.extend(line for _, line in sorted(groups["misc"]))

for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    output.extend(["", f"# {letter}"])
    output.extend(line for _, line in sorted(groups[letter]))

try:
    path.write_text("\n".join(output) + "\n")
except OSError as exc:
    fail(f"Cannot write {path}: {exc}")

print(f"Success: added alias {name!r} to {path}")
