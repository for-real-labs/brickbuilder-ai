"""Plan a supported bearing footprint before drawing its rigid payload."""

from dataclasses import replace
from functools import lru_cache

import numpy as np

from . import assemblies, parts

INTERFACES = {
    "3680": ("3679", 1),
    "60471": ("44567b", 2),
    "3937": ("3938", 1),
}


def transplant(key, placed, count):
    """Register the source carrier(s) on the requested seat and articulate to the chosen stop."""
    module = assemblies.resolve(key)
    root = module.pieces[0]
    if root.part not in INTERFACES:
        raise ValueError("Unsupported bearing")
    leaf, n = INTERFACES[root.part]
    if module.roots != n or module.leaves != n or count < 2 * n:
        raise ValueError("Bearing count changed")
    offset = count - 2 * n
    anchor = placed[offset]
    frame = anchor.matrix @ root.matrix.T
    result = placed.copy()
    for i in range(n):
        base, moving = placed[offset + 2 * i : offset + 2 * i + 2]
        src = module.pieces[i]
        if (
            (base.part, moving.part) != (root.part, leaf)
            or src.part != root.part
            or not np.allclose(frame @ (src.xyz - root.xyz), base.xyz - anchor.xyz)
            or not np.allclose(frame @ src.matrix, base.matrix)
        ):
            raise ValueError("Incompatible source footprint")
        # Retain the actual donor joint geometry, including its axle offset.
        for mate in module.pieces[n : n * 2]:
            if mate.part != leaf:
                continue
            if leaf == "3679":
                axis = np.zeros(3)
            elif leaf == "44567b":
                axis = parts.HINGE_AXIS
            else:
                axis = parts.TILT_AXIS
            pivot = frame @ (mate.xyz + mate.matrix @ axis - src.xyz)
            if np.allclose(base.xyz + pivot, moving.xyz + moving.matrix @ axis):
                result[offset + 2 * i] = replace(
                    src,
                    xyz=anchor.xyz + frame @ (src.xyz - root.xyz),
                    matrix=frame @ src.matrix,
                    color=base.color,
                    section=base.section,
                )
                result[offset + 2 * i + 1] = replace(
                    mate,
                    xyz=base.xyz + pivot - moving.matrix @ axis,
                    matrix=moving.matrix,
                    color=moving.color,
                    section=moving.section,
                )
                break
        else:
            raise ValueError("Source pivot does not align")
    return result


def folding_bench(key):
    """Test a sideways axle with a two-stud-thick load over a tiled deck."""
    from . import connector_fit, physical, repair, section_motion

    program = f'''section("base")
box(0,0,0,10,10,3,0)
plate(0,0,3,1,2,0)
brick(0,0,4,1,2,0)
tile(1,0,3,9,10,0)
section("load")
bearing("{key}",0,0,7,"R",0,15,function() box(0,-8,0,2,10,20,4) end)'''
    draft = repair.construct(program, repair=False)
    if not draft.ready():
        return None
    model = draft.parts
    graph = physical.analyze(model, planning=False)[3]
    pairs = section_motion.pairs_of(model, draft.report, graph)
    for mounts, ids in section_motion.bearing_groups(model, pairs, graph):
        i = next(iter(mounts))
        host, leaf = model[mounts[i]], model[i]
        flat = host.matrix @ np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]])
        moved = connector_fit.move(
            [model[k] for k in ids], leaf.xyz, leaf.xyz, flat @ leaf.matrix.T
        )
        pose = section_motion.model_with_pose(model, dict(zip(ids, moved, strict=True)))
        if not section_motion.checked(pose, set(ids), mounts):
            continue
        samples = section_motion.sampled_path(model, ids, mounts, pose)
        if samples > 0:
            return {
                "section": "load",
                "parts": [host.part, leaf.part],
                "bearings": len(mounts),
                "moving": len(ids) - len(mounts),
                "proof": "sampled",
                "angles": [15, -90],
                "samples": samples,
            }
    return None


@lru_cache(maxsize=64)
def bench(key, dir):
    from . import physical, repair, section_motion

    if dir == "R":
        return folding_bench(key)
    angle = {"U": 180, "D": 45, "H": 12, "F": 180}[dir]
    width, depth = {"U": (2, 2), "D": (4, 1), "H": (2, 1), "F": (2, 1)}[dir]
    load = {"D": "plate(0,-3,0,4,4,4)", "H": "plate(0,0,0,2,8,4)"}.get(
        dir, "plate(0,0,0,2,2,4)"
    )
    program = f'''section("support")
box(-7,-8,0,16,16,3,0)
for i=0,4 do brick(0,0,3+i*3,{width},{depth},0) end
section("load")
bearing("{key}",0,0,18,"{dir}",0,{angle},function() {load} end)'''
    draft = repair.construct(program, repair=False)
    if not draft.ready():
        return None
    checks = section_motion.measure(
        draft,
        physical.analyze(draft.parts, planning=False)[3],
        features=[{"section": "load", "mechanism": "pivot", "goal": "lift"}]
        if dir == "H"
        else (),
    )
    return next((r for r in checks if r.get("angles") and r["moving"]), None)


def prepare(design, features):
    from . import opportunities
    from .paths import write_json

    targets = [
        f
        for f in features
        if f.get("mechanism") in ("pivot", "pose", "swivel")
        and opportunities.goal(f) != "none"
    ]
    if not targets:
        return ""
    rows = opportunities.catalog()
    terms = assemblies.words(" ".join(f["section"] for f in targets))
    tried = []
    offers = []
    for direction, host in [
        ("R", "3680"),
        ("U", "3680"),
        ("F", "3680"),
        ("D", "60471"),
        ("H", "3937"),
    ]:
        if direction == "R" and not any(
            opportunities.goal(f) in {"close", "fold"} for f in targets
        ):
            continue
        if direction in {"D", "H"} and not any(
            f["mechanism"] in {"pivot", "pose"} for f in targets
        ):
            continue
        choices = [
            r for r in rows if r["ids"][0] == host and INTERFACES[host][0] in r["ids"]
        ]
        choices.sort(
            key=lambda r: (
                -len(assemblies.words(r["section"]) & terms),
                len(r["ids"]),
                r["key"],
            )
        )
        seen = set()
        for r in choices:
            source = r["key"].partition(":")[0]
            if source in seen:
                continue
            seen.add(source)
            try:
                proof = bench(r["key"], direction)
            except (ValueError, KeyError, OSError):
                proof = None
            record = {
                "key": r["key"],
                "direction": direction,
                "section": r["section"],
                "parts": r["ids"],
                "proof": proof,
            }
            tried.append(record)
            if proof:
                offers.append(record)
                break
    write_json(
        design.path / "bearing-plan.json",
        {"targets": [f["section"] for f in targets], "trials": tried},
    )
    if not offers:
        return ""
    goal = opportunities.goal(
        next((f for f in targets if f.get("primary_motion")), targets[0])
    )
    advice = ""
    if goal == "lift" and any(r["direction"] == "H" for r in offers):
        offers.sort(key=lambda r: r["direction"] != "H")
        advice = (
            "For the primary lift, start with a working H bearing at one end. "
            "Use 12 degrees initially. The load rises toward +z as the angle increases. "
            "Include the entire load and its trim inside the callback, free of fixed studs. "
            "A pad for a future joint leaves it rigid. Simplify secondary details before sacrificing the lift.\n"
        )
    specs = {
        "R": "For a thin upright leaf folding flat toward +Z, seat a cross-axis turntable on 1x2 studs at left. Use 15 degrees. Local x=0..1 thickness, z=1 to negative goes up, y spans right in plates. Local (0..1,0..1,0) attaches. Keep the mount floor 3 plates above the highest opposing surface for the lower corners to sweep to -90. Keep its arc free, no opposite stud connection.",
        "U": "2x2 level swivel on top studs. Use 180 for grid alignment. Carry local 2x2 at (0,0,0). Reserve a clear circle.",
        "F": "sideways rotation facing +Z. Provide 2x1 studs plus 5 plates of mount height. Use 180 for straight. Local x,z span the vertical face; cover local (0,0) to (1,1).",
        "D": "paired locking hinges on a 4x1 ledge. Only 45 or 22.5 degrees. Tie x=0..3 at z=0, extend toward negative z with open space below.",
        "H": "tilting hinge on 2x1 ledge. 12 or 35 degrees. Cover local x=0..1 at z=0, extend positive z.",
    }
    return (
        """MECHANISM FIRST. Before drawing surfaces reserve the support, pivot and swept space for the most important moving section. Use one of these bench-tested donor interfaces where possible. If incompatible try the next suitable mounting orientation or another valid joint. Build the support first, then the complete moving load inside the callback. Each bearing includes BOTH mates. Use the moving feature's exact section name. Keep all fixed structure outside its path. Use compact Lua loops. These are verified alternatives to panel with the same coordinate rules. Only a level U bearing at 180 degrees may reliably carry face() and one level of rigid panel(...,"F"/"B"/"L"/"R",color,0,fn) in its local frame, so a side-facing detail can move with the load. Use local upright detailing on tilted loads. Do not nest moving joints.
Targets: """
        + ", ".join(f["section"] for f in targets[:6])
        + "\n"
        + advice
        + "\n".join(
            f'bearing("{r["key"]}",x,z,y,"{r["direction"]}",color,angle,function() ... end) '
            + specs[r["direction"]]
            for r in offers
        )
    )


def reserve(design, study, figure):
    """Keep explicit study choices. A generic static likeness need not dictate moving machinery."""
    opts = design.o
    if not opts.workshop or opts.strategy != "G":
        return ""
    targets = getattr(design, "target", None) or []
    if study or figure:
        name = (study or "").replace("-", " ")
        if name and name in opts.prompt.lower().replace("-", " "):
            return ""
        if not any(f.get("primary_motion") for f in targets):
            return ""
    return prepare(design, targets)
