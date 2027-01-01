#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an interactive PATH deduplicator that rewrites ~/.bashrc with a self-replacing generated block.

## Goal
Read the current PATH, split it on colons, drop duplicates (first occurrence wins, empty entries skipped), and after user confirmation append an auto-generated bash section to ~/.bashrc defining P1..Pn variables plus an export line that prepends them to PATH. Interactive Termux/Linux CLI, no argparse.

## Interface
- get_current_path(): os.environ.get("PATH", "").
- parse_path_values(path_string): empty string gives [], otherwise split on ":".
- deduplicate_paths(path_list): order-preserving first-occurrence dedup; empty strings are skipped.
- generate_bash_config(paths): per path (1-based) an assignment P{i}="{path}" and a final "export PATH=$P1:$P2:...:$PATH"; empty input gives ("", "").
- read_bashrc(bashrc_path): file content as utf-8 text, "" when the file is missing.
- find_and_remove_old_config(content): remove the block between the start marker "# === PATH DEDUPLICATION (AUTO-GENERATED) ===" and the end marker "# === END PATH DEDUPLICATION ===" (inclusive); returns the remaining content right-stripped plus a single trailing newline.
- append_to_bashrc(bashrc_path, assignments, export_statement): read, strip any old block, then append a fresh block: the start marker, two explanatory comment lines crediting path_dedup.py, a blank line, the assignments, a blank line, the export statement, the end marker.
- display_results(original_paths, deduplicated_paths, assignments, export_statement): prints a ruled report with counts (original entries, deduplicated entries, duplicates removed), the generated P-assignments, the export statement, per-path details "P{i} = {path}", and a "Removed Duplicates" section listing each path that appeared more than once with its occurrence count.
- backup_bashrc(bashrc_path) -> bool: when the file exists and no backup exists yet, shutil.copy2 it to a ".backup" sibling and print "✓ Backup created: {backup}"; returns whether a backup was created.
- main(): no argparse.

## Behavior & Invariants
- Flow: read PATH (empty prints an error and stops); parse and dedup with progress prints; generate config (no valid paths prints an error and stops); display results; confirm with input "   Continue? (yes/no): " accepting yes or y case-insensitively, anything else prints "Cancelled. No changes made."
- After confirmation: backup, append, success banner plus instructions to source ~/.bashrc and verify with echo $PATH. Write failures are reported and stop the run without crashing.
- Regeneration is idempotent: rerunning replaces the previous generated block.
- Exit code 0 on all non-crash paths.

## Known Issues
The backup target is built with pathlib's with_suffix; because ".bashrc" is a dotfile with no suffix, with_suffix appends the whole argument to the stem and produces ".bashrc.bashrc.backup". The corrected behavior builds the backup path directly so the backup file is named ".bashrc.backup".

## Constraints
; from __future__ import annotations. Stdlib only: collections, os, pathlib, shutil. No argparse; the report and status lines include emoji as shown above.
"""

from __future__ import annotations
from collections import OrderedDict
import os
from pathlib import Path
import shutil


def get_current_path():
    return os.environ.get("PATH", "")


def parse_path_values(path_string):
    if not path_string:
        return []
    return path_string.split(":")


def deduplicate_paths(path_list):
    seen = set()
    deduplicated = OrderedDict()
    for path in path_list:
        if path and path not in seen:
            seen.add(path)
            deduplicated[path] = True
    return list(deduplicated.keys())


def generate_bash_config(paths):
    if not paths:
        return ("", "")
    assignments = []
    for i, path in enumerate(paths, 1):
        assignments.append(f'P{i}="{path}"')
    path_vars = ":".join([f"$P{i}" for i in range(1, len(paths) + 1)])
    export_statement = f"export PATH={path_vars}:$PATH"
    return (assignments, export_statement)


def read_bashrc(bashrc_path):
    if bashrc_path.exists():
        with open(bashrc_path, encoding="utf-8") as f:
            return f.read()
    return ""


def find_and_remove_old_config(content):
    marker_start = "# === PATH DEDUPLICATION (AUTO-GENERATED) ===\n"
    marker_end = "# === END PATH DEDUPLICATION ===\n"
    start_idx = content.find(marker_start)
    if start_idx != -1:
        end_idx = content.find(marker_end, start_idx)
        if end_idx != -1:
            end_idx += len(marker_end)
            content = content[:start_idx] + content[end_idx:]
    return content.rstrip() + "\n"


def append_to_bashrc(bashrc_path, assignments, export_statement):
    content = read_bashrc(bashrc_path)
    content = find_and_remove_old_config(content)
    new_config = "\n# === PATH DEDUPLICATION (AUTO-GENERATED) ===\n"
    new_config += "# This section was automatically generated by path_dedup.py\n"
    new_config += "# Edit this section or regenerate by running: python3 path_dedup.py\n\n"
    for assignment in assignments:
        new_config += assignment + "\n"
    new_config += "\n" + export_statement + "\n"
    new_config += "# === END PATH DEDUPLICATION ===\n"
    with open(bashrc_path, "a", encoding="utf-8") as f:
        f.write(new_config)


def display_results(original_paths, deduplicated_paths, assignments, export_statement):
    print("-" * 40)
    print("PATH DEDUPLICATION RESULTS")
    print("-" * 40)
    print("\n📊 Summary:")
    print(f"   Original PATH entries:      {len(original_paths)}")
    print(f"   Deduplicated entries:       {len(deduplicated_paths)}")
    print(f"   Duplicates removed:         {len(original_paths) - len(deduplicated_paths)}")
    print("\n📝 Generated Variables:")
    for i, assignment in enumerate(assignments, 1):
        print(f"   {assignment}")
    print("\n📤 Export Statement:")
    print(f"   {export_statement}")
    print("\n🔍 Details of Deduplicated Paths:")
    for i, path in enumerate(deduplicated_paths, 1):
        print(f"   P{i} = {path}")
    if len(original_paths) > len(deduplicated_paths):
        print("\n⚠️  Removed Duplicates:")
        removed = set(original_paths) - set(deduplicated_paths)
        seen = set()
        for path in original_paths:
            if path in removed and path not in seen:
                count = original_paths.count(path)
                if count > 1:
                    print(f"   {path} (appeared {count} times)")
                    seen.add(path)
    print("\n" + "=" * 40)


def backup_bashrc(bashrc_path):
    if bashrc_path.exists():
        backup_path = bashrc_path.with_suffix(".bashrc.backup")
        if not backup_path.exists():
            shutil.copy2(bashrc_path, backup_path)
            print(f"✓ Backup created: {backup_path}")
            return True
    return False


def main():
    print("\n🚀 Clash of Clans TH18 BASE deduplicator...")
    home_dir = Path.home()
    bashrc_path = home_dir / ".bashrc"
    print("\n📌 Reading current PATH environment variable...")
    path_string = get_current_path()
    if not path_string:
        print("❌ Error: PATH environment variable is empty!")
        return
    original_paths = parse_path_values(path_string)
    print(f"✓ Found {len(original_paths)} PATH entries")
    print("\n🔄 Deduplicating PATH values...")
    deduplicated_paths = deduplicate_paths(original_paths)
    print(f"✓ Deduplicated to {len(deduplicated_paths)} unique entries")
    print("\n⚙️  Generating bash configuration...")
    assignments, export_statement = generate_bash_config(deduplicated_paths)
    if not assignments:
        print("❌ Error: No valid paths to export!")
        return
    display_results(original_paths, deduplicated_paths, assignments, export_statement)
    print("\n💾 Preparing to save to ~/.bashrc")
    response = input("   Continue? (yes/no): ").strip().lower()
    if response not in ["yes", "y"]:
        print("❌ Cancelled. No changes made.")
        return
    backup_bashrc(bashrc_path)
    print("\n✍️  Appending configuration to ~/.bashrc...")
    try:
        append_to_bashrc(bashrc_path, assignments, export_statement)
        print(f"✓ Successfully saved to {bashrc_path}")
    except Exception as e:
        print(f"❌ Error writing to {bashrc_path}: {e}")
        return
    print("\n" + "=" * 40)
    print("🎉 SUCCESS! Configuration saved to ~/.bashrc")
    print("-" * 40)
    print("\n📋 To activate the new PATH configuration, run one of:")
    print("   source ~/.bashrc")
    print("   # or")
    print("   . ~/.bashrc")
    print("\n💡 Then verify with:")
    print("   echo $PATH")
    print("\n✨ Done!")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n\n❌ Interrupted by user.")
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
