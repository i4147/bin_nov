#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Neovim plugin manifest syncer that regenerates ~/.config/nvim/lua/plugins/local-plugins.lua from the plugin directories under ~/projects/lua and reports overlaps with the lazy.nvim install directory.

## Goal
Keep the Lua manifest in sync with reality: drop entries whose dir vanished, add newly discovered project directories, guarantee a name field for every plugin, then (phase 2) print which local plugins also exist under the lazy.nvim data directory.

## Interface
- LOCAL_LUA = Path.home() / .config/nvim/lua/plugins/local-plugins.lua; PROJECTS_DIR = Path.home() / projects/lua; LAZY_DIR = Path.home() / .local/share/nvim/lazy.
- expand(path: str) -> Path: expanduser plus resolve.
- name_from_dir(dir_path: str) -> str: the final path component.
- parse_existing(content: str) -> list[dict]: scan for brace blocks whose body contains no nested braces; within each body capture a dir assignment with a double-quoted path (blocks without one are ignored), an optional name assignment with a double-quoted string (falling back to name_from_dir), and an optional lazy assignment of true or false (default True); return dicts with keys dir, name, lazy.
- find_project_plugins() -> list[dict]: a missing PROJECTS_DIR prints a warning and yields []; each sorted non-hidden subdirectory becomes {dir: "~/projects/lua/NAME", name: NAME, lazy: True}.
- format_lua(plugins: list[dict]) -> str: an empty list yields return {} followed by a newline; otherwise return { then one entry per plugin using tab indentation: an opening brace line, a dir line, a name line, a lazy line with true or false, a closing brace-comma line; then a final } and a trailing empty line.
- report_lazy_overlaps(plugins: list[dict]) -> None: prints a phase-2 header with the lazy dir; a missing LAZY_DIR prints a skip note; classifies each plugin name by whether LAZY_DIR/name is a directory, printing the overlap list (each with its local path — computed as the expanduser-resolved Path.home()/projects/lua/name — and its lazy path) and the local-only list.
- main() -> None; entry raises SystemExit(main()).

## Behavior & Invariants
- main prints the projects dir and the output file, gathers the disk plugins keyed by name, and parses the existing manifest when present (otherwise announces that it will be created).
- Existing entries whose expanded dir no longer exists are removed and listed; surviving entries are refreshed from the disk version when the name matches, otherwise kept as-is; new disk plugins are appended and listed as added; the kept list is sorted case-insensitively by name.
- The manifest is written after creating parent directories, even when nothing changed; with neither removals nor additions print "Nothing changed (all plugins already had name + valid dirs)." and otherwise the removed and added lists; always finish with an updated line including the plugin count and the assertion that every plugin now has a name field.
- Phase 2 runs after the write with the kept list.

## Constraints
Shebang line: #!/data/data/com.termux/files/usr/bin/env python. Must include from __future__ import annotations. Stdlib only: os, pathlib, re.
"""

from __future__ import annotations
import os
from pathlib import Path
import re


# ============ CONFIG ============
LOCAL_LUA = Path.home() / ".config/nvim/lua/plugins/local-plugins.lua"
PROJECTS_DIR = Path.home() / "projects/lua"
LAZY_DIR = Path.home() / ".local/share/nvim/lazy"  # LazyVim / lazy.nvim install path
# ================================


def expand(path: str) -> Path:

    return Path(os.path.expanduser(path)).resolve()


def name_from_dir(dir_path: str) -> str:
    """Derive plugin name from the last component of the dir path."""
    return Path(dir_path).name


def parse_existing(content: str) -> list[dict]:
    """
    Extract plugin tables that contain a `dir` field.
    Handles missing `name` and different field order.
    """

    plugins = []

    block_pattern = re.compile(r"\{([^{}]+)\}", re.DOTALL)

    for block in block_pattern.finditer(content):
        body = block.group(1)

        dir_match = re.search(r'dir\s*=\s*"([^"]+)"', body)
        if not dir_match:
            continue

        dir_path = dir_match.group(1)

        name_match = re.search(r'name\s*=\s*"([^"]+)"', body)
        name = name_match.group(1) if name_match else name_from_dir(dir_path)

        lazy_match = re.search(r"lazy\s*=\s*(true|false)", body)
        lazy = True if not lazy_match else lazy_match.group(1) == "true"

        plugins.append({"dir": dir_path, "name": name, "lazy": lazy})

    return plugins


def find_project_plugins() -> list[dict]:
    """Scan PROJECTS_DIR for directories → treat each as a plugin."""
    if not PROJECTS_DIR.is_dir():
        print(f"⚠ Projects directory not found: {PROJECTS_DIR}")
        return []

    plugins = []
    for entry in sorted(PROJECTS_DIR.iterdir()):
        if entry.is_dir() and not entry.name.startswith("."):
            rel_dir = f"~/projects/lua/{entry.name}"
            plugins.append({"dir": rel_dir, "name": entry.name, "lazy": True})
    return plugins


def format_lua(plugins: list[dict]) -> str:
    if not plugins:
        return "return {}\n"

    lines = ["return {"]
    for p in plugins:
        name = p.get("name") or name_from_dir(p["dir"])
        lines.append("\t{")
        lines.append(f'\t\tdir = "{p["dir"]}",')
        lines.append(f'\t\tname = "{name}",')
        lines.append(f"\t\tlazy = {'true' if p['lazy'] else 'false'},")
        lines.append("\t},")
    lines.append("}")
    lines.append("")
    return "\n".join(lines)


def report_lazy_overlaps(plugins: list[dict]) -> None:
    """Phase 2: report local plugins that also exist under ~/.local/share/nvim/lazy"""
    print("\n" + "=" * 60)
    print("Phase 2: Overlap with Lazy install path")
    print(f"Lazy dir: {LAZY_DIR}")
    print("=" * 60)

    if not LAZY_DIR.is_dir():
        print("⚠ Lazy install directory not found – skipping overlap check.")
        return

    overlaps = []
    only_local = []

    for p in plugins:
        name = p["name"]
        lazy_path = LAZY_DIR / name
        if lazy_path.is_dir():
            overlaps.append((name, str(lazy_path)))
        else:
            only_local.append(name)

    if overlaps:
        print(f"\nPlugins that exist in BOTH local projects and Lazy ({len(overlaps)}):")
        for name, path in overlaps:
            print(f"  • {name}")
            print(f"      local : {expand(p['dir'] if False else Path.home() / 'projects/lua' / name)}")
            print(f"      lazy  : {path}")
    else:
        print("\nNo overlapping plugins found.")

    if only_local:
        print(f"\nLocal-only plugins (not in Lazy dir) ({len(only_local)}):")
        for name in only_local:
            print(f"  • {name}")


def main() -> None:
    print(f"Projects dir : {PROJECTS_DIR}")
    print(f"Output file  : {LOCAL_LUA}")
    print()

    disk_plugins = {p["name"]: p for p in find_project_plugins()}
    print(f"Found {len(disk_plugins)} directories under {PROJECTS_DIR}")

    existing = []
    if LOCAL_LUA.exists():
        content = LOCAL_LUA.read_text(encoding="utf-8")
        existing = parse_existing(content)
        print(f"Found {len(existing)} plugins in local-plugins.lua")
    else:
        print("local-plugins.lua does not exist yet – will create it")

    # Keep only existing entries whose directory still exists
    kept = []
    removed = []
    for p in existing:
        full = expand(p["dir"])
        if full.is_dir():
            name = p["name"] or name_from_dir(p["dir"])
            if name in disk_plugins:
                kept.append(disk_plugins[name])
            else:
                kept.append({"dir": p["dir"], "name": name, "lazy": p["lazy"]})
        else:
            removed.append(p.get("name") or p["dir"])

    # Add new plugins found on disk
    existing_names = {p["name"] for p in kept}
    added = []
    for name, p in disk_plugins.items():
        if name not in existing_names:
            kept.append(p)
            added.append(name)

    kept.sort(key=lambda x: x["name"].lower())

    # Write
    new_content = format_lua(kept)
    LOCAL_LUA.parent.mkdir(parents=True, exist_ok=True)
    LOCAL_LUA.write_text(new_content, encoding="utf-8")

    print()
    if removed:
        print("Removed (dir not found):")
        for name in removed:
            print(f"  - {name}")
    if added:
        print("Added:")
        for name in added:
            print(f"  + {name}")
    if not removed and not added:
        print("Nothing changed (all plugins already had name + valid dirs).")

    print(f"\nUpdated {LOCAL_LUA}  ({len(kept)} plugins)")
    print("Every plugin now has a `name` field.")

    # ---------- Phase 2 ----------
    report_lazy_overlaps(kept)


if __name__ == "__main__":
    raise SystemExit(main())
