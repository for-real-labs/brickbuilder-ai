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
    # After a global change, isolate the last (usually uppermost) sheet.
    # Limit local retries so an ambiguous failure can still reach the designer.
    groups = [sheets]
    if len(sheets) > 1:
        groups.append([max(sheets, key=lambda s: s.lineno)])
    for group in groups:
        for node in group:
            node.keywords.append(ast.keyword(arg="vertical", value=ast.Constant(True)))
        yield ast.unparse(tree) + "\n"
        for node in group:
            node.keywords.pop()
