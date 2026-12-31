"""Align a cantilevered single-stud attachment with its pivot's local axes."""

import ast
import itertools


def _literal(node):
    try:
        return ast.literal_eval(node)
    except (TypeError, ValueError):
        return None


class Seat(ast.NodeTransformer):
    """Fix a swapped axial offset and layer on a directly referenced pivot."""

    def __init__(self):
        self.changed = False

    def generic_visit(self, node):
        super().generic_visit(node)
        body = getattr(node, "body", None)
        if not isinstance(body, list):
            return node
        for first, second in itertools.pairwise(body):
            if (
                not isinstance(first, ast.Assign)
                or len(first.targets) != 1
                or not isinstance(first.targets[0], ast.Name)
            ):
                continue
            if not isinstance(second, ast.Expr):
                continue
            pivot, put = first.value, second.value
            if not isinstance(pivot, ast.Call) or not isinstance(put, ast.Call):
                continue
            if (
                not isinstance(pivot.func, ast.Name)
                or pivot.func.id != "pivot"
                or not isinstance(put.func, ast.Name)
                or put.func.id != "put"
            ):
                continue
            if len(put.args) != 6 or not any(
                k.arg == "f"
                and isinstance(k.value, ast.Name)
                and k.value.id == first.targets[0].id
                for k in put.keywords
            ):
                continue
            pid, _, x, h, z, yaw = map(_literal, put.args)
            if (
                pid in ("61406p05", "61406")
                and x == 0
                and h == 3.5
                and z in (-0.5, 0.5)
                and yaw == -90
            ):
                put.args[2], put.args[3] = put.args[3], put.args[2]
                self.changed = True
        return node


def align(source):
    if "61406" not in source or "pivot(" not in source:
        return source
    try:
        visitor = Seat()
        tree = visitor.visit(ast.parse(source))
        if visitor.changed:
            return ast.unparse(tree) + "\n"
    except (SyntaxError, ValueError, RecursionError):
        pass
    return source
