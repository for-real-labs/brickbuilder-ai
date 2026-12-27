"""Final export of a generation: LDraw model with building steps, parts list, presentation renders, instructions."""
from __future__ import annotations

import csv
import io
import json
import os

import numpy as np

from . import STUD, PLATE
from . import catalog
from .ldraw import library, colour_name
from .model import Model, part_world_aabb
from .validate import analyze

HERO_VIEWS = [("angle", "front-left"), ("front", "front"), ("rear", "back"), ("angle_rear", "back-right"),
              ("side", "right"), ("top", "top")]


def plan_steps(model: Model, rep: dict, max_per_step: int = 9) -> list[list[int]]:
    """Bottom-up building order in which every new part touches something already built."""
    n = len(model.placements)
    adj = {i: set() for i in range(n)}
    for e in rep.get("edges", []):
        a, b = int(e[0]), int(e[1])
        adj[a].add(b)
        adj[b].add(a)
    boxes = [part_world_aabb(p) for p in model.placements]
    bottom = [float(hi[1]) for lo, hi in boxes]            # y grows downward: larger = lower
    remaining = set(range(n))
    placed: set[int] = set()
    steps = []
    while remaining:
        cands = [i for i in remaining if adj[i] & placed] if placed else []
        if not cands:
            low = max(bottom[i] for i in remaining)
            cands = [i for i in remaining if bottom[i] >= low - 0.5]
        low = max(bottom[i] for i in cands)
        level = [i for i in cands if bottom[i] >= low - PLATE + 0.01]
        level.sort(key=lambda i: (model.placements[i].group, round(boxes[i][0][2] / STUD), round(boxes[i][0][0] / STUD)))
        chosen = level[:max_per_step]
        steps.append(chosen)
        placed.update(chosen)
        remaining.difference_update(chosen)
    return steps


def bom(model: Model) -> list[dict]:
    lib = library()
    rows = {}
    for p in model.placements:
        pid = lib.part_id(p.part)
        key = (pid, int(p.color))
        if key not in rows:
            try:
                desc = catalog.part_info(pid)["desc"]
            except Exception:
                desc = lib.parse(p.part).desc.strip()
            rows[key] = {"part": pid, "name": desc, "color_code": int(p.color), "color": colour_name(p.color),
                         "qty": 0, "real_colour": catalog.colour_available(pid, int(p.color))}
        rows[key]["qty"] += 1
    return sorted(rows.values(), key=lambda r: (-r["qty"], r["part"], r["color_code"]))


def opened(model: Model):
    """Copy of the model with every lid swung open about its hinge line, or None if nothing opens."""
    import math
    moving = [m for m in (model.meta.get("movable") or []) if any(p.group == m["group"] for p in model.placements)]
    if not moving:
        return None
    out = Model(model.name, [], dict(model.meta), list(model.warnings))
    from .model import Placement
    for p in model.placements:
        out.placements.append(Placement(p.part, p.color, p.M.copy(), p.step, p.group, p.line, p.note))
    done = 0
    for m in moving:
        idx = [i for i, p in enumerate(out.placements) if p.group == m["group"]]
        tops = [out.placements[i] for i in idx if out.placements[i].part.lower().startswith("3938")]
        if not tops:
            continue
        pins = [(p.M @ np.array([0.0, 10.0, 0.0, 1.0]))[:3] for p in tops]
        c = pins[0]
        ax = pins[-1] - pins[0] if len(pins) > 1 else tops[0].M[:3, :3] @ np.array([1.0, 0.0, 0.0])
        ax = ax / (np.linalg.norm(ax) or 1.0)
        want = np.array([0.0, 0.0, 1.0 if m.get("facing") == "back" else -1.0])
        cen = np.mean([out.placements[i].M[:3, 3] for i in idx], axis=0)

        def rot(theta):
            K = np.array([[0, -ax[2], ax[1]], [ax[2], 0, -ax[0]], [-ax[1], ax[0], 0]])
            return np.eye(3) + math.sin(theta) * K + (1 - math.cos(theta)) * (K @ K)
        th = math.radians(float(m.get("angle", 80)))
        best = max((th, -th), key=lambda t: float((rot(t) @ (cen - c)) @ want))
        R = rot(best)
        for i in idx:
            p = out.placements[i]
            M = p.M.copy()
            M[:3, :3] = R @ p.M[:3, :3]
            M[:3, 3] = R @ (p.M[:3, 3] - c) + c
            p.M = M
        done += 1
    return out if done else None


SWING_ANGLES = (82, 75, 60, 45, 30, 15)


def swing(model: Model) -> list[dict]:
    """Simulates every lid swinging open about its hinge line and sets the angle it really reaches: the largest
    of SWING_ANGLES at which the lid, and every pose on the way down to closed that is tested, touches nothing
    else. Writes 'angle' and 'blocked' into the model's movable records and returns them."""
    from .model import Placement
    from .validate import analyze, part_world_aabb
    moving = [m for m in (model.meta.get("movable") or []) if any(p.group == m["group"] for p in model.placements)]
    for m in moving:
        idx = [i for i, p in enumerate(model.placements) if p.group == m["group"]]
        inlid = set(idx)
        # only parts the lid can reach matter: it turns about its hinge line, so it stays within its own length
        # along that line and within its largest other dimension across it
        lo = np.min([part_world_aabb(model.placements[i])[0] for i in idx], axis=0)
        hi = np.max([part_world_aabb(model.placements[i])[1] for i in idx], axis=0)
        along = 0 if m.get("facing") in ("front", "back") else 2
        reach = np.full(3, float(np.max(np.delete(hi - lo, along))) + 24.0)
        reach[along] = 12.0
        near = []
        for i, p in enumerate(model.placements):
            if i in inlid:
                continue
            a0, a1 = part_world_aabb(p)
            if np.all(a1 >= lo - reach) and np.all(a0 <= hi + reach):
                near.append(i)
        keep = idx + near
        first_hit = None
        ok_to = 0
        limit = float(m.get("max_angle", SWING_ANGLES[0]))
        for ang in sorted(a for a in SWING_ANGLES if a <= limit + 1e-6):         # from nearly closed to wide open
            sub = Model(model.name, [], {"movable": [dict(m, angle=ang)]}, [])
            for i in keep:
                p = model.placements[i]
                sub.placements.append(Placement(p.part, p.color, p.M.copy(), p.step, p.group, p.line, p.note))
            op = opened(sub)
            if op is None:
                break
            rep = analyze(op, near_miss=False)
            hits = [c for c in rep["collisions"] if (c["a"] < len(idx)) != (c["b"] < len(idx))]
            if hits:
                c = max(hits, key=lambda c: c["points"])
                other = keep[c["b"] if c["a"] < len(idx) else c["a"]]
                mine = keep[c["a"] if c["a"] < len(idx) else c["b"]]
                first_hit = {"angle": ang, "lid_part": mine, "other": other}
                break
            ok_to = ang
        m["angle"] = ok_to
        m["blocked"] = first_hit
    return moving


def export_final(session, run_dir: str, renderer, hero_px: int = 900) -> dict | None:
    from .session import force_buildable
    d = session.best()
    if d is None or d["model"] is None:
        return None
    out = os.path.join(run_dir, "final")
    os.makedirs(out, exist_ok=True)
    model: Model = d["model"]
    removed = 0
    rep = analyze(model)
    if not rep["buildable"]:
        model, rep, removed = force_buildable(model)
    model = model.grounded()
    rep = analyze(model)
    model.name = (session.title or "model").replace("/", "-")[:60]
    steps = plan_steps(model, rep)
    for k, idxs in enumerate(steps):
        for i in idxs:
            model.placements[i].step = k
    ldr = model.to_ldraw(steps=True, title=session.title or session.prompt[:60].replace("\n", " "))
    open(os.path.join(out, "model.ldr"), "w").write(ldr)
    open(os.path.join(out, "script.py"), "w").write(d["script"])
    rows = bom(model)
    with open(os.path.join(out, "parts.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["quantity", "part", "name", "colour", "ldraw_colour_code", "produced_in_this_colour"])
        for r in rows:
            w.writerow([r["qty"], r["part"], r["name"], r["color"], r["color_code"],
                        {True: "yes", False: "no", None: "unknown"}[r["real_colour"]]])
    images = {}
    open_model = opened(model)
    open_ldr = None
    if open_model is not None:
        open_ldr = open_model.to_ldraw(steps=False, title=(session.title or "model") + " - opened")
        open(os.path.join(out, "model_open.ldr"), "w").write(open_ldr)
    if renderer is not None and session.cfg.get("extras", True):
        if open_ldr is not None:
            try:
                renderer.load(open_ldr)
                facing = (model.meta.get("movable") or [{}])[0].get("facing", "back")
                im = renderer.shot("back-right" if facing == "back" else "front-left", hero_px, hero_px)
                path = os.path.join(out, "opened.jpg")
                im.save(path, quality=90)
                images["opened"] = path
            except Exception as e:  # noqa
                open(os.path.join(out, "opened_error.txt"), "w").write(repr(e))
        renderer.load(ldr)
        renderer.set_step(-1, False)
        for name, view in HERO_VIEWS:
            im = renderer.shot(view, hero_px, hero_px)
            path = os.path.join(out, f"{name}.jpg")
            im.save(path, quality=90)
            images[name] = path
        try:
            from .instructions import write_instructions
            write_instructions(model, steps, rows, renderer, ldr, os.path.join(out, "instructions.pdf"),
                               title=session.title or "LEGO model", prompt=session.prompt)
            images["instructions"] = os.path.join(out, "instructions.pdf")
        except Exception as e:  # noqa
            open(os.path.join(out, "instructions_error.txt"), "w").write(repr(e))
    lo, hi = model.bounds()
    final = {"draft": d["n"], "parts": len(model), "unique_elements": len(rows), "buildable": bool(rep["buildable"]),
             "pruned_parts": removed, "collisions": len(rep["collisions"]), "floating": len(rep["floating"]),
             "stable": bool(rep["stability"]["stable"]), "stability_margin_studs": rep["stability"]["margin_studs"],
             "weak": len(rep["weak"]), "unverified": len(rep["unverified"]), "connections": rep.get("connections"),
             "size_studs": [round(float(hi[0] - lo[0]) / STUD, 1), round(float(hi[2] - lo[2]) / STUD, 1)],
             "height_plates": round(float(hi[1] - lo[1]) / PLATE, 1), "steps": len(steps),
             "unreal_colour_lots": sum(1 for r in rows if r["real_colour"] is False),
             "opening": [m["name"] for m in (model.meta.get("movable") or [])
                         if any(p.group == m["group"] for p in model.placements)],
             "files": {"ldr": os.path.join(out, "model.ldr"), "parts": os.path.join(out, "parts.csv"), **images}}
    json.dump(final, open(os.path.join(out, "final.json"), "w"), indent=1)
    return final
