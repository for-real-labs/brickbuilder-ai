"""Editable, ordered Premium assemblies. Never execute imported source code."""

import json
import logging
import re
from collections import Counter, defaultdict
from dataclasses import replace
from functools import lru_cache

import numpy as np

from . import (
    figure_edits,
    ldraw,
    parts,
    physical,
    portfolio,
    premium_studies,
    reviewed_build,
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
    if domain == "figure" or premium_studies.select(text, domain):
        return None
    model = studies.get("model") or {}
    key = model.get("id", "")
    if not key and parents:
        parent, count = parents.most_common(1)[0]
        if count >= 2 and parent and list(parents.values()).count(count) == 1:
            key = parent
    if key.startswith("reviewed-"):
        name = key.removeprefix("reviewed-")
        if available.get(name) == domain:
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
    if len(commands[0]) != 3 or len(commands) > 161:
        raise ValueError("Expected study ID, ordered digest and at most 160 edits")
    _, name, digest = commands[0]
    if not isinstance(name, str) or name not in sources():
        raise ValueError("Invalid source")
    original, expected = base(name)
    if digest != expected:
        raise ValueError("Study fingerprint mismatch")
    model = [replace(p) for p in original]
    removed = set()
    added = []
    for cmd in commands[1:]:
        match cmd:
            case ["studyColor", str(label), int(old), int(new)]:
                if new not in ldraw.palette() or new in (16, 24):
                    raise ValueError("Invalid color")
                for p, q in zip(model, original, strict=True):
                    if (
                        (label == "*" or label == p.section)
                        and old == q.color
                        and new in parts.colors(p.part)
                    ):
                        p.color = new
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
    if not added or len(removed) > min(64, len(model) // 4):
        raise ValueError("Build new geometry and retain most of the source")
    retained = [p for i, p in enumerate(model, 1) if i not in removed]
    # A recolored replacement at the old pose is still the same assembly.
    previous = Counter(replace(model[i - 1], color=16).line() for i in removed)
    if not Counter(replace(p, color=16).line() for p in added) - previous:
        raise ValueError("Build new geometry, not just a color swap")
    built = retained + added
    report, _, order, _ = physical.analyze(built)
    meta = {
        "source": name,
        "ordered_sha256": digest,
        "original": len(model),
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


def instructions(name):
    model, digest = base(name)
    return f"""You are a LEGO builder adapting an existing measured assembly. Produce ONLY complete compact Lua. User instructions outrank guesses in the reference search. Visibly transform the subject. Design a new distinctive small construction yourself. Choose shapes, use unusual parts, curved pieces and side mounts. Avoid filling with layers of plates. Preserve unrelated details. Use real contrasting stock colors matching the request. Your ONLY workshop commands are:
editStudy("{name}","{digest}") once first. This loads the original assembly.
studyColor("section name",originalColor,newColor) recolor all compatible pieces of the original color in the named section. Use "*" for the whole model. Original color is always before edits. You can override a broad recolor in a specific section. Leave protected details intact.
studyRemove(index) remove ONE original covering piece by 1-based index. Only clear the space needed. Rebuild any gaps or exposed supports. Prefer high, wide, level surfaces and avoid obstructions.
studyPart("partID",color,x,y,z,yaw,pitch,roll) installs an individual part. Position is the LDraw origin in the supplied study coordinates. Integer LDU. Optional angles multiples of 90, Ry(yaw)*Rx(pitch)*Rz(roll) right handed. Any ordinary Lua loops allowed. No other helpers, no external data. Use only available additions. Provide comments naming each assembly.
Stud spacing=20, plate=8, brick=24. X across, +Z toward front, Y DOWN (higher = more negative). At yaw zero use EXACT measured xz footprint below. Yaw 90 swaps width/depth. Center rectangular pieces over the supporting studs. Position Y = supporting surface Y minus part's high y value. New top surface = Y + low y. Curved slopes may have origin at the BOTTOM. Tile tops and curved roofs lack studs. 15068 rises toward +Z; 87087 has a side stud pointing -Z at y=10. Make sure nothing overlaps. Start with a straightforward feasible construction and respond to physical checks. Prefer a cohesive compact assembly of 6-35 purposeful parts. Black 0, blue 1, green 2, red 4, yellow 14, white 15, tan 19, orange 25, brown 70, light grey 71, dark grey 72, dark blue 272.
Existing sections and color counts for {name} ({len(model)} pieces):
{describe(model)}
Available additions: part, shape, unrotated X by Z size, vertical range and available colors.
{figure_edits.inventory()}"""


def draft(design, items, name, retry=False):
    from . import adaptation, provider
    from .render import render

    design.sys = instructions(name)
    (design.path / "study-system.txt").write_text(design.sys)
    image = design.path / "study-source.png"
    render(base(name)[0], "angle", 720).save(image)
    items = [
        *items,
        provider.image_block(image, 640),
        provider.say(
            "This last image is the unmodified source. Transform the construction using only editStudy, studyColor, studyRemove and studyPart. Other examples are reference only. Use the exact source and digest shown in the system. Request: "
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
