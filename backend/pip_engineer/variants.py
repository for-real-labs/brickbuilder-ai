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
        and not any(k.arg in (None, "vertical", "spine_width") for k in node.keywords)
    ]
    if not sheets:
        return
    yield from core_backing(tree, sheets)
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


def core_backing(tree, sheets):
    banks = {}
    for node in tree.body:
        if (
            not isinstance(node, ast.Assign)
            or len(node.targets) != 1
            or not isinstance(node.targets[0], ast.Tuple)
        ):
            continue
        call = node.value
        if (
            not isinstance(call, ast.Call)
            or ast.unparse(call.func) != "core"
            or len(call.args) > 6
        ):
            continue
        width = next(
            (k.value for k in call.keywords if k.arg == "width"), ast.Constant(4)
        )
        if isinstance(width, ast.Constant) and width.value in (2, 4):
            for bank in node.targets[0].elts[:2]:
                banks[ast.unparse(bank)] = width
    changed = []
    for call in sheets:
        kw = {k.arg: ast.unparse(k.value) for k in call.keywords}
        if (
            len(call.args) != 3
            or ast.unparse(call.args[2]) != "0"
            or kw.get("layers", "2") != "2"
            or "spine_width" in kw
        ):
            continue
        width = banks.get(kw.get("f"))
        if width:
            call.keywords.append(ast.keyword(arg="spine_width", value=width))
            changed.append(call)
    if changed:
        yield ast.unparse(tree) + "\n"
        for call in changed:
            call.keywords.pop()
