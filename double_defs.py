plz reformat this code 
Add any functionality,feature & flag that you recommend,
by preserving script's orig behaviour & functionality, and return the full refactored code

import argparse
from pathlib import Path

import libcst as cst
from libcst.metadata import PositionProvider


class RedefinitionTransformer(cst.CSTTransformer):
    METADATA_DEPENDENCIES = (PositionProvider,)

    def __init__(self, filepath: Path, fix: bool = False) -> None:
        super().__init__()
        self.filepath = filepath
        self.fix = fix
        # Stack of dicts: [{name: (line_number, kind)}]
        self.scopes: list[dict[str, tuple[int, str]]] = [{}]
        self.issues: list[tuple[int, str, int, str, bool]] = []
        self._in_branch = False

    @property
    def current_scope(self) -> dict[str, tuple[int, str]]:
        return self.scopes[-1]

    def _get_line(self, node: cst.CSTNode) -> int:
        return self.get_metadata(PositionProvider, node).start.line

    def _record(self, name: str, lineno: int, kind: str, fixable: bool) -> bool:
        """Record a definition. Returns True if it is a duplicate that should be removed."""
        if name == "_":
            return False
        if name in self.current_scope:
            orig_line, orig_kind = self.current_scope[name]
            # Avoid auto-deleting definitions inside conditional branches
            can_fix = self.fix and fixable and not self._in_branch
            self.issues.append((lineno, name, orig_line, orig_kind, can_fix))
            return can_fix
        self.current_scope[name] = (lineno, kind)
        return False

    def _extract_target_names(self, target: cst.BaseAssignTargetExpression) -> list[str]:
        if isinstance(target, cst.Name):
            return [target.value]
        if isinstance(target, (cst.Tuple, cst.List)):
            names: list[str] = []
            for elt in target.elements:
                if isinstance(elt, cst.Element):
                    names.extend(self._extract_target_names(elt.value))
                elif isinstance(elt, cst.StarredElement):
                    names.extend(self._extract_target_names(elt.value))
            return names
        return []

    def _is_ignored_decorator(self, dec: cst.Decorator) -> bool:
        expr = dec.decorator
        if isinstance(expr, cst.Name) and expr.value == "overload":
            return True
        if isinstance(expr, cst.Attribute) and expr.attr.value in {"overload", "setter", "deleter"}:
            return True
        return False

    def _extract_params(self, params: cst.Parameters) -> list[cst.Param]:
        all_params = list(params.posonly_params) + list(params.params) + list(params.kwonly_params)
        if isinstance(params.star_arg, cst.Param):
            all_params.append(params.star_arg)
        if isinstance(params.star_kwarg, cst.Param):
            all_params.append(params.star_kwarg)
        return all_params

    # --- Functions & Classes ---

    def visit_FunctionDef(self, node: cst.FunctionDef) -> bool:
        lineno = self._get_line(node)
        is_dup = False
        if not any(self._is_ignored_decorator(d) for d in node.decorators):
            is_dup = self._record(node.name.value, lineno, "function", fixable=True)

        # Skip inspecting the body if we are removing the entire duplicate function
        if is_dup:
            self._marked_for_removal = True
            return False

        self._marked_for_removal = False
        self.scopes.append({})
        for param in self._extract_params(node.params):
            self._record(param.name.value, self._get_line(param), "parameter", fixable=False)
        return True

    def leave_FunctionDef(
        self, original_node: cst.FunctionDef, updated_node: cst.FunctionDef
    ) -> cst.FunctionDef | cst.RemovalSentinel:
        if getattr(self, "_marked_for_removal", False):
            self._marked_for_removal = False
            return cst.RemoveFromParent()
        self.scopes.pop()
        return updated_node

    def visit_ClassDef(self, node: cst.ClassDef) -> bool:
        lineno = self._get_line(node)
        is_dup = self._record(node.name.value, lineno, "class", fixable=True)
        if is_dup:
            self._marked_class_removal = True
            return False

        self._marked_class_removal = False
        self.scopes.append({})
        return True

    def leave_ClassDef(
        self, original_node: cst.ClassDef, updated_node: cst.ClassDef
    ) -> cst.ClassDef | cst.RemovalSentinel:
        if getattr(self, "_marked_class_removal", False):
            self._marked_class_removal = False
            return cst.RemoveFromParent()
        self.scopes.pop()
        return updated_node

    # --- Assignments & Imports ---

    def leave_Assign(
        self, original_node: cst.Assign, updated_node: cst.Assign
    ) -> cst.Assign | cst.RemovalSentinel:
        lineno = self._get_line(original_node)
        target_names: list[str] = []
        for assign_target in original_node.targets:
            target_names.extend(self._extract_target_names(assign_target.target))

        if not target_names:
            return updated_node

        # Only remove the assignment statement if ALL targets in it are duplicates
        # (e.g., safely skips removing `a, b = 1, 2` if `b` is a brand-new variable)
        fixable = len(target_names) == 1
        dup_flags = [self._record(name, lineno, "variable", fixable=fixable) for name in target_names]

        if all(dup_flags):
            return cst.RemoveFromParent()
        return updated_node

    def leave_AnnAssign(
        self, original_node: cst.AnnAssign, updated_node: cst.AnnAssign
    ) -> cst.AnnAssign | cst.RemovalSentinel:
        if original_node.value is not None:
            lineno = self._get_line(original_node)
            names = self._extract_target_names(original_node.target)
            if len(names) == 1 and self._record(names[0], lineno, "variable", fixable=True):
                return cst.RemoveFromParent()
        return updated_node

    def leave_NamedExpr(
        self, original_node: cst.NamedExpr, updated_node: cst.NamedExpr
    ) -> cst.NamedExpr:
        # Walrus operator inside an expression cannot be removed cleanly as a standalone statement
        if isinstance(original_node.target, cst.Name):
            self._record(original_node.target.value, self._get_line(original_node), "variable", fixable=False)
        return updated_node

    def leave_Import(
        self, original_node: cst.Import, updated_node: cst.Import
    ) -> cst.Import | cst.RemovalSentinel:
        lineno = self._get_line(original_node)
        kept_aliases: list[cst.ImportAlias] = []

        for orig_alias, upd_alias in zip(original_node.names, updated_node.names):
            raw_name = orig_alias.asname.name.value if orig_alias.asname else orig_alias.evaluated_name.split(".")[0]
            if not self._record(raw_name, lineno, "import", fixable=True):
                kept_aliases.append(upd_alias)

        if not kept_aliases:
            return cst.RemoveFromParent()
        if len(kept_aliases) < len(updated_node.names):
            # Clean trailing comma on the last remaining import alias
            kept_aliases[-1] = kept_aliases[-1].with_changes(comma=cst.MaybeSentinel.DEFAULT)
            return updated_node.with_changes(names=kept_aliases)
        return updated_node

    def leave_ImportFrom(
        self, original_node: cst.ImportFrom, updated_node: cst.ImportFrom
    ) -> cst.ImportFrom | cst.RemovalSentinel:
        if isinstance(original_node.names, cst.ImportStar):
            return updated_node

        lineno = self._get_line(original_node)
        kept_aliases: list[cst.ImportAlias] = []

        for orig_alias, upd_alias in zip(original_node.names, updated_node.names):
            raw_name = orig_alias.asname.name.value if orig_alias.asname else orig_alias.evaluated_name
            if not self._record(raw_name, lineno, "import", fixable=True):
                kept_aliases.append(upd_alias)

        if not kept_aliases:
            return cst.RemoveFromParent()
        if len(kept_aliases) < len(updated_node.names):
            kept_aliases[-1] = kept_aliases[-1].with_changes(comma=cst.MaybeSentinel.DEFAULT)
            return updated_node.with_changes(names=kept_aliases)
        return updated_node

    # --- Control Flow Branch Handling ---

    def visit_If(self, node: cst.If) -> bool:
        self.visit_If_test(node)
        base_scope = self.current_scope.copy()
        merged_scope = base_scope.copy()
        prev_branch_state = self._in_branch
        self._in_branch = True

        # Visit `if` body
        self.scopes.append(base_scope.copy())
        node.body.visit(self)
        for k, v in self.scopes.pop().items():
            merged_scope.setdefault(k, v)

        # Visit `elif` / `else` chain
        orelse = node.orelse
        while orelse is not None:
            self.scopes.append(base_scope.copy())
            if isinstance(orelse, cst.If):
                orelse.test.visit(self)
                orelse.body.visit(self)
                orelse = orelse.orelse
            else:
                orelse.body.visit(self)
                orelse = None
            for k, v in self.scopes.pop().items():
                merged_scope.setdefault(k, v)

        self._in_branch = prev_branch_state
        self.scopes[-1] = merged_scope
        return False

    def visit_If_test(self, node: cst.If) -> None:
        node.test.visit(self)

    def visit_Try(self, node: cst.Try) -> bool:
        base_scope = self.current_scope.copy()
        merged_scope = base_scope.copy()
        prev_branch_state = self._in_branch
        self._in_branch = True

        # try + else block
        self.scopes.append(base_scope.copy())
        node.body.visit(self)
        if node.orelse:
            node.orelse.visit(self)
        for k, v in self.scopes.pop().items():
            merged_scope.setdefault(k, v)

        # except handlers
Use code with caution.
for handler in node.handlers:
self.scopes.append(base_scope.copy())
handler.visit(self)
for k, v in self.scopes.pop().items():
merged_scope.setdefault(k, v)
self._in_branch = prev_branch_state
self.scopes[-1] = merged_scope
if node.finalbody:
node.finalbody.visit(self)
return False
def process_file(filepath: Path, fix: bool = False) -> list[str]:
try:
source = filepath.read_text(encoding="utf-8")
tree = cst.parse_module(source)
except Exception as exc:
return [f"{filepath}:0: [ERROR] Could not parse file ({exc})"]
wrapper = cst.MetadataWrapper(tree)
transformer = RedefinitionTransformer(filepath, fix=fix)
new_tree = wrapper.visit(transformer)
if fix and any(fixed for _, _, _, _, fixed in transformer.issues):
filepath.write_text(new_tree.code, encoding="utf-8")
reports: list[str] = []
for line, name, orig_line, kind, fixed in transformer.issues:
status = " [FIXED]" if fixed else ""
reports.append(
f"{filepath}:{line}: '{name}' redefined (originally defined as {kind} on line {orig_line}){status}"
)
return reports
def main() -> None:
parser = argparse.ArgumentParser(
description="Detect and optionally fix duplicate definitions in Python files."
)
parser.add_argument(
"path",
nargs="?",
default=".",
type=Path,
help="File or directory to scan (default: current directory)",
)
parser.add_argument(
"-f",
"--fix",
action="store_true",
help="Remove duplicate definitions in-place",
)
args = parser.parse_args()
target: Path = args.path
files = [target] if target.is_file() else sorted(target.rglob("*.py"))
total_issues = 0
for filepath in files:
if any(part in {".venv", "venv", "pycache", ".git", "node_modules"} for part in filepath.parts):
continue
for report in process_file(filepath, fix=args.fix):
print(report)
total_issues += 1
if total_issues == 0:
print("No duplicate definitions found.")
if __name__ == "__main__":
    main()

