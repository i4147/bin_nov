#!/data/data/com.termux/files/usr/bin/env python
from pathlib import Path

import libcst as cst


def assigns_all(target: cst.BaseExpression) -> bool:
    if isinstance(target, cst.Name):
        return target.value == "__all__"
    if isinstance(target, (cst.Tuple, cst.List)):
        return any(assigns_all(element.value) for element in target.elements)
    return False


class RemoveAll(cst.CSTTransformer):
    def leave_Assign(
        self, original_node: cst.Assign, updated_node: cst.Assign
    ) -> cst.BaseSmallStatement | cst.RemovalSentinel:
        if any(assigns_all(target.target) for target in updated_node.targets):
            return cst.RemoveFromParent()
        return updated_node

    def leave_AnnAssign(
        self, original_node: cst.AnnAssign, updated_node: cst.AnnAssign
    ) -> cst.BaseSmallStatement | cst.RemovalSentinel:
        if assigns_all(updated_node.target):
            return cst.RemoveFromParent()
        return updated_node

    def leave_AugAssign(
        self, original_node: cst.AugAssign, updated_node: cst.AugAssign
    ) -> cst.BaseSmallStatement | cst.RemovalSentinel:
        if assigns_all(updated_node.target):
            return cst.RemoveFromParent()
        return updated_node


for path in Path(".").rglob("*.py"):
    source = path.read_text(encoding="utf-8")
    updated = cst.parse_module(source).visit(RemoveAll()).code
    if updated != source:
        path.write_text(updated, encoding="utf-8")
        print(f"Updated {path}")
