#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations
import argparse
import fnmatch
import os
from pathlib import Path
import subprocess
import tempfile
from typing import Iterator

from dh import atomic_write, get_nobinary, get_random_filename, should_skip
import libcst as cst


DEFAULT_MAX_CLIPBOARD_BYTES: int = 1024 * 1024


def runcmd(cmd: list[str], *, input_text: str | None = None) -> int:
    """Run a command, optionally sending text through stdin."""
    try:
        return subprocess.run(
            cmd,
            input=input_text,
            text=True,
            check=False,
        ).returncode
    except FileNotFoundError:
        print(f"❌ Command not found: {cmd[0]}")
        return 127
    except OSError as error:
        print(f"❌ Could not run {cmd[0]}: {error}")
        return 1


def read_file(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except (OSError, UnicodeDecodeError) as error:
        print(f"⚠️  Could not read {path}: {error}")
        return None


def get_file_extension(path: Path) -> str:
    return path.suffix.lstrip(".").lower()


def _is_docstring_stmt(
    stmt: cst.BaseStatement | cst.BaseSmallStatement,
) -> bool:
    if isinstance(stmt, cst.SimpleStatementLine):
        if len(stmt.body) != 1:
            return False
        stmt = stmt.body[0]

    return isinstance(stmt, cst.Expr) and isinstance(
        stmt.value,
        (cst.SimpleString, cst.ConcatenatedString),
    )


class _PyStripper(cst.CSTTransformer):
    def leave_EmptyLine(
        self,
        original_node: cst.EmptyLine,
        updated_node: cst.EmptyLine,
    ) -> cst.EmptyLine | cst.RemovalSentinel:
        if updated_node.comment is not None:
            return cst.RemoveFromParent()
        return updated_node

    def leave_TrailingWhitespace(
        self,
        original_node: cst.TrailingWhitespace,
        updated_node: cst.TrailingWhitespace,
    ) -> cst.TrailingWhitespace:
        if updated_node.comment is not None:
            return updated_node.with_changes(
                whitespace=cst.SimpleWhitespace(""),
                comment=None,
            )
        return updated_node

    def leave_Module(
        self,
        original_node: cst.Module,
        updated_node: cst.Module,
    ) -> cst.Module:
        body = list(updated_node.body)
        if body and _is_docstring_stmt(body[0]):
            body = body[1:]
        return updated_node.with_changes(body=body)

    def _strip_body(
        self,
        node: cst.FunctionDef | cst.ClassDef,
    ) -> cst.FunctionDef | cst.ClassDef:
        body = node.body

        if isinstance(body, cst.IndentedBlock):
            statements = list(body.body)
            if statements and _is_docstring_stmt(statements[0]):
                statements = statements[1:]
                if not statements:
                    statements = [cst.SimpleStatementLine([cst.Pass()])]
                return node.with_changes(body=body.with_changes(body=statements))

        elif isinstance(body, cst.SimpleStatementSuite):
            small_statements = list(body.body)
            if small_statements and _is_docstring_stmt(small_statements[0]):
                small_statements = small_statements[1:] or [cst.Pass()]
                return node.with_changes(body=body.with_changes(body=small_statements))

        return node

    def leave_FunctionDef(
        self,
        original_node: cst.FunctionDef,
        updated_node: cst.FunctionDef,
    ) -> cst.BaseStatement | cst.RemovalSentinel:
        return self._strip_body(updated_node)

    def leave_ClassDef(
        self,
        original_node: cst.ClassDef,
        updated_node: cst.ClassDef,
    ) -> cst.BaseStatement | cst.RemovalSentinel:
        return self._strip_body(updated_node)


def strip_python(content: str, path: Path) -> str:
    try:
        return cst.parse_module(content).visit(_PyStripper()).code.lstrip()
    except Exception as error:
        print(f"⚠️  Could not strip {path.name} ({error}); using original content.")
        return content


def display_path(path: Path, cwd: Path) -> str:
    try:
        return path.relative_to(cwd).as_posix()
    except ValueError:
        return path.as_posix()


def iter_merged_parts(
    files_content: list[tuple[Path, str]],
    cwd: Path,
) -> Iterator[str]:
    for path, content in files_content:
        yield f"# File: {display_path(path, cwd)}\n"
        yield content
        if not content.endswith("\n"):
            yield "\n"


def build_merged_content(
    files_content: list[tuple[Path, str]],
    cwd: Path,
) -> str:
    return "".join(iter_merged_parts(files_content, cwd))


def merged_content_byte_size(
    files_content: list[tuple[Path, str]],
    cwd: Path,
) -> int:
    return sum(len(part.encode("utf-8")) for part in iter_merged_parts(files_content, cwd))


def copy_to_clipboard(
    content: str,
    max_bytes: int = DEFAULT_MAX_CLIPBOARD_BYTES,
) -> bool:
    if not content:
        return False

    size = len(content.encode("utf-8"))
    if size > max_bytes:
        print(f"ℹ️  Merged content is {size:,} bytes (limit: {max_bytes:,}), skipping clipboard.")
        return False

    # Passing merged text as an argument can be interpreted as CLI options
    # and can exceed the operating system's command-line argument limit.
    result = runcmd(["termux-clipboard-set"], input_text=content)
    if result == 0:
        print("✅ Merged content copied to clipboard.")
        return True

    print(f"❌ Clipboard command failed with exit code {result}.")
    return False


def write_merged_file(
    output_file: Path,
    files_content: list[tuple[Path, str]],
    cwd: Path,
) -> bool:
    """Write a merged file via a temporary file, replacing the target atomically."""
    temporary_path: Path | None = None
    total_size = 0

    try:
        output_file.parent.mkdir(parents=True, exist_ok=True)

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=output_file.parent,
            prefix=f".{output_file.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)

            for part in iter_merged_parts(files_content, cwd):
                temporary_file.write(part)
                total_size += len(part.encode("utf-8"))

        os.replace(temporary_path, output_file)
        print(f"✅ Merged {len(files_content)} files ({total_size:,} bytes) into: {output_file}")
        return True

    except OSError as error:
        print(f"❌ Error writing output file {output_file}: {error}")
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except OSError:
                pass
        return False


def _matches_exclude(path: Path, cwd: Path, patterns: list[str]) -> bool:
    if not patterns:
        return False

    displayed = display_path(path, cwd)
    return any(fnmatch.fnmatch(displayed, pattern) or fnmatch.fnmatch(path.name, pattern) for pattern in patterns)


def _is_allowed_file(path: Path, cwd: Path, exclude: list[str]) -> bool:
    return path.is_file() and not should_skip(path) and not _matches_exclude(path, cwd, exclude)


def collect_files(
    inputs: list[Path],
    cwd: Path,
    exclude: list[str] | None = None,
) -> list[Path]:
    exclude = exclude or []

    if not inputs:
        return sorted(path for path in get_nobinary(cwd) if _is_allowed_file(path, cwd, exclude))

    collected: set[Path] = set()

    for item in inputs:
        resolved_item = item.expanduser().resolve()

        if resolved_item.is_dir():
            collected.update(path for path in get_nobinary(resolved_item) if _is_allowed_file(path, cwd, exclude))
        elif resolved_item.is_file():
            if _is_allowed_file(resolved_item, cwd, exclude):
                collected.add(resolved_item)
        else:
            print(f"❌ Input not found: {item}")

    return sorted(collected)


def merge_files_by_type(
    files: list[Path],
    cwd: Path,
    ext_filter: list[str] | None = None,
    group_by_ext: bool = False,
    write: bool = False,
    output_dir: Path | None = None,
    copy_clipboard: bool = True,
    max_clipboard_bytes: int = DEFAULT_MAX_CLIPBOARD_BYTES,
) -> list[Path]:
    if ext_filter:
        normalized_extensions = {extension.lower().lstrip(".") for extension in ext_filter}
        files = [path for path in files if get_file_extension(path) in normalized_extensions]

    valid_files: list[tuple[Path, str]] = []

    for path in files:
        if should_skip(path):
            continue

        content = read_file(path)
        if content is None:
            continue

        if get_file_extension(path) == "py":
            content = strip_python(content, path)

        if content.strip():
            valid_files.append((path, content))

    if not valid_files:
        print("ℹ️  No files to merge.")
        return []

    if not group_by_ext:
        output_files: list[Path] = []
        total_size = merged_content_byte_size(valid_files, cwd)

        if write:
            base_dir = output_dir if output_dir is not None else cwd
            extensions = {get_file_extension(path) for path, _ in valid_files}

            output_suffix = "txt"
            if len(extensions) == 1 and ext_filter is None:
                only_extension = next(iter(extensions))
                if only_extension:
                    output_suffix = only_extension

            output_file = base_dir / f"{get_random_filename()}.{output_suffix}"
            if write_merged_file(output_file, valid_files, cwd):
                output_files.append(output_file)

        if copy_clipboard:
            if total_size <= max_clipboard_bytes:
                copy_to_clipboard(
                    build_merged_content(valid_files, cwd),
                    max_clipboard_bytes,
                )
            else:
                print(
                    f"ℹ️  Merged content is {total_size:,} bytes (limit: {max_clipboard_bytes:,}), skipping clipboard."
                )

        return output_files

    extension_groups: dict[str, list[tuple[Path, str]]] = {}
    for path, content in valid_files:
        extension_groups.setdefault(get_file_extension(path), []).append((path, content))

    output_files: list[Path] = []
    combined_parts: list[str] = []
    combined_size = 0
    clipboard_skipped = False
    base_output_dir = output_dir if output_dir is not None else cwd / "merged"

    if write:
        base_output_dir.mkdir(parents=True, exist_ok=True)

    for extension in sorted(extension_groups):
        group_files = extension_groups[extension]
        group_content = build_merged_content(group_files, cwd)

        if copy_clipboard and not clipboard_skipped:
            group_bytes = len(group_content.encode("utf-8"))
            if combined_size + group_bytes <= max_clipboard_bytes:
                combined_parts.append(group_content)
                combined_size += group_bytes
            else:
                clipboard_skipped = True
                print("ℹ️  Combined merged content exceeds the clipboard limit; skipping clipboard.")

        if write:
            suffix = extension or "txt"
            output_file = base_output_dir / f"{get_random_filename()}.{suffix}"
            if write_merged_file(output_file, group_files, cwd):
                output_files.append(output_file)

    if copy_clipboard and not clipboard_skipped and combined_parts:
        copy_to_clipboard(
            "".join(combined_parts),
            max_clipboard_bytes,
        )

    return output_files


def merge_files(args: argparse.Namespace) -> None:
    cwd = Path.cwd()
    files = collect_files(args.inputs, cwd, args.exclude)

    if not files:
        print("ℹ️  No input files found.")
        return

    if args.extensions:
        print(f"🔍 Filtering for extensions: {', '.join(args.extensions)}")

    output_dir: Path | None = None
    if args.output:
        output_dir = args.output.expanduser().resolve()
        if args.write:
            output_dir.mkdir(parents=True, exist_ok=True)

    max_clipboard_bytes = int(args.max_clipboard_mb * 1024 * 1024)

    output_files = merge_files_by_type(
        files,
        cwd,
        ext_filter=args.extensions,
        group_by_ext=args.group,
        write=args.write,
        output_dir=output_dir,
        copy_clipboard=not args.no_clipboard,
        max_clipboard_bytes=max_clipboard_bytes,
    )

    if args.group and output_files:
        effective_output_dir = output_dir if output_dir is not None else cwd / "merged"
        print(f"📁 All merged files saved in: {effective_output_dir}")


def unmerge_file(merged_file: Path, output_dir: Path) -> list[Path]:
    if not merged_file.is_file():
        print(f"❌ File not found: {merged_file}")
        return []

    try:
        content = merged_file.read_text(
            encoding="utf-8",
            errors="ignore",
        )
    except (OSError, UnicodeDecodeError) as error:
        print(f"❌ Cannot read {merged_file}: {error}")
        return []

    marker = "# File: "
    current_path: Path | None = None
    buffer: list[str] = []
    written: list[Path] = []
    output_root = output_dir.resolve()

    def flush() -> None:
        if current_path is None:
            return

        if current_path.is_absolute():
            print(f"⚠️  Skipping absolute output path: {current_path}")
            return

        target = (output_root / current_path).resolve()
        try:
            target.relative_to(output_root)
        except ValueError:
            print(f"⚠️  Skipping unsafe output path: {current_path}")
            return

        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            data = "\n".join(buffer)
            if buffer and buffer[-1] == "":
                data = "\n".join(buffer[:-1])
            atomic_write(target, data, encoding="utf-8")
            written.append(target)
        except OSError as error:
            print(f"❌ Error writing {target}: {error}")

    for line in content.split("\n"):
        if line.startswith(marker):
            flush()
            relative_path = line[len(marker) :].strip()
            current_path = Path(relative_path) if relative_path else None
            buffer = []
        elif current_path is not None:
            buffer.append(line)

    flush()

    if not written:
        print("ℹ️  No files extracted (missing '# File:' markers).")
    else:
        print(f"✅ Extracted {len(written)} files into: {output_dir}")

    return written


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Merge one or more text files or directories. With no input, "
            "recursively merge text files in the current directory."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python merger.py                         # Merge text files recursively in .
  python merger.py file1.txt src/           # Merge a file and a directory
  python merger.py -w                      # Merge and write output file(s)
  python merger.py -e py cpp                # Merge only .py and .cpp files
  python merger.py -w -c                    # Group files by extension and write
  python merger.py -c -e py cpp             # Group .py and .cpp files
  python merger.py -u merged.txt            # Split a previously merged file
  python merger.py --exclude '*.log'        # Skip matching files
  python merger.py --no-clipboard -w        # Write without using the clipboard
        """,
    )

    parser.add_argument(
        "inputs",
        nargs="*",
        type=Path,
        help="One or more text files or directories to merge",
    )
    parser.add_argument(
        "-e",
        "--extensions",
        nargs="+",
        help="File extensions to merge (for example: py cpp js)",
    )
    parser.add_argument(
        "-c",
        "--group",
        action="store_true",
        help='Group files by extension and output them in the "merged" directory',
    )
    parser.add_argument(
        "-w",
        "--write",
        action="store_true",
        help="Write merged output to file(s); default is clipboard only",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Directory in which merged output file(s) are written",
    )
    parser.add_argument(
        "-u",
        "--unmerge",
        action="store_true",
        help="Split a previously merged file (path given as a positional argument)",
    )
    parser.add_argument(
        "--no-clipboard",
        action="store_true",
        help="Do not copy merged content to the Termux clipboard",
    )
    parser.add_argument(
        "--max-clipboard-mb",
        type=float,
        default=1.0,
        metavar="MB",
        help="Maximum clipboard payload size in MiB (default: 1)",
    )
    parser.add_argument(
        "--exclude",
        nargs="+",
        default=[],
        metavar="PATTERN",
        help="Exclude files matching a glob pattern (matches path or filename)",
    )
    parser.add_argument(
        "file",
        nargs="?",
        help="Legacy unmerge path argument (used with -u/--unmerge)",
    )

    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if args.max_clipboard_mb <= 0:
        print("❌ --max-clipboard-mb must be greater than zero.")
        return 2

    if args.unmerge:
        target = args.file or (str(args.inputs[0]) if args.inputs else None)
        if not target:
            print("❌ Please provide the merged file path: python merger.py -u <file>")
            return 1

        merged_path = Path(target).expanduser()
        output_dir = merged_path.parent / f"{merged_path.stem}_unmerged"
        unmerge_file(merged_path, output_dir)
        return 0

    merge_files(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
