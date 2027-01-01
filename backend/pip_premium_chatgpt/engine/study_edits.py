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
    reviewed_build,
    study_tools,
)
from .build import Draft
from .paths import REF
from .seated_figure import rotation


def sources():
    result = {}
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
        or (
            getattr(design.o, "photos", ()) and not plan.get("studies", {}).get("model")
        )
    ):
        return None
    text = design.o.prompt.lower()
    if "existing model" in text or "existing construction script" in text:
        return None
    available = sources()
    studies = plan.get("studies", {})
    domain = plan.get("domain")
    key = (studies.get("model") or {}).get("id", "")
    if not key and "alternatives" not in studies:
        parents = Counter(row.get("parent") for row in studies.get("sections", []))
        if parents:
            parent, n = parents.most_common(1)[0]
            if n >= 2 and list(parents.values()).count(n) == 1:
                key = parent or ""
        if not key:
            from .source_choice import rank

            rows = rank(domain, text, getattr(design, "target", []), None)
            key = next(
                (
                    r["id"]
                    for r in rows
                    if not r["rejected"] and (r["keywords"] or domain == "figure")
                ),
                "",
            )
    name = key.removeprefix("reviewed-")
    if available.get(name) == domain and name in available:
        return name
    return None


@lru_cache(maxsize=3)
def base(name):
    if name not in sources():
        raise ValueError("Expected verified Premium source")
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
    label_new = "Custom assembly"
    seats = None
    for cmd in commands[1:]:
        match cmd:
            case ["section", str(label)] if label.strip():
                label_new = " ".join(label.split())[:65]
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
            case [
                "studyDetail",
                int(x),
                int(y),
                int(z),
                int(cover),
                str(n),
                int(c),
                int(yaw),
            ]:
                if seats is None:
                    seats = surfaces(original)
                host, covers = seats.get((y, x % 20, z % 20), {}).get(
                    (x, z), (None, ())
                )
                if host is None or covers != ((cover,) if cover else ()):
                    raise ValueError("Use a measured stud and its exact single cover")
                if (
                    n not in parts.APPROVED
                    or c not in parts.colors(n)
                    or c in (16, 24)
                    or yaw % 90
                ):
                    raise ValueError("Choose a stocked part/finish and quarter turn")
                sockets = parts.profile(n).sockets
                if len(sockets) != 1 or any(sockets[0][[0, 2]]):
                    raise ValueError(
                        "studyDetail needs a single centered underside socket"
                    )
                if cover:
                    removed.add(cover)
                origin = np.array([x, y, z], float) - sockets[0]
                added.append(
                    ldraw.Instance(n, c, origin, rotation(yaw, 1).round(), label_new)
                )
            case ["studyPart", str(n), int(c), int(x), int(y), int(z), *turns]:
                if len(turns) > 3 or any(type(t) != int or t % 90 for t in turns):
                    raise ValueError("Expected quarter turns")
                if n not in parts.APPROVED or c not in parts.colors(n) or c in (16, 24):
                    raise ValueError(f"Unavailable part/color {n} {c}")
                mat = np.eye(3)
                for angle, axis in zip(turns, (1, 0, 2), strict=False):
                    mat = mat @ rotation(angle, axis).round()
                added.append(
                    ldraw.Instance(n, c, np.array([x, y, z], float), mat, label_new)
                )
            case _:
                raise ValueError(f"Invalid study command {str(cmd)[:130]}")
    if not added or len(added) > 400 or len(removed) == len(model):
        raise ValueError("Keep a connected source anchor and add 1-400 pieces")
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
    report, _, order, _ = physical.analyze(built)
    meta = {
        "source": name,
        "ordered_sha256": digest,
        "original": len(model),
        "section_plan": plan,
        "retained_by_section": dict(Counter(p.section for p in retained)),
        "added_by_section": dict(Counter(p.section for p in added)),
        "shifts": shifts,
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
    graph = physical.analyze(model)[3]
    options = "\n".join(study_tools.compact_roots(model, graph))
    return f"""You are a LEGO designer. Output ONLY runnable compact Lua. The user's target determines the silhouette. Reuse the engineering, freely REBUILD mismatched features. Do not just add decorations to a recolored donor. Study the source image and measured interfaces. For a change of species or type replace identifying outlines, adjust proportions and negative space. For a role change keep matching contours. Before choosing geometry search in order: complete stock mechanisms, unconventional recognizable pieces, articulated or sideways mounts, curves and wedges. Plain plates bricks tiles last for necessary internal ties and exact mount lands. No brick imitation of a stocked mechanism. Check silhouette from the side as well as front.
editStudy("{name}","{digest}") first loads the assembly.
Then PLAN BEFORE BUILDING. studyPlan("exact section","action","reason under 90 chars") once per relevant original section. preserve = keep, adapt = reuse with changes, redesign = selectively cut/reposition, replace = DELETES THE ENTIRE named section immediately. First identify one connected donor anchor to preserve or adapt. Never replace every section. If all outlines differ keep an internal joint or carrier and rebuild around it. For other sections preserve by default. No percentage quota. Keep sound load paths and joint pairs. Be decisive where donor and target differ. Examine spans and connections before replacing. Reconnect every edge or remove the orphan. Add new pieces yourself.
studyShift("section",dx,dy,dz) translates ALL remaining section pieces together, e.g. separate features to elongate limbs and bridge gaps using stock. World LDU deltas. Shift each once. Remember balance at feet. All added positions absolute.
studyColor("section name",originalColor,newColor,optionalFallbackColor) recolor all compatible pieces of the original color in the named section. Use "*" for the whole model. Original color is always before edits. You can override a broad recolor in a specific section. For a body respray use an optional fourth argument such as 0 for contrasting black trim where the desired new color is unavailable. Otherwise those pieces retain the original color.
studyRemove(index) remove ANY ONE original piece by 1-based index. Only clear the space needed. Rebuild any gaps or exposed supports. Prefer high, wide, level surfaces and avoid obstructions.
studyDetail(x,y,z,cover,"partID",color,yaw) is a compact option. Use exact stud x,y,z from the map below, 0 if open or the one stated cover index. This removes that cover and calculates height for a single socket part. Choose 54200 small wedge, 35464 curved slope, 25269 quarter tile, 98138 round tile, 24866 flower, 3062b cylinder, 4073 stud or 85861 hollow stud if stocked. Each position once, yaw multiple of 90. Keep critical supports.
studyPart("partID",color,x,y,z,yaw,pitch,roll) installs an individual part. Position is the LDraw origin in the supplied study coordinates. Integer LDU. Optional angles multiples of 90, Ry(yaw)*Rx(pitch)*Rz(roll) right handed. Any ordinary Lua loops allowed. No other helpers, no external data. Use only available additions. Use section("name") before each new group of studyPart calls. Give independent moving sections distinct names matching the target.
Stud spacing=20, plate=8, brick=24. X across, +Z toward front, Y DOWN (higher = more negative). At yaw zero use EXACT measured xz footprint below. Yaw 90 swaps width/depth. Center rectangular pieces over the supporting studs. Position Y = supporting surface Y minus part's high y value. New top surface = Y + low y. Curved slopes may have origin at the BOTTOM. Tile tops and curved roofs lack studs. 15068 rises toward +Z; 87087 has a side stud pointing -Z at y=10. Make sure nothing overlaps. Start with a straightforward feasible construction and respond to physical checks. Use enough pieces for the correct contour. 320 calls max, up to 400 added pieces. Black 0, blue 1, green 2, red 4, yellow 14, white 15, tan 19, orange 25, brown 70, light grey 71, dark grey 72, dark blue 272.
Existing sections and color counts for {name} ({len(model)} pieces):
{describe(model)}
Original interface map (sampled for large models): index, part, origin x,y,z, B=0 F=180 L=90 R=-90 yaw, external neighbor indices. Preserve the join location or substitute an equivalent fitted support.
{study_tools.interfaces(model, graph)}
Verified short interfaces if donor projections are too long:
{options}
If adapting to a different subject, rebuild its most distinctive mismatched section from its attachment points. Never let long internal beams force the old profile. Judge requested proportions relative to adjacent features. Focus first on one unmistakable change. Avoid spending the draft budget on decoration.
SPECIALTY COMMANDS (use these before individual pieces):
studyWheel(x,y,z,"R",48,71) real upright spare or display wheel: includes black bearing stand, shaft, rim, tire, retainer. Anchor is midpoint of TWO top studs at (x,y,z±10) running along Z. Leaves bottom tire clearance above flat deck. R tire to +X or L to -X. Size 48 (15413 tire 56145 rim) center x+37 y-86 diameter124, size 56 (41897 tire 56908 rim) x+47 y-86 diameter140 or compact size 0 (18977 tire 18976 rim) x+26 y-38 diameter60. Mirror X for L. Leave space for assembly. Rim color 71. Use when appropriate.
studyJoint("clip",0,x,y,z,45) installs 48336 handle and 60470a clips at handle origin, pitch 30/40/45/50/55/60. Mount the handle on a +Z edge at y=stud plane minus 8, two studs x±10, keep +Z clear for tilt. "hinge" installs 3937 + 3938, pitch 15/30/45/60 at base origin.
studyMount("accessoryID",color,hostColor,x,y,z,yaw) installs host at its origin, any listed adapter, and accessory via measured connector. For a compact flat spare studyMount("50861",0,0,x,y,z,0) uses 20482 stud mount and 50862 rim, diameter 54, host Y=deck minus 8. Use only at appropriate scale. Use these scored candidates when they fit:
{study_tools.choices(prompt)}"""


def draft(design, items, name, retry=False):
    from . import adaptation, provider
    from .render import render

    design.sys = instructions(name, design.o.prompt)
    if message := getattr(design, "assembly_guidance", ""):
        design.sys += "\nAdditional authorized study command. " + message
    (design.path / "study-system.txt").write_text(design.sys)
    image = design.path / "study-source.png"
    render(base(name)[0], "angle", 720).save(image)
    items = [
        *items,
        provider.image_block(image, 640),
        provider.say(
            "This last image is the unmodified source. Transform the construction using the study commands, starting with editStudy and studyPlan. Identify what shape needs replacing and which mechanisms fit first. Work economically: write the executable Lua promptly. For the first draft adapt the existing load-bearing structure, harmonize the entire palette using studyColor and design one distinctive physical change on measured mounts. Prefer a compact set of edits (around 30 calls, more if necessary). Budget reasoning for the distinctive section, avoid rebuilding compatible geometry. Use compatible measured sections from other examples where helpful. Invent new assemblies if fit fails. Use the exact source and digest shown in the system. Request: "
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
