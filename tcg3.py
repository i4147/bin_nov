#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux utility that writes the clipboard content to a named script file, prepending the right Termux shebang, chmodding it executable, and creating an extension-less symlink when run from a known script directory.

## Interface
Constants:
- TERMUX_SHEBANGS: mapping "python" -> "#!/data/data/com.termux/files/usr/bin/python", "bash" -> "#!/data/data/com.termux/files/usr/bin/bash", "sh" -> "#!/data/data/com.termux/files/usr/bin/sh".
- SCRIPT_DIRS: the set of Path.home()/"bin", Path.home()/"bashbin", and Path.home()/".local"/"bin".

Functions:
- get_clipboard_content() -> str
- detect_script_type(content: str) -> str
- get_shebang_from_filename(filename: str) -> str | None (returns a type NAME such as "python", not a shebang string)
- replace_shebang(content: str, script_type: str) -> str
- create_symlink(script_path: Path) -> None
- main() -> None

## Behavior & Invariants
- get_clipboard_content runs termux-clipboard-get with captured output; subprocess.CalledProcessError prints "Failed to read clipboard: <e>" to stderr and exits 1; FileNotFoundError prints "Error: termux-clipboard-get not found" to stderr and exits 1.
- detect_script_type: blank content returns "unknown"; when the first line is a shebang containing "python" (case-insensitive) the result is "python", or containing "bash" or "sh" the result is "bash"; otherwise the first 500 characters (lowercased) are scored against two indicator lists: python indicators import-space, from-space, def-space, class-space, if __name__, print(, self., __init__, async def, await-space; bash indicators echo-space, cd-space, export-space, if [, if [[, then, elif, fi, done, while-space, for-space, case-space, esac, dollar-paren, dollar-brace, a backtick, and bin/bash plus bin/sh shebang mentions; a strictly higher score wins and ties go to "bash".
- get_shebang_from_filename: suffix .py or .pyw returns "python"; suffixes .sh, .bash, .rb, .pl, .js, .go, .rs return "bash"; anything else returns None.
- replace_shebang: removes one or TWO consecutive leading shebang lines, inserts the python or bash Termux shebang (any other type falls back to bash), joins with newlines, and guarantees the result ends with exactly one newline.
- create_symlink: acts only when the path has a suffix; it links <stem> (extension stripped) in the same directory to the script, printing a confirmation; an existing symlink prints an info message; an existing non-symlink prints a warning; OSError prints a warning to stderr.
- main: requires exactly one argument, otherwise prints a usage line and two example invocations to stderr and exits 1. When the current working directory is in SCRIPT_DIRS (script-dir mode): an empty clipboard prints a warning and uses a bare newline as content, with a shebang inferred from the filename suffix (fallback "bash") prepended; a non-empty clipboard gets its shebang from the filename suffix when possible, else detection from the content, then replace_shebang. The file is written with the message "Created: <path>"; a write OSError prints to stderr and exits 1. In script-dir mode the file is also chmodded 0o755 with a confirmation message, then create_symlink runs. Finally, when the content is non-empty and its first line is a shebang, it is printed after a blank line.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib only: pathlib, subprocess, sys. No argparse; no third-party modules.
"""

from __future__ import annotations
from pathlib import Path
import subprocess
import sys


TERMUX_SHEBANGS = {
    "python": "#!/data/data/com.termux/files/usr/bin/python",
    "bash": "#!/data/data/com.termux/files/usr/bin/bash",
    "sh": "#!/data/data/com.termux/files/usr/bin/sh",
}
SCRIPT_DIRS = {Path.home() / "bin", Path.home() / "bashbin", Path.home() / ".local" / "bin"}


def get_clipboard_content() -> str:
    try:
        result = subprocess.run(["termux-clipboard-get"], capture_output=True, text=True, check=True)
        return result.stdout
    except subprocess.CalledProcessError as e:
        print(f"Failed to read clipboard: {e}", file=sys.stderr)
        sys.exit(1)
    except FileNotFoundError:
        print("Error: termux-clipboard-get not found", file=sys.stderr)
        sys.exit(1)


def detect_script_type(content: str) -> str:
    if not content.strip():
        return "unknown"
    first_line = content.lstrip().split("\n")[0] if content else ""
    if first_line.startswith("#!"):
        if "python" in first_line.lower():
            return "python"
        elif "bash" in first_line.lower() or "sh" in first_line.lower():
            return "bash"
    preview = content[:500].lower()
    python_indicators = [
        "import ",
        "from ",
        "def ",
        "class ",
        "if __name__",
        "print(",
        "self.",
        "__init__",
        "async def",
        "await ",
    ]
    bash_indicators = [
        "echo ",
        "cd ",
        "export ",
        "if [",
        "if [[",
        "then",
        "elif",
        "fi",
        "done",
        "while ",
        "for ",
        "case ",
        "esac",
        "$(",
        "${",
        "`",
        "#!/bin/bash",
        "#!/bin/sh",
    ]
    python_score = sum(1 for ind in python_indicators if ind in preview)
    bash_score = sum(1 for ind in bash_indicators if ind in preview)
    if python_score > bash_score:
        return "python"
    elif bash_score > python_score:
        return "bash"
    else:
        return "bash"


def get_shebang_from_filename(filename: str) -> str | None:
    path = Path(filename)
    suffix = path.suffix.lower()
    if suffix in [".py", ".pyw"]:
        return "python"
    elif suffix in [".sh", ".bash"] or suffix in [".rb", ".pl", ".js", ".go", ".rs"]:
        return "bash"
    return None


def replace_shebang(content: str, script_type: str) -> str:
    lines = content.splitlines()
    if lines and lines[0].startswith("#!"):
        lines.pop(0)
        if lines and lines[0].startswith("#!"):
            lines.pop(0)
    if script_type == "python":
        lines.insert(0, TERMUX_SHEBANGS["python"])
    elif script_type == "bash":
        lines.insert(0, TERMUX_SHEBANGS["bash"])
    else:
        lines.insert(0, TERMUX_SHEBANGS["bash"])
    result = "\n".join(lines)
    return result if result.endswith("\n") else result + "\n"


def create_symlink(script_path: Path) -> None:
    if script_path.suffix:
        symlink_path = script_path.parent / script_path.stem
        if not symlink_path.exists():
            try:
                symlink_path.symlink_to(script_path)
                print(f"  → Created symlink: {symlink_path.name}")
            except OSError as e:
                print(f"  ⚠️  Failed to create symlink: {e}", file=sys.stderr)
        elif symlink_path.is_symlink():
            print(f"  → Symlink already exists: {symlink_path.name}")
        else:
            print(f"  ⚠️  {symlink_path.name} exists but is not a symlink")


def main() -> None:
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <filename>", file=sys.stderr)
        print(f"Example: {sys.argv[0]} myscript.py", file=sys.stderr)
        print(f"Example: {sys.argv[0]} mytool", file=sys.stderr)
        sys.exit(1)
    filename = sys.argv[1]
    output_path = Path(filename)
    cwd = Path.cwd()
    is_script_dir = cwd in SCRIPT_DIRS
    content = get_clipboard_content()
    if not content.strip():
        print("⚠️  Clipboard is empty, creating empty file")
        content = "\n"
        if is_script_dir:
            script_type = get_shebang_from_filename(filename) or "bash"
            content = replace_shebang(content, script_type)
            print(f"✓ Added {script_type} shebang (inferred from filename)")
    else:
        script_type = None
        if is_script_dir:
            script_type = get_shebang_from_filename(filename)
            if not script_type:
                script_type = detect_script_type(content)
                print(f"✓ Detected {script_type} script from content")
            else:
                print(f"✓ Detected {script_type} script from filename extension")
        if is_script_dir and script_type:
            content = replace_shebang(content, script_type)
    try:
        output_path.write_text(content)
        print(f"✓ Created: {output_path}")
    except OSError as e:
        print(f"Error writing file: {e}", file=sys.stderr)
        sys.exit(1)
    if is_script_dir:
        output_path.chmod(0o755)
        print("✓ Made executable (755)")
        create_symlink(output_path)
    if content.strip():
        first_line = content.split("\n")[0]
        if first_line.startswith("#!"):
            print(f"\n📄 Shebang: {first_line}")


if __name__ == "__main__":
    raise SystemExit(main())
