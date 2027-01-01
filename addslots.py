#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a LibCST-based rewriter that adds slots=True to every @dataclass decorator in the Python files below a directory while preserving all formatting.

## Goal
Recursively process the Python files under a target directory (default the current directory), rewriting @dataclass decorators to include slots=True and editing files in place. Formatting, comments, and whitespace outside the changed decorators stay byte-identical; unchanged files are not rewritten.

## Interface
- DataclassSlotsTransformer(cst.CSTTransformer) with leave_ClassDef(self, original_node: cst.ClassDef, updated_node: cst.ClassDef) -> cst.ClassDef. Rules:
  - A bare @dataclass decorator becomes @dataclass(slots=True); the AssignEqual around the equals sign uses empty whitespace on both sides, so it renders without spaces.
  - A @dataclass(...) call that has no keyword argument named slots gains slots=True appended as the last argument; the previously last argument receives a trailing Comma with a single space after it.
  - A call that already passes a slots keyword argument is left untouched. All other decorators pass through. Classes with no modification return unchanged.
  - The matchers module is imported inside leave_ClassDef from libcst.
- process_file(file_path: Path) -> None: read UTF-8, parse with cst.parse_module, visit the transformer; when the tree changed, dh.atomic_write(file_path, new_code, encoding="utf-8") and cprint(f"Updated: {file_path.name}"); otherwise print f"No changes: {file_path.name}". Any exception prints f"Error processing {file_path}: {e}" to stderr and never propagates.
- main(target_dir: str = ".") -> None: resolve the target path, print f"Scanning directory: {root}", discover Python files with dh.get_pyfiles(root) (which avoids virtualenvs and standard hidden junk directories), and process them concurrently via dh.mpf(process_file, py_files).

## CLI contract
sys.argv[1] is the target directory, defaulting to "." when absent. No argparse. Exit 0 (main returns None); invoked under the main guard.

## Behavior & Invariants
- Idempotent: running the tool twice produces no further changes.
- Only decorator nodes change; everything else in the file is preserved because LibCST losslessly round-trips the source.
- Detection of an existing slots argument looks specifically at keyword arguments named slots; a positional argument (such as @dataclass(True)) is not recognized (see Known Issues).

## Known Issues
Because only keyword arguments are inspected, a decorator passing slots positionally would incorrectly gain a duplicate keyword argument. The corrected behavior treats any slots argument, positional or keyword, as already present and skips the modification.

## Constraints
; from __future__ import annotations. Stdlib: pathlib, sys. Third-party exactly: dh (atomic_write(path, text, encoding=...), cprint(message), get_pyfiles(root), mpf(function, files) running the function over the file list), libcst (parse_module, CSTTransformer, matchers, and the Call, Arg, Name, AssignEqual, SimpleWhitespace, Comma node constructors).
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import atomic_write, cprint, get_pyfiles, mpf
import libcst as cst


class DataclassSlotsTransformer(cst.CSTTransformer):
    """Mutates @dataclass to include slots=True while preserving formatting."""

    def leave_ClassDef(self, original_node: cst.ClassDef, updated_node: cst.ClassDef) -> cst.ClassDef:

        from libcst import matchers as m

        new_decorators = []
        modified = False

        # LibCST uses node.decorators (not decorator_list)
        for decorator in updated_node.decorators:
            # Case 1: Simple identifier -> @dataclass
            if m.matches(decorator.decorator, m.Name(value="dataclass")):
                modified = True
                # Construct @dataclass(slots=True)
                new_decorator = decorator.with_changes(
                    decorator=cst.Call(
                        func=cst.Name(value="dataclass"),
                        args=[
                            cst.Arg(
                                keyword=cst.Name(value="slots"),
                                equal=cst.AssignEqual(
                                    whitespace_before=cst.SimpleWhitespace(""),
                                    whitespace_after=cst.SimpleWhitespace(""),
                                ),
                                value=cst.Name(value="True"),
                            )
                        ],
                    )
                )
                new_decorators.append(new_decorator)

            # Case 2: Already a function call -> @dataclass(...)
            elif m.matches(decorator.decorator, m.Call(func=m.Name(value="dataclass"))):
                call_node = decorator.decorator
                if not isinstance(call_node, cst.Call):
                    continue

                # Check if slots is already explicitly provided
                has_slots = any(arg.keyword and arg.keyword.value == "slots" for arg in call_node.args)

                if not has_slots:
                    modified = True
                    # Create the slots=True argument
                    slots_arg = cst.Arg(
                        keyword=cst.Name(value="slots"),
                        equal=cst.AssignEqual(
                            whitespace_before=cst.SimpleWhitespace(""), whitespace_after=cst.SimpleWhitespace("")
                        ),
                        value=cst.Name(value="True"),
                    )

                    # Append it gracefully to existing arguments
                    new_args = list(call_node.args)
                    if new_args:
                        # Ensure there's a proper comma separating them
                        new_args[-1] = new_args[-1].with_changes(
                            comma=cst.Comma(whitespace_after=cst.SimpleWhitespace(" "))
                        )
                    new_args.append(slots_arg)

                    new_decorator = decorator.with_changes(decorator=call_node.with_changes(args=new_args))
                    new_decorators.append(new_decorator)
                else:
                    new_decorators.append(decorator)
            else:
                new_decorators.append(decorator)

        if modified:
            return updated_node.with_changes(decorators=tuple(new_decorators))

        return updated_node


def process_file(file_path: Path) -> None:
    """Modifies dataclass decorators in a single file inplace."""

    try:
        source_code = file_path.read_text(encoding="utf-8")

        # Parse the code into a Concrete Syntax Tree
        cst_tree = cst.parse_module(source_code)

        # Transform the tree
        transformer = DataclassSlotsTransformer()
        modified_tree = cst_tree.visit(transformer)

        # Only rewrite the file if changes were applied
        if cst_tree != modified_tree:
            atomic_write(file_path, modified_tree.code, encoding="utf-8")
            cprint(f"Updated: {file_path.name}")
        else:
            print(f"No changes: {file_path.name}")

    except Exception as e:
        print(f"Error processing {file_path}: {e}", file=sys.stderr)


def main(target_dir: str = ".") -> None:
    """Finds all Python files recursively in the target directory and processes them."""

    root_path = Path(target_dir).resolve()
    print(f"Scanning directory: {root_path}")

    # Discover target files while avoiding virtual envs and standard hidden directories
    py_files = get_pyfiles(root_path)

    mpf(process_file, py_files)


if __name__ == "__main__":
    directory = sys.argv[1] if len(sys.argv) > 1 else "."
    main(directory)
