"""Try small, bounded dimensional changes to generated Python before another paid edit."""

import ast
from time import monotonic

from PIL import Image, ImageOps

from pip_premium_chatgpt.engine.render import render

from .outline import SIZE, mask
from .workshop import instances


def adjust(source, extension, height, sweep=0):
    """Change only explicit lengths and section counts. Preserve all mounting coordinates."""
    tree = ast.parse(source)
    pivots = {
        (row.end_lineno, row.targets[0].id): row.value
        for row in ast.walk(tree)
        if isinstance(row, ast.Assign)
        and len(row.targets) == 1
        and isinstance(row.targets[0], ast.Name)
        and isinstance(row.value, ast.Call)
        and isinstance(row.value.func, ast.Name)
        and row.value.func.id == "pivot"
        and len(row.value.args) > 3
        and not any(isinstance(a, ast.Starred) for a in row.value.args)
    }
    changed = False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        if node.func.id in ("plume", "vane") and sweep:
            # Only rotate when the frame was made by a pivot on the previous line.
            # A stationary multi-stud connection cannot accept an arbitrary yaw.
            arg = (
                node.args[2]
                if len(node.args) > 2
                else next((k.value for k in node.keywords if k.arg == "f"), None)
            )
            side = next(
                (k.value for k in node.keywords if k.arg == "side"),
                node.args[4] if len(node.args) > 4 else None,
            )
            if isinstance(arg, ast.Name) and side is not None:
                turn = {"1": sweep, "-1": -sweep}.get(ast.unparse(side))
                if turn and (node.lineno - 1, arg.id) in pivots:
                    pivot = pivots[node.lineno - 1, arg.id]
                    pivot.args[3] = ast.BinOp(
                        pivot.args[3], ast.Add(), ast.Constant(turn)
                    )
                    changed = True
        if node.func.id in ("plume", "vane") and extension:
            index, key, delta, low, high = 0, "length", extension, 6, 12
        elif node.func.id == "bend" and height:
            index, key, delta, low, high = 3, "rise", height, 1, 48
        else:
            continue
        keyword = next((k for k in node.keywords if k.arg == key), None)
        if keyword:
            arg = keyword.value
        elif len(node.args) > index:
            arg = node.args[index]
        else:
            continue
        if isinstance(arg, ast.Starred):
            continue
        replacement = ast.parse(
            f"min({high}, max({low}, ({ast.unparse(arg)}) + ({delta})))", mode="eval"
        ).body
        if keyword:
            keyword.value = replacement
        else:
            node.args[index] = replacement
        changed = True
    return ast.unparse(tree) + "\n" if changed else None


def propose(workshop, code, photo, baseline, seconds=24):
    """Rank script variants by silhouette. A suggestion must still pass the entire workshop."""
    if not baseline or not any(name in code for name in ("plume", "vane", "bend")):
        return None
    with Image.open(photo) as image:
        target = mask(ImageOps.exif_transpose(image))
    if target is None:
        return None
    deadline = monotonic() + seconds
    best = baseline["iou"] + 0.02
    proposal = None
    seen = {code}
    for width, height, sweep in [
        (-2, 0, 0),
        (0, 2, 0),
        (-2, 2, 0),
        (2, 0, 0),
        (0, -2, 0),
        (-4, 2, 0),
        (-4, 0, 0),
        (2, -2, 0),
        (0, 0, 12),
        (-2, 0, 12),
        (-2, 2, 12),
        (-4, 2, 16),
        (0, 0, -12),
        (2, 0, -12),
    ]:
        if monotonic() >= deadline:
            break
        variant = adjust(code, width, height, sweep)
        if not variant or variant in seen:
            continue
        seen.add(variant)
        result = workshop.runner.run(variant)
        if result.error or not result.build or not result.build.placements:
            continue
        parts = instances(result.build)
        candidate = mask(render(parts, (180, 12), size=SIZE, bg=None, aa=1))
        if candidate is None:
            continue
        score = (target & candidate).sum() / (target | candidate).sum()
        if score > best:
            best = score
            proposal = variant
    return proposal
