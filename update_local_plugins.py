#!/data/data/com.termux/files/usr/bin/env python

"""
Sync local-plugins.lua with actual plugin directories under ~/projects/lua
- Removes entries whose `dir` no longer exists
- Adds new directories found in the projects folder
- Ensures every plugin has a `name` field
- Phase 2: report plugins that also exist in LazyVim install path
"""

from __future__ import annotations

import os
import re
from pathlib import Path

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

        plugins.append({
            "dir": dir_path,
            "name": name,
            "lazy": lazy,
        })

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
            plugins.append({
                "dir": rel_dir,
                "name": entry.name,
                "lazy": True,
            })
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
                kept.append({
                    "dir": p["dir"],
                    "name": name,
                    "lazy": p["lazy"],
                })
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
