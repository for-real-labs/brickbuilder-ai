"""Remove redundant placement loops only after proving the emitted geometry is identical."""

import ast


class Unwrap(ast.NodeTransformer):
    def visit_For(self, node):
        self.generic_visit(node)
        if node.orelse or not isinstance(node.target, ast.Name):
            return node
        if not isinstance(node.iter, (ast.Tuple, ast.List)) or len(node.iter.elts) < 2:
            return node
        # Look for an outer edit left around fixed placements or another
        # loop that rebinds the same variable. Never hoist arbitrary statements.
        for child in node.body:
            if (
                isinstance(child, ast.For)
                and ast.dump(child.target) == ast.dump(node.target)
                and ast.dump(child.iter) == ast.dump(node.iter)
            ):
                continue
            if not (
                isinstance(child, ast.Expr)
                and isinstance(child.value, ast.Call)
                and isinstance(child.value.func, ast.Name)
                and child.value.func.id in ("put", "place_ldu")
            ):
                return node
            if any(
                isinstance(name, ast.Name) and name.id == node.target.id
                for name in ast.walk(child)
            ):
                return node
        return node.body


def unique_script(workshop, source):
    if "for " not in source or " in [" not in source and " in (" not in source:
        return source
    try:
        tree = ast.parse(source)
        before = ast.dump(tree)
        changed = Unwrap().visit(tree)
        if ast.dump(changed) == before:
            return source
        proposal = ast.unparse(changed) + "\n"
    except (ValueError, SyntaxError, RecursionError):
        return source

    def placements(code):
        result = workshop.runner.run(code)
        if result.error or not result.build:
            return []
        return [
            (p.part, p.color, tuple(p.position), tuple(p.matrix), p.module)
            for p in result.build.placements
        ]

    old = placements(source)
    unique = list(dict.fromkeys(old))
    if unique and len(unique) < len(old) and placements(proposal) == unique:
        return proposal
    return source
