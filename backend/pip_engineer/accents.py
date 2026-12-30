"""Allow the photo designer to revise small attachments after the pose has changed."""

import json
from dataclasses import replace

import numpy as np

from pip_premium_chatgpt.engine import provider

from .fit import pivot_groups, turn
from .vision import ask
from .workshop import instances


def branches(parts, pairs):
    return {
        a: group
        for a, group in pivot_groups(parts, pairs, minimum=1)
        if len(group) <= 30 and parts[a].matrix[2, 1] > 0.999
    }


def describe(parts, groups):
    result = []
    for a, group in sorted(groups.items()):
        center = parts[a]
        # Describe in the front plane, in studs, with a right-handed z toward the viewer.
        xyz = center.xyz * [0.05, -0.05, -0.05]
        shape = []
        for i in sorted(group):
            p = parts[i]
            x, y, z = (p.xyz - center.xyz) * [0.05, -0.05, -0.05]
            shape.append(f"{p.part}/{p.color}({x:.1f},{y:.1f},{z:.1f})")
        result.append(
            f"{a}: {parts[min(group)].section[:48]} stud at {xyz.round(2).tolist()}: "
            + " ".join(shape)
        )
    return "\n".join(result)


def propose(run, photos, folder, parts, groups, critique, cap):
    prompt = (
        """Improve the fine details on the latest validated sculpture. The first images are
target photos, last two are current front and oblique renders. Zoom in mentally on the small
features that make the subject recognizable. Look at real positions, angles and colors. Pay
particular attention to any missing or obscured items held between projections. Give those items
enough length and contrasting color to show through the gap. Preserve the main pose.
Here are detachable sections on round single studs. Each item lists anchor ID, label, position
in studs (X right, Y up, Z toward viewer), followed by part/color and LDraw origins relative to that stud.
Return ONLY a JSON list of operations, each with integer "anchor" and ONE of:
1. "turn": number of degrees RELATIVE to current piece in front view (+ raises a rightward
pointing tip, - lowers it). Small rotations help close gaps or separate details.
2. "python": a short string of restricted Python to REPLACE that attachment entirely.
A replacement is in a fresh local system whose sole support stud is (0,0,0). Local x right,
z UP in STUDS, y OUT toward viewer in PLATES. No need to re-create the support. Use
put('partID',color,x,y,z,yaw=0,f=world) by CENTER of footprint at BOTTOM height.
A=frame(yaw=-25) points +x 25 degrees UP. B=frame(yaw=30) points 30 degrees DOWN.
Example 6-long beam: A=frame(yaw=-10)\\nput('3666',179,2.5,0,0,f=A)\\nput('11477',179,4.5,1,0,-90,A)
3023/3623/3710/3666 are plates with lengths 2/3/4/6 along x. 3069b is a 2-long smooth tile.
11477 is a 2-long curved slope two plates tall at yaw -90; 54200 is a 1x1 cheese slope.
4073 round plate and 98138 round tile are 1 plate high. Color 179 is silver, 0 black, 15 white.
Do not import anything. Use JSON escaped newlines. Fit replacement within neighboring depth
layers. Do not move the anchors. Use 1-6 edits, one per anchor, no commentary.
Critique of current version:\n"""
        + critique[:1200]
        + "\n"
        + describe(parts, groups)
    )
    reply = ask(
        run,
        "accents",
        prompt,
        [*photos, folder / "front.png", folder / "angle.png"],
        cap,
        tokens=3500,
    )
    return reply


def apply_edits(workshop, parts, groups, reply):
    from .rebase import adapt
    from .surfaces import crossings

    try:
        ops = json.loads(reply[reply.index("[") : reply.rindex("]") + 1])
    except (ValueError, RecursionError):
        return parts, []
    if not isinstance(ops, list):
        return parts, []
    trial = list(parts)
    edited = []
    used = set()
    for op in ops[:6]:
        if not isinstance(op, dict):
            continue
        a = op.get("anchor")
        if type(a) is not int or a not in groups or used & (groups[a] | {a}):
            continue
        group = groups[a]
        if type(op.get("turn")) in (int, float) and 0 < abs(op["turn"]) <= 60:
            moved = turn(parts, a, group, -op["turn"])
            change = [moved[i] for i in sorted(group)]
        elif isinstance(op.get("python"), str) and len(op["python"]) <= 1800:
            result = workshop.runner.run(op["python"])
            if (
                result.error
                or not result.build
                or not 1 <= len(result.build.placements) <= 24
            ):
                continue
            origin = parts[a].xyz
            basis = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])
            change = [
                replace(
                    p,
                    xyz=origin + basis @ p.xyz,
                    matrix=basis @ p.matrix,
                    section=parts[min(group)].section,
                )
                for p in instances(result.build)
            ]
        else:
            continue
        rest = [p for i, p in enumerate(trial) if p is not None and i not in group]
        if (
            next(crossings(change), None) is not None
            or next(crossings(change + rest, set(range(len(change)))), None) is not None
        ):
            change = adapt(change, a, parts, groups, rest)
            if not change:
                continue
        for i in group:
            trial[i] = None
        trial.extend(change)
        used.update(group | {a})
        edited.append(a)
    return [p for p in trial if p is not None], edited


def detail_candidates(workshop, folder, photos, run, cap, critique):
    from .contour import add_candidate
    from .fan_cover import candidate
    from .fit import verify
    from .infill import add_panels
    from .roundbase import rounded
    from .stems import stalks

    script = folder / ("seated.py" if (folder / "seated.py").exists() else "build.py")
    outcome = workshop.runner.run(script.read_text())
    if outcome.error or not outcome.build:
        return []
    parts = instances(outcome.build)
    groups = branches(parts, json.loads((folder / "parts.json").read_text())["joints"])
    edited = []
    changed = parts
    if groups:
        try:
            reply = propose(run, photos, folder, parts, groups, critique, cap)
        except (provider.BudgetError, provider.ProviderError) as exc:
            # Optional attachment code can exhaust its output allowance.
            # Keep deterministic surface work eligible for the final review.
            (folder / "accents-error.txt").write_text(str(exc))
            reply = "[]"
        (folder / "accents.txt").write_text(reply)
        changed, edited = apply_edits(workshop, parts, groups, reply)
    options = []
    base = rounded(changed)
    curved, stems = stalks(workshop, base or changed)
    if stems and verify(
        workshop,
        folder / "curved",
        curved,
        {"accents": edited, "rounded": bool(base), "stems": stems},
    ):
        options.append(folder / "curved")
    if base and verify(
        workshop, folder / "rounded", base, {"accents": edited, "rounded": True}
    ):
        options.append(folder / "rounded")
    if (
        edited
        and not options
        and verify(
            workshop, folder / "details", changed, {"accents": edited, "rounded": False}
        )
    ):
        options.append(folder / "details")
    if not options and base and edited:
        original = rounded(parts)
        if original and verify(
            workshop, folder / "foundation", original, {"rounded": True}
        ):
            options.append(folder / "foundation")
    shape = add_candidate(
        workshop, options[0] if options else folder, folder / "contours"
    )
    if shape:
        options.append(shape)
    # Keep the incumbent and the uncapped surfaces in the same photo review.
    base_folder = options[-1] if options else folder
    if photos and add_panels(workshop, base_folder, folder / "infill", photos[0]):
        options.append(folder / "infill")
    if photos:
        fan = candidate(
            workshop, options[-1] if options else folder, folder / "fan", photos[0]
        )
        if fan:
            options.append(fan)
        from .contrast import candidate as accent_candidate
        from .pedestal import finishes

        options.extend(finishes(workshop, options[-1] if options else folder, folder))
        bright = accent_candidate(workshop, options[-1] if options else folder, folder)
        if bright:
            options.append(bright)
        from .remount import candidate as remount_candidate

        mounted = remount_candidate(
            workshop,
            options[-1] if options else folder,
            folder / "remounted",
            photos[0],
        )
        if mounted:
            options.append(mounted)
        from .tapers import candidate as taper_candidate

        narrowed = taper_candidate(
            workshop, options[-1] if options else folder, folder / "narrowed"
        )
        if narrowed:
            options.append(narrowed)
        from .shells import candidate as shell_candidate

        panel = shell_candidate(
            workshop, options[-1] if options else folder, folder / "shell"
        )
        if panel:
            options.append(panel)
    return options
