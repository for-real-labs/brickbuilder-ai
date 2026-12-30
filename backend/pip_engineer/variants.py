"""Alternative plate seam directions for designs blocked during instruction planning."""

import ast


def course_variants(source):
    tree = ast.parse(source)
    sheets = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "sheet"
        and len(node.args) < 6
        and not any(k.arg in (None, "vertical") for k in node.keywords)
    ]
    if not sheets:
        return
    for group in [sheets, *([s] for s in sheets[:8] if len(sheets) > 1)]:
        for node in group:
            node.keywords.append(ast.keyword(arg="vertical", value=ast.Constant(True)))
        yield ast.unparse(tree) + "\n"
        for node in group:
            node.keywords.pop()
