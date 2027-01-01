#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement dedupath.py, a CLI maintenance script that de-duplicates PATH entries from the current environment and rewrites the user's .bashrc with a single cleaned export PATH line.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`; stdlib os/pathlib only.

Functions:
- `get_path_entries()` — split os.environ PATH on colons, returning an empty list when unset or empty.
- `remove_duplicates_preserve_order(entries)` — keep first occurrences only, skipping empty entries; print each unique entry as it is retained; return the unique list in order.
- `read_bashrc(bashrc_path)` — return its text content, or empty string when the file does not exist.
- `update_bashrc_with_path(bashrc_content, new_path_entries)` — build the export line `export PATH="<colon-joined entries>"` followed by a newline; replace the first existing line whose stripped form starts with export PATH=, otherwise append after a trailing-newline-normalized content; return the updated text.
- `main()`.

## Behavior
main targets <home>/.bashrc. Print `Current PATH entries: <n>`, de-duplicate, print `Unique PATH entries: <n>` and `Removed <d> duplicate(s)`. When nothing was removed print a check-mark line `No duplicates found!` and return without touching any file. Otherwise print a blank line, `Duplicate entries removed:`, and one `  - <entry>` line per dropped entry. Read the current bashrc; when the file exists write its original content to both the bashrc path and a backup path next to it (intended name .bashrc.backup) and print a blank line plus check-mark `Backed up original to <backup path>`; then write the updated content and print check-mark `Updated <bashrc path>`, then a blank line and the note `Note: Run 'source ~/.bashrc' to apply changes to current shell`. Entry: main guard `raise SystemExit(main())`.

## Known Issues
The source built the backup path with with_suffix(".bashrc.backup") on a hidden file; pathlib treats .bashrc as having no suffix, so the actual backup landed at .bashrc.bashrc.backup. The intended behavior is a backup named .bashrc.backup next to the bashrc; implement that.
"""

from __future__ import annotations
import os
from pathlib import Path


def get_path_entries():
    path_str = os.environ.get("PATH", "")
    return path_str.split(":") if path_str else []


def remove_duplicates_preserve_order(entries):
    seen = set()
    unique_entries = []
    for entry in entries:
        if entry and entry not in seen:
            seen.add(entry)
            print(entry)
            unique_entries.append(entry)
    return unique_entries


def read_bashrc(bashrc_path):
    if bashrc_path.exists():
        return bashrc_path.read_text()
    return ""


def update_bashrc_with_path(bashrc_content, new_path_entries):
    new_path_str = ":".join(new_path_entries)
    path_export = f'export PATH="{new_path_str}"\n'
    lines = bashrc_content.split("\n")
    path_line_indices = [i for i, line in enumerate(lines) if line.strip().startswith("export PATH=")]
    if path_line_indices:
        lines[path_line_indices[0]] = path_export.rstrip()
        updated_content = "\n".join(lines)
    else:
        updated_content = bashrc_content.rstrip() + "\n" + path_export
    return updated_content


def main():
    bashrc_path = Path.home() / ".bashrc"
    path_entries = get_path_entries()
    print(f"Current PATH entries: {len(path_entries)}")
    unique_entries = remove_duplicates_preserve_order(path_entries)
    print(f"Unique PATH entries: {len(unique_entries)}")
    print(f"Removed {len(path_entries) - len(unique_entries)} duplicate(s)")
    if len(path_entries) == len(unique_entries):
        print("✓ No duplicates found!")
        return
    print("\nDuplicate entries removed:")
    for entry in path_entries:
        if entry not in unique_entries:
            print(f"  - {entry}")
    bashrc_content = read_bashrc(bashrc_path)
    updated_content = update_bashrc_with_path(bashrc_content, unique_entries)
    backup_path = bashrc_path.with_suffix(".bashrc.backup")
    if bashrc_path.exists():
        bashrc_path.write_text(bashrc_content)
        backup_path.write_text(bashrc_content)
        print(f"\n✓ Backed up original to {backup_path}")
    bashrc_path.write_text(updated_content)
    print(f"✓ Updated {bashrc_path}")
    print("\nNote: Run 'source ~/.bashrc' to apply changes to current shell")


if __name__ == "__main__":
    raise SystemExit(main())
