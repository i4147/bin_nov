#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement fixwhl.py, a CLI tool that renames wheel files in the current directory to canonical <dist>-<version>-py3-none-any.whl names derived from each wheel's embedded METADATA, quarantining conflicts.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`; stdlib collections (defaultdict), email.parser (Parser), pathlib. zipfile.ZipFile and packaging.utils.canonicalize_name are imported locally inside the parse function; packaging is a required dependency there.

Functions:
- `parse_metadata_from_wheel(wheel_path: Path)` — open the wheel as a zip and take the first entry ending .dist-info/METADATA (raise ValueError `missing .dist-info/METADATA` if absent), decode UTF-8 with errors replaced, parse with email Parser, and read Name and Version; raise ValueError `missing Name or Version in METADATA` when either is absent. Return a tuple (dist, version) where dist is the canonicalized name with hyphens replaced by underscores.
- `safe_target_path(dest: Path) -> Path` — return dest if it does not exist, otherwise probe <stem>.1<suffix>, <stem>.2<suffix>, ... until an unused name is found.
- `restore_wheel_names(folder: str | Path) -> None` — create <folder>/_wheel_name_conflicts with exist_ok. Iterate sorted file entries directly in folder, considering only files with .whl suffix. For each: parse metadata; on failure print `SKIP  <name>  (<error>)` and continue. Build the canonical target name; if it exists and differs from the source (compared by resolved paths), move the source into the conflicts dir via safe_target_path and print `CONFLICT <src> -> moved to <moved>`; if the source already has the target name print `OK    <src> -> already correct`; otherwise rename it and print `RENAMED <src> -> <target>`. Collect versions per dist; at the end print `MULTIPLE VERSIONS: <pkg> -> <sorted versions>` for every dist that saw more than one version.

## Behavior
Entry: under main guard, restore_wheel_names(".") — operate on the current directory.
"""

from __future__ import annotations
from collections import defaultdict
from email.parser import Parser
from pathlib import Path


def parse_metadata_from_wheel(wheel_path: Path):
    from zipfile import ZipFile
    from packaging.utils import canonicalize_name

    with ZipFile(wheel_path) as zf:
        meta_name = next((n for n in zf.namelist() if n.endswith(".dist-info/METADATA")), None)
        if meta_name is None:
            raise ValueError("missing .dist-info/METADATA")
        text = zf.read(meta_name).decode("utf-8", errors="replace")
        msg = Parser().parsestr(text)
        name = msg.get("Name")
        version = msg.get("Version")
        if not name or not version:
            raise ValueError("missing Name or Version in METADATA")
        dist = canonicalize_name(name).replace("-", "_")
        return dist, version


def safe_target_path(dest: Path) -> Path:
    if not dest.exists():
        return dest
    i = 1
    while True:
        candidate = dest.with_name(f"{dest.stem}.{i}{dest.suffix}")
        if not candidate.exists():
            return candidate
        i += 1


def restore_wheel_names(folder: str | Path) -> None:
    folder = Path(folder)
    conflict_dir = folder / "_wheel_name_conflicts"
    conflict_dir.mkdir(exist_ok=True)
    versions_by_pkg = defaultdict(set)
    for src in sorted(folder.iterdir()):
        if not src.is_file() or src.suffix != ".whl":
            continue
        try:
            dist, version = parse_metadata_from_wheel(src)
            versions_by_pkg[dist].add(version)
        except Exception as e:
            print(f"SKIP  {src.name}  ({e})")
            continue
        dest = folder / f"{dist}-{version}-py3-none-any.whl"
        if dest.exists() and dest.resolve() != src.resolve():
            moved = safe_target_path(conflict_dir / src.name)
            src.rename(moved)
            print(f"CONFLICT {src.name} -> moved to {moved.name}")
        elif dest.resolve() == src.resolve():
            print(f"OK    {src.name} -> already correct")
        else:
            src.rename(dest)
            print(f"RENAMED {src.name} -> {dest.name}")
    for pkg, versions in sorted(versions_by_pkg.items()):
        if len(versions) > 1:
            print(f"MULTIPLE VERSIONS: {pkg} -> {sorted(versions)}")


if __name__ == "__main__":
    restore_wheel_names(".")
