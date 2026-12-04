#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations
from collections import Counter
from functools import partial
from multiprocessing import Pool
from pathlib import Path
import re
from typing import Callable, Final

from dh import atomic_write, get_files


SH_SHEBANG: Final = "#!/data/data/com.termux/files/usr/bin/bash"
ZSH_SHEBANG: Final = "#!/data/data/com.termux/files/usr/bin/zsh"
PY_SHEBANG: Final = "#!/data/data/com.termux/files/usr/bin/env python"

# group 1 is the interpreter name: python, python3, python3.12, sh, bash, zsh
SHEBANG_PATTERN = re.compile(r"^#!.*?\b(python[23]?(?:\.\d+)?|bash|zsh|sh)\b.*$", re.MULTILINE)

# ext -> (unified shebang, predicate that accepts an interpreter name for this ext)
EXT_RULES: Final[dict[str, tuple[str, Callable[[str], bool]]]] = {
    ".py": (PY_SHEBANG, lambda name: name.startswith("python")),
    ".sh": (SH_SHEBANG, lambda name: name in ("sh", "bash")),
    ".zsh": (ZSH_SHEBANG, lambda name: name == "zsh"),
}

SKIP_LABELS: Final = {
    "symlink": "Skipped (symlinks)",
    "unsupported": "Unsupported shebang",
    "wrong family": "Shebang doesn't match extension",
}


def find_files(directory: Path) -> list[Path]:
    return list(get_files(directory, ext=list(EXT_RULES)))


def process_file(path: Path, root_dir: Path) -> tuple[Path, str, str | None, str]:
    """Return (path, status, detail, rel_path).
    status is one of: added, updated, unchanged, skipped, error."""
    rel_path = str(path.relative_to(root_dir))
    if path.is_symlink():
        return path, "skipped", "symlink", rel_path

    rule = EXT_RULES.get(path.suffix)
    if rule is None:
        return path, "skipped", "unsupported", rel_path
    new_shebang, accepts = rule

    try:
        content = path.read_text(encoding="utf-8")
        if not content.startswith("#!"):
            atomic_write(path, f"{new_shebang}\n{content}", encoding="utf-8")
            return path, "added", None, rel_path

        first_line, _, rest = content.partition("\n")
        match = SHEBANG_PATTERN.match(first_line)
        if match is None:
            return path, "skipped", "unsupported", rel_path
        if not accepts(match.group(1)):
            return path, "skipped", "wrong family", rel_path
        if first_line.strip() == new_shebang:
            return path, "unchanged", None, rel_path

        atomic_write(path, f"{new_shebang}\n{rest}", encoding="utf-8")
        return path, "updated", None, rel_path
    except (OSError, UnicodeError) as e:
        return path, "error", str(e), rel_path


def main() -> int:
    current_dir = Path.cwd()
    print(f"📁 Scanning directory: {current_dir}")
    print("-" * 40)
    files = find_files(current_dir)
    if not files:
        print("No .py, .sh or .zsh files found.")
        return 0
    print(f"Found {len(files)} files to check.")
    print("-" * 40)

    added: list[str] = []
    updated: list[str] = []
    errors: list[tuple[str, str]] = []
    skipped: Counter[str] = Counter()
    unchanged = 0

    worker = partial(process_file, root_dir=current_dir)
    with Pool(processes=8) as pool:
        for _path, status, detail, rel_path in pool.imap_unordered(worker, files, chunksize=4):
            if status == "added":
                added.append(rel_path)
            elif status == "updated":
                updated.append(rel_path)
            elif status == "unchanged":
                unchanged += 1
            elif status == "skipped":
                skipped[detail] += 1
            else:
                errors.append((rel_path, detail))

    if updated:
        print(f"\n✅ Updated existing shebangs in {len(updated)} files:")
        print("-" * 40)
        for rel in sorted(updated):
            print(f"  ✏️  {rel}")
    if added:
        print(f"\n➕ Added new shebang to {len(added)} files:")
        print("-" * 40)
        for rel in sorted(added):
            print(f"  ➕ {rel}")
    if not updated and not added:
        print("\n✅ No files needed updating.")

    print("\n" + "=" * 40)
    print("📊 Summary:")
    print(f"  ✏️  Updated existing shebangs: {len(updated)} files")
    print(f"  ➕ Added new shebangs: {len(added)} files")
    for key, label in SKIP_LABELS.items():
        print(f"  ⏭️  {label}: {skipped[key]} files")
    print(f"  ⏭️  Already correct: {unchanged} files")
    print(f"  📝 Total processed: {len(files)} files")
    if errors:
        print(f"  ❌ Errors: {len(errors)} files")
        print("\n❌ Errors:")
        for rel, err in sorted(errors):
            print(f"  - {rel}: {err}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
