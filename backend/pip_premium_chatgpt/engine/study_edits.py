"""Editable, ordered Premium assemblies. Never execute imported source code."""

import json
import logging
import re
from collections import Counter, defaultdict
from dataclasses import replace
from functools import lru_cache

import numpy as np

from . import (
    ldraw,
    parts,
    physical,
    portfolio,
    premium_studies,
    reviewed_build,
    study_motion,
    study_tools,
)
from .build import Draft
from .paths import REF
from .seated_figure import rotation


def sources():
    result = {name: "car" for name in premium_studies.CARS}
    for key, row in portfolio.catalog().items():
        if (
            key.startswith("reviewed-")
            and row["kind"] == "model"
            and row.get("replay_verified")
            and not row.get("visual_only")
            and row["book"] == key + ".zip"
            and (REF / "portfolio" / (key + ".json")).is_file()
        ):
            result[key.removeprefix("reviewed-")] = row["domains"][0]
    return result


def select(design):
    """A damaged or stale reference must not prevent regular drafting."""
    name = candidate(design)
    if name:
        try:
            base(name)
        except (OSError, ValueError, KeyError, IndexError):
            logging.getLogger(__name__).warning(
                "Skipping invalid study %s", name, exc_info=True
            )
            return None
    return name


def candidate(design):
    plan = getattr(design, "feature_plan", None) or {}
    if (
        not plan
        or not design.o.workshop
        or design.o.strategy != "G"
        or getattr(design.o, "photos", ())
    ):
        return None
    text = design.o.prompt.lower()
    if "existing model" in text or "existing construction script" in text:
        return None
    available = sources()
    # Explicit named sources take precedence over an inferred family.
    for name in sorted(available, key=len, reverse=True):
        if re.search(
            r"\b" + re.escape(name.replace("-", " ")) + r"\b", text.replace("-", " ")
        ):
            return name
    domain = plan.get("domain")
    studies = plan.get("studies", {})
    parents = Counter(row.get("parent") for row in studies.get("sections", []))
    for family, patterns in premium_studies.SUBJECTS.items():
        for name, pattern in patterns.items():
            # A secondary detail like a pine next to a cabin must not take over.
            if family != domain and not parents["reviewed-" + name]:
                continue
            if name in available and re.search(r"\b(?:" + pattern + r")\b", text):
                return name
    # Keep the seated figure rig and purpose-built silhouette alternatives.
    if premium_studies.select(text, domain):
        return None
    model = studies.get("model") or {}
    key = model.get("id", "")
    if not key and parents:
        parent, count = parents.most_common(1)[0]
        if count >= 2 and parent and list(parents.values()).count(count) == 1:
            key = parent
    if key.startswith("reviewed-"):
        name = key.removeprefix("reviewed-")
        if available.get(name) == domain and name != "waters-edge":
            return name
    if domain == "car" and hasattr(design, "path"):
        manifest = design.path / "body-study/coupe-example.json"
        if manifest.exists():
            source = json.loads(manifest.read_text()).get("source")
            return next(
                (
                    key
                    for key in premium_studies.CARS
                    if source == f"examples/{key}.lua"
                ),
                None,
            )
    return None


@lru_cache(maxsize=3)
def base(name):
    if name not in sources():
        raise ValueError("Expected verified Premium source")
    if name in premium_studies.CARS:
        original = premium_studies.construct(premium_studies.program(name, ""))
        model = original.parts
        report = original.report
    else:
        model, _ = reviewed_build.drawing(name)
        report = physical.analyze(model)[0]
    if (
        not report["exportable"]
        or report["weak_links"]
        or not report["assembly"]["replay_verified"]
    ):
        raise ValueError("Source failed replay")
    return model, portfolio.fingerprint(model, ordered=True)


def surfaces(model):
    """Locate upright studs, including ones under removable finishes."""
    columns = defaultdict(list)
    studs = []
    for i, p in enumerate(model, 1):
        try:
            s = parts.profile(p.part)
        except ValueError:
            s = ldraw.geometry(p.part)
        mid = p.xyz + p.matrix @ ((s.low + s.high) / 2)
        half = abs(p.matrix) @ ((s.high - s.low) / 2)
        low, high = mid - half, mid + half
        for x in range(int(low[0] // 20), int(high[0] // 20) + 1):
            for z in range(int(low[2] // 20), int(high[2] // 20) + 1):
                columns[x, z].append((i, low, high))
        for stud in s.studs:
            if (p.matrix @ stud[3:])[1] < -0.99999:
                xyz = p.xyz + p.matrix @ stud[:3]
                if np.max(abs(xyz - np.rint(xyz))) < 0.01:
                    studs.append((i, *map(int, np.rint(xyz))))
    planes = defaultdict(dict)
    for i, x, y, z in studs:
        covers = []
        for j, lo, hi in columns[x // 20, z // 20]:
            if (
                j != i
                and lo[1] < y - 1
                and lo[0] + 0.1 < x < hi[0] - 0.1
                and lo[2] + 0.1 < z < hi[2] - 0.1
            ):
                covers.append(j)
                if len(covers) > 2:
                    break
        if len(covers) <= 2:
            planes[y, x % 20, z % 20][x, z] = (i, tuple(covers))
    return planes


def describe(model):
    labels = defaultdict(Counter)
    for p in model:
        labels[p.section][p.color] += 1
    lines = [
        f"{k!r}: " + ", ".join(f"{c} x{n}" for c, n in v.most_common(12))
        for k, v in labels.items()
    ]
    groups = defaultdict(list)
    for (y, _, _), plane in sorted(surfaces(model).items()):
        for (x, z), (host, covers) in plane.items():
            if len(covers) > 1:
                continue
            groups[model[host - 1].section, y].append(
                (x, z, covers[0] if covers else 0)
            )
    count = Counter()
    data = []
    for (k, y), cells in groups.items():
        if count[k] >= 3 or sum(map(len, data)) > 9800:
            continue
        count[k] += 1
        table = defaultdict(list)
        for x, z, cap in sorted(cells, key=lambda c: (abs(c[0]), abs(c[1])))[:80]:
            table[cap].append([x, z])
        for cap, points in table.items():
            cover = f"remove {cap} ({model[cap - 1].part})" if cap else "open"
            data.append(
                f"{k} y={y} {cover}: {json.dumps(points, separators=(',', ':'))}"
            )
    return (
        "\n".join(lines)[:4000]
        + "\nUpright stud map, grouped by supporting section and Y. Rows show cover index to remove, then stud centers [x,z].\n"
        + "\n".join(data)
    )


def compile_edits(commands):
    if len(commands[0]) != 3 or len(commands) > 321:
        raise ValueError("Expected study ID, ordered digest and at most 320 edits")
    _, name, digest = commands[0]
    if not isinstance(name, str) or name not in sources():
        raise ValueError("Invalid source")
    original, expected = base(name)
    if digest != expected:
        raise ValueError("Study fingerprint mismatch")
    model = [replace(p) for p in original]
    removed = set()
    added = []
    sections = defaultdict(list)
    for i, p in enumerate(model, 1):
        sections[p.section].append(i)
    plan = {}
    shifts = {}
    joints = {}
    contour = None
    for cmd in commands[1:]:
        match cmd:
            case ["studyPlan", str(label), str(action), str(reason)]:
                if (
                    label not in sections
                    or label in plan
                    or action not in ("preserve", "adapt", "redesign", "replace")
                    or not reason.strip()
                ):
                    raise ValueError(f"Invalid or duplicate section plan {label}")
                plan[label] = {"action": action, "reason": reason}
                if action == "replace":
                    removed.update(sections[label])
            case ["studyShift", str(label), int(dx), int(dy), int(dz)]:
                if (
                    label not in sections
                    or label in shifts
                    or max(abs(dx), abs(dy), abs(dz)) > 1200
                ):
                    raise ValueError("Expected one bounded shift per source section")
                shifts[label] = [dx, dy, dz]
                for i in sections[label]:
                    model[i - 1].xyz = original[i - 1].xyz + shifts[label]
            case ["studyPivot", int(anchor), int(depth), int(c)]:
                if (
                    anchor in joints
                    or len(joints) >= 4
                    or c not in ldraw.palette()
                    or c in (16, 24)
                ):
                    raise ValueError("Expected distinct hinge anchor and valid color")
                hosts, levels = study_motion.moving_branch(original, anchor)
                if depth < 0 or depth >= len(levels):
                    raise ValueError("Invalid joint depth")
                keep = set.union(*(levels[: depth + 1] if depth else levels))
                removed.update(i + 1 for i in set.union(*levels) - keep)
                joints[anchor] = (hosts, keep, c)
            case ["studyProfile", str(label), int(y), int(dz)]:
                if contour or dz not in (20, 40, -20):
                    raise ValueError("Choose one tested profile")
                contour = (label, y, dz)
            case ["studyFlatWheel", int(x), int(y), int(z), int(rim)]:
                added.extend(study_tools.flat_wheel(x, y, z, rim))
            case ["studyWheel", int(x), int(y), int(z), str(side), int(size), int(rim)]:
                added.extend(study_tools.wheel(x, y, z, side, size, rim))
            case ["studyJoint", str(kind), int(c), int(x), int(y), int(z), int(angle)]:
                added.extend(study_tools.pair(kind, c, x, y, z, angle))
            case [
                "studyMount",
                str(n),
                int(c),
                int(h),
                int(x),
                int(y),
                int(z),
                int(yaw),
            ]:
                added.extend(study_tools.mount(n, c, h, x, y, z, yaw))
            case ["studyColor", str(label), int(old), int(new), *alternative]:
                if len(alternative) > 1 or any(
                    type(c) != int or c not in ldraw.palette() or c in (16, 24)
                    for c in alternative
                ):
                    raise ValueError("Expected a single stock fallback color")
                if new not in ldraw.palette() or new in (16, 24):
                    raise ValueError("Invalid color")
                for p, q in zip(model, original, strict=True):
                    if (label == "*" or label == p.section) and old == q.color:
                        p.color = next(
                            (
                                c
                                for c in [new, *alternative]
                                if c in parts.colors(p.part)
                            ),
                            p.color,
                        )
            case ["studyRemove", int(i)]:
                if not 1 <= i <= len(model):
                    raise ValueError("Invalid cover index")
                removed.add(i)
            case ["studyPart", str(n), int(c), int(x), int(y), int(z), *turns]:
                if len(turns) > 3 or any(type(t) != int or t % 90 for t in turns):
                    raise ValueError("Expected quarter turns")
                if n not in parts.APPROVED or c not in parts.colors(n) or c in (16, 24):
                    raise ValueError(f"Unavailable part/color {n} {c}")
                mat = np.eye(3)
                for angle, axis in zip(turns, (1, 0, 2), strict=False):
                    mat = mat @ rotation(angle, axis).round()
                added.append(
                    ldraw.Instance(
                        n, c, np.array([x, y, z], float), mat, "Custom assembly"
                    )
                )
            case _:
                raise ValueError(f"Invalid study command {str(cmd)[:130]}")
    if not added or len(added) > 400 or len(removed) == len(model):
        raise ValueError("Keep a connected source anchor and add 1-400 pieces")
    for hosts, keep, c in joints.values():
        if any(i + 1 in removed for i in hosts | keep):
            raise ValueError(
                "Do not remove or replace a protected joint. Use studyPivot to trim."
            )
        for i in keep:
            if c in parts.colors(model[i].part):
                model[i].color = c
    reshaped = {}
    if contour:
        label, y, dz = contour
        graph = physical.analyze(original)[3]
        cut = study_motion.profile_cut(original, graph, label, y)
        if not cut or label in shifts:
            raise ValueError("No separable course. Use the listed profile.")
        layer, upper = cut
        removed.update(i + 1 for i in layer)
        reshaped = {
            "section": label,
            "course": y,
            "cut": sorted(i + 1 for i in layer),
            "shift": [0, 24, dz],
        }
    for label, indices in sections.items():
        if label in plan:
            entry = plan[label]
            entry["removed"] = len(removed.intersection(indices))
            entry["retained"] = len(indices) - entry["removed"]
            if entry["action"] == "preserve" and entry["removed"]:
                raise ValueError(
                    f"Cannot cut preserved {label}. Declare redesign first."
                )
            if not entry["retained"] and label in shifts:
                raise ValueError(f"Cannot move a deleted section {label}")
        elif plan and removed.issuperset(indices):
            raise ValueError(f"Declare the redesign before deleting {label}")
    retained = [p for i, p in enumerate(model, 1) if i not in removed]
    # A recolored replacement at the old pose is still the same assembly.
    previous = Counter(replace(original[i - 1], color=16).line() for i in removed)
    if not Counter(replace(p, color=16).line() for p in added) - previous:
        raise ValueError("Build new geometry, not just a color swap")
    built = retained + added
    ids = [i for i in range(1, len(model) + 1) if i not in removed]
    if contour:
        graph = physical.analyze(built)[3]
        moving = {j for j, i in enumerate(ids) if i - 1 in upper}
        # Follow new details attached to the upper section without crossing back into the base.
        todo = list(moving)
        while todo:
            for j in graph[todo.pop()]:
                if j >= len(ids) and j not in moving:
                    moving.add(j)
                    todo.append(j)
        built = study_motion.move(built, moving, reshaped["shift"])
        reshaped["moved"] = len(moving)
    report, _, order, _ = physical.analyze(built)
    poses = []
    if report["exportable"]:
        for anchor in joints:
            posed, info = study_motion.alternate(built, ids.index(anchor) + 1)
            other = physical.analyze(posed)[0]
            if not other["exportable"] or not other["assembly"]["replay_verified"]:
                raise ValueError(
                    f"Second hinge pose failed {other['errors'][:4]} {other['weak_links'][:3]}"
                )
            poses.append(dict(info, original=anchor))
    meta = {
        "source": name,
        "ordered_sha256": digest,
        "original": len(model),
        "section_plan": plan,
        "shifts": shifts,
        "poses": poses,
        "profile": reshaped,
        "retained": len(retained),
        "removed": sorted(removed),
        "recolored": sum(
            p.color != q.color and i not in removed
            for i, (p, q) in enumerate(zip(model, original, strict=True), 1)
        ),
        "added": [[p.part, p.color] for p in added],
    }
    report["study_adaptation"] = meta
    return Draft(built, report, order, [], report, built)


def instructions(name, prompt=""):
    model, digest = base(name)
    source_report, _, _, graph = physical.analyze(model)
    options = "\n".join(study_tools.compact_roots(model, graph))
    return f"""You are a LEGO designer. Output ONLY runnable compact Lua. The user's target determines the silhouette. Reuse the engineering, freely REBUILD mismatched features. Do not just add decorations to a recolored donor. Study the source image and measured interfaces. For a change of species or type replace identifying outlines, adjust proportions and negative space. For a role change keep matching contours. Before choosing geometry search in order: complete stock mechanisms, unconventional recognizable pieces, articulated or sideways mounts, curves and wedges. Plain plates bricks tiles last for necessary internal ties and exact mount lands. No brick imitation of a stocked mechanism. Check silhouette from the side as well as front.
editStudy("{name}","{digest}") first loads the assembly.
Then PLAN BEFORE BUILDING. studyPlan("exact section","action","reason under 90 chars") once per relevant original section. preserve = keep, adapt = reuse with changes, redesign = selectively cut/reposition, replace = DELETES THE ENTIRE named section immediately. For other sections preserve by default. No percentage quota. Keep sound load paths and joint pairs. Be decisive where donor and target differ. Examine spans and connections before replacing. Reconnect every edge or remove the orphan. Add new pieces yourself.
studyShift("section",dx,dy,dz) translates ALL remaining section pieces together, e.g. separate features to elongate limbs and bridge gaps using stock. World LDU deltas. Shift each once. Remember balance at feet. All added positions absolute.
studyColor("section name",originalColor,newColor,optionalFallbackColor) recolor all compatible pieces of the original color in the named section. Use "*" for the whole model. Original color is always before edits. You can override a broad recolor in a specific section. For a body respray use an optional fourth argument such as 0 for contrasting black trim where the desired new color is unavailable. Otherwise those pieces retain the original color.
studyRemove(index) remove ANY ONE original piece by 1-based index. Only clear the space needed. Rebuild any gaps or exposed supports. Prefer high, wide, level surfaces and avoid obstructions.
studyPart("partID",color,x,y,z,yaw,pitch,roll) installs an individual part. Position is the LDraw origin in the supplied study coordinates. Integer LDU. Optional angles multiples of 90, Ry(yaw)*Rx(pitch)*Rz(roll) right handed. Any ordinary Lua loops allowed. No other helpers, no external data. Use only available additions. Provide comments naming each assembly.
Stud spacing=20, plate=8, brick=24. X across, +Z toward front, Y DOWN (higher = more negative). At yaw zero use EXACT measured xz footprint below. Yaw 90 swaps width/depth. Center rectangular pieces over the supporting studs. Position Y = supporting surface Y minus part's high y value. New top surface = Y + low y. Curved slopes may have origin at the BOTTOM. Tile tops and curved roofs lack studs. 15068 rises toward +Z; 87087 has a side stud pointing -Z at y=10. Make sure nothing overlaps. Start with a straightforward feasible construction and respond to physical checks. Use enough pieces for the correct contour. 320 calls max, up to 400 added pieces. Black 0, blue 1, green 2, red 4, yellow 14, white 15, tan 19, orange 25, brown 70, light grey 71, dark grey 72, dark blue 272.
Existing sections and color counts for {name} ({len(model)} pieces):
{describe(model)}
Original interface map (sampled for large models): index, part, origin x,y,z, B=0 F=180 L=90 R=-90 yaw, external neighbor indices. Preserve the join location or substitute an equivalent fitted support.
{study_tools.interfaces(model, graph)}
{study_motion.guidance(model, source_report, graph)}
Verified short interfaces if donor projections are too long:
{options}
If adapting to a different subject, rebuild its most distinctive mismatched section from its attachment points. Never let long internal beams force the old profile. Judge requested proportions relative to adjacent features. Focus first on one unmistakable change. Avoid spending the draft budget on decoration.
SPECIALTY COMMANDS (use these before individual pieces):
studyFlatWheel(x,y,z,71) full road spare mounted flat on real vertical axle, rim 56145 and tire 44309 diameter 108. Anchor is midpoint of TWO exposed top studs x±10 at y,z. Entire mount included. Tire center at x,y-86,z-24. Leave clear space x±55 z-80..z+32 from y-52 upward. Use THIS for roof cargo or deck spares unless specifically requested upright. Match the low profile. Never stand a spare up just to match diameter.
studyWheel(x,y,z,"R",48,71) upright wheel or display wheel: includes black bearing stand, shaft, rim, tire, retainer. Anchor is midpoint of TWO top studs at (x,y,z±10) running along Z. Leaves bottom tire clearance above flat deck. R tire to +X or L to -X. Size 48 (15413 tire 56145 rim) center x+37 y-86 diameter124, size 56 (41897 tire 56908 rim) x+47 y-86 diameter140 or compact size 0 (18977 tire 18976 rim) x+26 y-38 diameter60. Mirror X for L. Leave space for assembly. Rim color 71. Use when appropriate.
studyJoint("clip",0,x,y,z,45) installs 48336 handle and 60470a clips at handle origin, pitch 30/40/45/50/55/60. Mount the handle on a +Z edge at y=stud plane minus 8, two studs x±10, keep +Z clear for tilt. "hinge" installs 3937 + 3938, pitch 15/30/45/60 at base origin.
studyMount("accessoryID",color,hostColor,x,y,z,yaw) installs host at its origin, any listed adapter, and accessory via measured connector. For a compact flat spare studyMount("50861",0,0,x,y,z,0) uses 20482 stud mount and 50862 rim, diameter 54, host Y=deck minus 8. Use only at appropriate scale. Use these scored candidates when they fit:
{study_tools.choices(prompt)}"""


def draft(design, items, name, retry=False):
    from . import adaptation, provider
    from .render import render

    design.sys = instructions(name, design.o.prompt)
    (design.path / "study-system.txt").write_text(design.sys)
    image = design.path / "study-source.png"
    render(base(name)[0], "angle", 720).save(image)
    items = [
        *items,
        provider.image_block(image, 640),
        provider.say(
            "This last image is the unmodified source. Transform the construction using the study commands, starting with editStudy and studyPlan. Identify what shape needs replacing and which mechanisms fit first. Other examples are reference only. Use the exact source and digest shown in the system. Request: "
            + design.o.prompt
        ),
    ]
    return adaptation.fit(design, items, name, "study", retry)


def main():
    """Inspect a registered source offline with the same checks used during drafting."""
    import argparse

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("slug", choices=sorted(sources()))
    args = parser.parse_args()
    model, digest = base(args.slug)
    print(f"{args.slug} | {len(model)} parts | {digest}")
    print(describe(model))


if __name__ == "__main__":
    main()
