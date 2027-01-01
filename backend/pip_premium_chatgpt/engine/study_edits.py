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
    study_map,
    study_poses,
    study_tools,
)
from .build import Draft
from .paths import REF
from .seated_figure import rotation


def sources():
    """Eligible donors for new construction and mechanical fitting."""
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


def replayable(name):
    """Keep saved car programs executable without proposing them as new donors."""
    return name in premium_studies.CARS or name in sources()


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
    if not plan or not design.o.workshop or design.o.strategy != "G":
        return None
    text = design.o.prompt.lower()
    if "existing model" in text or "existing construction script" in text:
        return None
    available = sources()
    # A selected whole model takes precedence over family heuristics and rigs.
    studies = plan.get("studies", {})
    selected = (studies.get("model") or {}).get("id", "")
    if selected.startswith("reviewed-") and selected[9:] in available:
        return selected[9:]
    # Explicit named sources take precedence over an inferred family.
    for name in sorted(available, key=len, reverse=True):
        if re.search(
            r"\b" + re.escape(name.replace("-", " ")) + r"\b", text.replace("-", " ")
        ):
            return name
    domain = plan.get("domain")
    if domain == "fauna":
        selected = (studies.get("model") or {}).get("id") or portfolio.animal_source()
        if selected and available.get(selected.removeprefix("reviewed-")) == domain:
            return selected.removeprefix("reviewed-")
    parents = Counter(row.get("parent") for row in studies.get("sections", []))
    if parents:
        key, count = parents.most_common(1)[0]
        if key and count >= 2 and list(parents.values()).count(count) == 1:
            parent = key.removeprefix("reviewed-")
            if available.get(parent) == domain:
                return parent
    if getattr(design.o, "photos", ()):
        return None
    for family, patterns in premium_studies.SUBJECTS.items():
        for name, pattern in patterns.items():
            # A secondary detail like a pine next to a cabin must not take over.
            if family != domain and not parents["reviewed-" + name]:
                continue
            if name in available and re.search(r"\b(?:" + pattern + r")\b", text):
                return name
    return None


@lru_cache(maxsize=3)
def base(name):
    if not replayable(name):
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


@lru_cache(maxsize=3)
def interfaces(name, digest):
    model, expected = base(name)
    if digest != expected:
        raise ValueError("Study fingerprint mismatch")
    graph = physical.analyze(model, planning=False)[3]
    return graph, study_poses.options(model, graph)


def compile_edits(commands):
    if len(commands[0]) != 3 or len(commands) > 321:
        raise ValueError("Expected study ID, ordered digest and at most 320 edits")
    _, name, digest = commands[0]
    if not isinstance(name, str) or not replayable(name):
        raise ValueError("Invalid source")
    original, expected = base(name)
    if digest != expected:
        raise ValueError("Study fingerprint mismatch")
    model = [replace(p) for p in original]
    removed = set()
    added = []
    local_sites = {}
    sections = defaultdict(list)
    for i, p in enumerate(model, 1):
        sections[p.section].append(i)
    plan = {}
    shifts = {}
    rotations = {}
    label_new = "Custom assembly"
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
            case ["studyRotate", str(key)]:
                choices = interfaces(name, digest)[1]
                if key in rotations or key not in choices:
                    raise ValueError("Expected a unique listed study rotation")
                rotations[key] = choices[key]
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
            case ["studyPrune", int(parent), int(child)]:
                graph = interfaces(name, digest)[0]
                removed.update(study_map.branch(graph, parent, child))
            case ["studyRemove", int(i)]:
                if not 1 <= i <= len(model):
                    raise ValueError("Invalid cover index")
                removed.add(i)
            case ["studyPart", *args] | ["studyLocal", *args]:
                anchor = None
                if cmd[0] == "studyLocal":
                    if (
                        not args
                        or type(args[0]) != int
                        or not 1 <= args[0] <= len(original)
                    ):
                        raise ValueError("Expected original study frame index")
                    anchor = original[args.pop(0) - 1]
                match args:
                    case [str(n), int(c), int(x), int(y), int(z), *turns]:
                        pass
                    case _:
                        raise ValueError("Expected part, color and XYZ coordinates")
                if len(turns) > 3 or any(type(t) != int or t % 90 for t in turns):
                    raise ValueError("Expected quarter turns")
                if n not in parts.APPROVED or c not in parts.colors(n) or c in (16, 24):
                    raise ValueError(f"Unavailable part/color {n} {c}")
                mat = np.eye(3)
                for angle, axis in zip(turns, (1, 0, 2), strict=False):
                    mat = mat @ rotation(angle, axis).round()
                xyz = np.array([x, y, z], float)
                if anchor is not None:
                    local_sites[str(len(added))] = [cmd[1], x, y, z]
                    xyz = anchor.xyz + anchor.matrix @ xyz
                    mat = anchor.matrix @ mat
                added.append(ldraw.Instance(n, c, xyz, mat, label_new))
            case _:
                raise ValueError(f"Invalid study command {str(cmd)[:130]}")
    study_poses.apply(model, rotations.values(), removed, shifts)
    if (not added and not rotations) or len(added) > 400 or len(removed) == len(model):
        raise ValueError("Keep a source anchor and rotate a joint or add 1-400 pieces")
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
    if (
        not rotations
        and not Counter(replace(p, color=16).line() for p in added) - previous
    ):
        raise ValueError("Build new geometry, not just a color swap")
    built = retained + added
    report, _, order, graph = physical.analyze(built)
    kept = [i for i in range(len(model)) if i + 1 not in removed]
    original_graph = interfaces(name, digest)[0]
    connections = sum(
        1
        for i, src in enumerate(kept)
        for j in graph[i]
        if i < j < len(kept) and kept[j] in original_graph[src]
    )
    meta = {
        "source": name,
        "ordered_sha256": digest,
        "original": len(model),
        "section_plan": plan,
        "shifts": shifts,
        "rotations": list(rotations),
        "retained": len(retained),
        "retained_connections": connections,
        "removed": sorted(removed),
        "recolored": sum(
            p.color != q.color and i not in removed
            for i, (p, q) in enumerate(zip(model, original, strict=True), 1)
        ),
        "added": [[p.part, p.color] for p in added],
    }
    meta["retained_by_section"] = {
        label: len(set(indices) - removed) for label, indices in sections.items()
    }
    if local_sites and not report["exportable"]:
        meta["local_sites"] = local_sites
    report["study_adaptation"] = meta
    return Draft(built, report, order, [], report, built)


def instructions(name, prompt=""):
    model, digest = base(name)
    graph, poses = interfaces(name, digest)
    menu = sorted(poses.items(), key=lambda item: -len(item[1].moving))[:12]
    turns = "\n".join(pose.describe(model, key) for key, pose in menu)
    if turns:
        turns = (
            "For a pose change use these exact studyRotate calls. Each turns the whole "
            "attached branch around its bearing. Pick disjoint branches once each. "
            "Keep their parts and mounts intact. No shift or additions required. "
            "Check tip coordinates and full assembly clearance. Skip unsuitable poses.\n"
            + turns
            + "\n"
        )
    options = "\n".join(study_tools.compact_roots(model, graph))
    guidance = study_map.describe(model, graph)
    return f"""You are a LEGO designer. Output ONLY runnable compact Lua. The user's target determines the silhouette. Keep engineered features that serve the request. Try a joint pose before rebuilding. Do not just add decorations to a recolored donor. Study the source image and measured interfaces. For a change of species or type replace identifying outlines, adjust proportions and negative space. For a role change keep matching contours. Before choosing geometry search in order: complete stock mechanisms, unconventional recognizable pieces, articulated or sideways mounts, curves and wedges. Plain plates bricks tiles last for necessary internal ties and exact mount lands. No brick imitation of a stocked mechanism. Check silhouette from the side as well as front.
editStudy("{name}","{digest}") first loads the assembly.
Start from the loaded model. Think through the actual edits like an experienced builder. Compare the request to the source by function. Preserve intact structural assemblies, especially the torso, hip or shoulder bearings and complete limb chains when applicable. Prefer a small number of surgical edits to rebuilding. Identify incompatible features and ornaments, remove them with their redundant connectors, replace end details on their original mounts, adapt length at existing joints, and recolor ALL visible source colors to a coherent target palette. Where a distinctive feature must be rebuilt, use the supplied local mounting plane, then design its complete shape with exact coordinates. Prioritize a convincing silhouette and expression from every view. Keep the source's level of engineering. Never reduce an assembly to a token anchor. Use brief Lua comments for your decisions.
Then PLAN BEFORE BUILDING. studyPlan("exact section","action","reason under 90 chars") once per relevant original section. preserve = keep, adapt = reuse with changes, redesign = selectively cut/reposition, replace = DELETES THE ENTIRE named section immediately. First identify one connected donor anchor to preserve or adapt. Never replace every section. Keep connected subassemblies that already work. For other sections preserve by default. No percentage quota. Keep sound load paths and joint pairs. Be decisive where donor and target differ. Examine spans and connections before replacing. Reconnect every edge or remove the orphan. Add new pieces yourself if needed.
{turns}studyShift("section",dx,dy,dz) translates ALL remaining section pieces together, e.g. separate features to elongate limbs and bridge gaps using stock. World LDU deltas. Shift each once. Remember balance at feet. studyPart positions are absolute.
studyColor("section name",originalColor,newColor,optionalFallbackColor) recolor all compatible pieces of the original color in the named section. Use "*" for the whole model. Original color is always before edits. You can override a broad recolor in a specific section. For a body respray use an optional fourth argument such as 0 for contrasting black trim where the desired new color is unavailable. Otherwise those pieces retain the original color.
studyPrune(parent,child) removes the smaller branch beginning at child, keeping parent. Only use the listed cuts. Keep section interfaces unless detaching the entire branch. Never remove through structural supports.
studyRemove(index) remove ANY ONE original piece by 1-based index. Only clear the space needed. Rebuild any gaps or exposed supports. Prefer high, wide, level surfaces and avoid obstructions.
studyLocal(originalIndex,"partID",color,x,y,z,yaw,pitch,roll) works like studyPart in the original piece's coordinate frame, even after removing it. (0,0,0) with no angles inherits its exact mounted position and orientation.
studyPart("partID",color,x,y,z,yaw,pitch,roll) installs an individual part. Position is the LDraw origin in the supplied study coordinates. Integer LDU. Optional angles multiples of 90, Ry(yaw)*Rx(pitch)*Rz(roll) right handed. Any ordinary Lua loops allowed. No other helpers, no external data. Use only available additions. Use section("name") before each new group of studyPart calls. Give independent moving sections distinct names matching the target.
Stud spacing=20, plate=8, brick=24. X across, +Z toward front, Y DOWN (higher = more negative). At yaw zero use EXACT measured xz footprint below. Yaw 90 swaps width/depth. Center rectangular pieces over the supporting studs. Position Y = supporting surface Y minus part's high y value. New top surface = Y + low y. Curved slopes may have origin at the BOTTOM. Tile tops and curved roofs lack studs. 15068 rises toward +Z; 87087 has a side stud pointing -Z at y=10. Make sure nothing overlaps. Start with a straightforward feasible construction and respond to physical checks. Use enough pieces for the correct contour. 320 calls max, up to 400 added pieces. Black 0, blue 1, green 2, red 4, yellow 14, white 15, tan 19, orange 25, brown 70, light grey 71, dark grey 72, dark blue 272.
Existing sections and color counts for {name} ({len(model)} pieces):
{describe(model)}
Measured source breakdown. Each section lists design ID and title followed by its ORIGINAL PLACEMENT indices. a..b means all indices inclusive. For repeated terminal details use Lua loops to remove and replace with studyLocal at matching indices. Preserve load-bearing flat contacts: use a square tile 3070b in place of an exposed 1x1 clip tile near the floor, never a round edge against the floor. Remove the attached projection too. For projecting details on vertical faces, 87087 at (x,y,z) default yaw has a stud facing -Z: attach 98138 at (x,y+10,z-18,0,90). Stock check each.
{guidance}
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


def check_source(path, report):
    """The selected example must survive repairs, full rewrites and selection."""
    lock = path / "study-base.json"
    if not lock.is_file():
        return
    expected = json.loads(lock.read_text())
    actual = report.get("study_adaptation") or {}
    if any(actual.get(k) != v for k, v in expected.items()):
        raise ValueError(
            f"Start with the original editStudy call for {expected['source']}"
        )
    if not actual.get("retained_connections"):
        raise ValueError("Keep connected original assemblies and their mounts")


def open_source(design, items, name):
    from . import provider, targets
    from .render import render

    design.sys = instructions(name, design.o.prompt)
    if message := getattr(design, "assembly_guidance", ""):
        design.sys += "\nAdditional authorized study command. " + message
    from .paths import write_json

    write_json(
        design.path / "study-base.json",
        {"source": name, "ordered_sha256": base(name)[1]},
    )
    design.target = targets.edit_targets(design.target)
    write_json(design.path / "study-review.json", design.target)
    (design.path / "study-system.txt").write_text(design.sys)
    image = design.path / "study-source.png"
    render(base(name)[0], "angle", 720).save(image)
    items = [
        *items,
        provider.image_block(image, 640),
        provider.say(
            "This last image is the unmodified source. Transform the construction using the study commands, starting with editStudy and studyPlan. Preserve and adapt the closest existing assemblies first. Design new parts only where the target needs them. Other examples are reference only. Use the exact source and digest shown in the system. Request: "
            + design.o.prompt
        ),
    ]
    return items


def draft(design, items, name, retry=False):
    from . import adaptation

    return adaptation.fit(design, open_source(design, items, name), name, "study", retry)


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
