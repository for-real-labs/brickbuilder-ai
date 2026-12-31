"""Reconcile local display-base coordinates with an independently designed upper grid."""

import ast
import json
import shutil

import numpy as np

from pip_premium_chatgpt.engine.ldraw import geometry

from .workshop import instances


def offset(parts):
    # A dais is five plates tall. Use its actual top studs, including the curved corners.
    seats = set()
    targets = set()
    for p in parts:
        if p.matrix[1, 1] < 0.999:
            continue
        mesh = geometry(p.part)
        base = p.xyz[1] + mesh.high[1]
        if abs(p.xyz[1] + 40) < 0.01:
            for s in mesh.studs:
                pt = p.xyz + p.matrix @ s[:3]
                if abs(pt[1] + 40) < 0.01 and s[4] < -0.999:
                    seats.add(tuple(np.round(pt[[0, 2]], 2)))
        elif abs(base + 40) < 0.01:
            # A rectangular plate or brick has a full grid of bottom sockets.
            shape = (mesh.high - mesh.low)[[0, 2]] / 20
            if not np.allclose(shape, shape.round(), atol=0.001) or not np.isclose(
                abs(p.matrix[0, 0]), round(abs(p.matrix[0, 0]))
            ):
                continue
            w, d = shape.round().astype(int)
            for i in range(w):
                for j in range(d):
                    pt = p.xyz + p.matrix @ (mesh.low + [10 + 20 * i, 0, 10 + 20 * j])
                    targets.add(tuple(pt[[0, 2]].round(2)))
    if len(seats) < 50 or len(targets) < 20:
        return

    def count(shift):
        dx, dz = shift
        return sum((x - dx, z - dz) in seats for x, z in targets)

    if count((0, 0)) >= len(targets) * 0.5:
        return
    choices = [(dx, dz) for dx in (0, 10, -10) for dz in (0, 10, -10)]
    best = max(choices, key=count)
    if count(best) >= len(targets) * 0.9:
        return best


def adjusted(source, shift):
    tree = ast.parse(source)
    bases = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "dais"
    ]
    if len(bases) != 1:
        return
    base = bases[0]
    if any(k.arg is None for k in base.keywords):
        return
    term = next((k for k in base.keywords if k.arg == "f"), None)
    prior = (
        base.args[3]
        if len(base.args) == 4
        else term.value
        if term
        else ast.Name(id="world", ctx=ast.Load())
    )
    dx, dz = shift
    expr = ast.parse(f"frame(x={dx / 20},z={dz / 20},parent=world)", mode="eval").body
    expr.keywords[-1].value = prior
    if term:
        term.value = expr
    elif len(base.args) == 4:
        base.args[3] = expr
    else:
        base.keywords.append(ast.keyword(arg="f", value=expr))
    return ast.unparse(tree) + "\n"


def retry(workshop, source, folder, review):
    """Compare one source-level correction and keep an auditable original."""
    if (
        review.guide
        or review.faults < 10
        or "dais(" not in source
        or not (folder / "parts.json").is_file()
    ):
        return source, review
    replay = workshop.runner.run(source)
    if replay.error or not replay.build:
        return source, review
    shift = offset(instances(replay.build))
    if not shift:
        return source, review
    code = adjusted(source, shift)
    if not code or code == source:
        return source, review
    attempt = folder / "aligned"
    new = workshop.review(code, attempt)
    if not new.guide and (new.count != review.count or new.faults >= review.faults):
        return source, review
    (folder / "before-grid.py").write_text(source)
    (folder / "grid.json").write_text(
        json.dumps({"offset_ldu": shift, "before": review.faults, "after": new.faults})
    )
    for name in (
        "parts.json",
        "front.png",
        "angle.png",
        "draft.ldr",
        "build.py",
        "seated.py",
        "seam.json",
    ):
        if (attempt / name).exists():
            shutil.copyfile(attempt / name, folder / name)
        elif name in ("seated.py", "seam.json"):
            (folder / name).unlink(missing_ok=True)
    return code, new
