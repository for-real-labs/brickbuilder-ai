"""Measured section interfaces and stock mechanisms for Premium adaptations."""

import re
from collections import defaultdict

import numpy as np

from . import backfill, export, ldraw, mechanical, parts
from .figure import BASIC

SECTION = "Custom assembly"


def wheel(x, y, z, side, size, rim):
    """Mount the existing road-wheel stack upright on a freestanding bearing post."""
    if side not in ("R", "L") or size not in (0, 48, 56):
        raise ValueError("Use R or L and size 0, 48 or 56")
    stack = parts.wheel(0, 0, 0, side, rim, section=SECTION, size=size)
    if stack[2].color != rim:
        raise ValueError("Unavailable rim color")
    height = 1 if size == 0 else 3
    pillar = [
        ldraw.Instance(
            "3004", 0, np.array([x, y - 24 * j, z], float), parts.rotation("R"), SECTION
        )
        for j in range(1, height + 1)
    ]
    for p in stack:
        p.xyz = p.xyz + [x, y - 24 * height, z - 10]
    return pillar + stack


def pair(kind, c, x, y, z, angle):
    if kind == "clip" and angle in parts.CLIP_ROTATIONS:
        n, d, leaf = "48336", "F", parts.clipped_leaf
    elif kind == "hinge" and angle in parts.TILT_ROTATIONS:
        n, d, leaf = "3937", "B" if angle > 0 else "F", parts.pivot_lid
    else:
        raise ValueError("Unknown mechanism or pitch")
    if c not in parts.colors(n) or c in (16, 24):
        raise ValueError("Unavailable mount color")
    host = ldraw.Instance(n, c, np.array([x, y, z], float), parts.rotation(d), SECTION)
    return [host, leaf(host, angle)]


def receiver(number):
    """Resolve a measured accessory to a stud-mounted root and optional connector."""
    catalog = mechanical.registry()
    entry = catalog.get(number)
    if (
        not number.isalnum()
        or not entry
        or number in parts.ROLLING
        or entry["kind"] in mechanical.LOOSE
    ):
        return None
    host = entry["host"]
    if host in parts.ROLLING:
        return None
    if host in parts.APPROVED:
        return host, None
    if host in catalog:
        mid = catalog[host]
        root = mid["host"]
        if (
            mid["kind"] not in mechanical.LOOSE
            and root not in parts.ROLLING
            and (root in parts.APPROVED or root in backfill.tested())
            and parts.colors(host)
        ):
            return root, host
    return None


def mount(n, c, h, x, y, z, yaw):
    chain = receiver(n)
    if not chain or yaw % 90:
        raise ValueError("Expected measured mechanical accessory and quarter turn")
    host, adapter = chain
    if (
        c in (16, 24)
        or h in (16, 24)
        or c not in parts.colors(n)
        or h not in parts.colors(host)
    ):
        raise ValueError("Unavailable accessory or host color")
    turn = parts.rotation({0: "B", 90: "L", 180: "F", 270: "R"}[yaw % 360])
    p = ldraw.Instance(host, h, np.array([x, y, z], float), turn, SECTION)
    stack = [p]
    if adapter:
        stack.append(
            mechanical.place(
                p,
                adapter,
                parts.match(
                    adapter, 71 if mechanical.registry()[n]["kind"] == "tire" else 0
                ),
            )
        )
    stack.append(mechanical.place(stack[-1], n, c))
    return stack


def choices(text):
    words = set(re.findall("[a-z]{3,}", text.lower())) - {
        "and",
        "the",
        "with",
        "for",
        "from",
        "top",
        "plate",
        "brick",
        "tile",
    }

    if words & {"wheel", "tire", "tyre", "wheels", "tires", "tyres"}:
        words.update(("wheel", "tyre", "tire"))

    def rank(s):
        terms = set(re.findall("[a-z]{3,}", s.lower()))
        return (
            len(terms & words),
            len(
                terms
                & {
                    "clip",
                    "bar",
                    "horn",
                    "claw",
                    "wing",
                    "tooth",
                    "wedge",
                    "curved",
                    "bracket",
                    "slope",
                    "hinge",
                    "bow",
                    "arch",
                    "blade",
                    "spike",
                    "stem",
                    "gear",
                    "rod",
                }
            ),
        )

    accessories = []
    for n, row in mechanical.registry().items():
        chain = receiver(n)
        if not chain or not parts.colors(n):
            continue
        title = export.title(n)
        fit_words = set(row["kind"].split("_")) & words
        if fit_words or any(rank(title)):
            host, adapter = chain
            link = f" and {adapter}" if adapter else ""
            accessories.append(
                (
                    (bool(fit_words), *rank(title)),
                    f"{n} {title} on {host}{link} via {row['kind']} colors {sorted(parts.colors(n))[:9]} host {sorted(parts.colors(host))[:6]}",
                )
            )
    from .figure_edits import inventory

    rows = inventory().splitlines()
    rows.sort(key=lambda s: (s.split()[0] not in BASIC, rank(s)), reverse=True)
    return (
        "\n".join(line for _, line in sorted(accessories, reverse=True)[:15])
        + "\nIndividual additions, specialized first. ID, shape, width x depth, Y limits, colors:\n"
        + "\n".join(rows)
    )


def interfaces(model, graph):
    """Show placement IDs, cut edges and real local axes before any edits."""
    groups = defaultdict(list)
    for i, p in enumerate(model):
        groups[p.section].append(i)
    lines = []
    for label, indices in sorted(groups.items(), key=lambda kv: len(kv[1])):
        ends = {i for i in indices if any(model[j].section != label for j in graph[i])}
        lines.append(f"{label!r} {len(indices)} pieces. {len(ends)} boundary pieces.")
        if len(model) > 260 and len(indices) > 110:
            continue
        for i in indices:
            p = model[i]
            if len(model) > 260 and len(indices) > 35 and i not in ends:
                continue
            links = [str(j + 1) for j in graph[i] if model[j].section != label]
            pos = ",".join(str(round(float(t), 1)).removesuffix(".0") for t in p.xyz)
            turn = next(
                (s for s in "BFLR" if np.allclose(p.matrix, parts.rotation(s))),
                "tilted",
            )
            lines.append(
                f"{i + 1} {p.part} {pos} {turn}"
                + (" joins " + ",".join(links) if links else "")
            )
    return "\n".join(lines)[:9600]


def compact_roots(model, graph):
    """Test a short replacement interface for projecting sections on plate beams."""
    from dataclasses import replace

    from . import physical

    labels = defaultdict(set)
    for i, p in enumerate(model):
        labels[p.section].add(i)
    trials = 0
    for label, ids in sorted(labels.items(), key=lambda kv: len(kv[1])):
        edge = sorted(i for i in ids if any(j not in ids for j in graph[i]))
        if not 1 <= len(edge) <= 4 or not all(
            model[i].part in parts.RECT["plate"] for i in edge
        ):
            continue
        # Estimate outward direction from the retained neighbors to the section.
        contacts = {j for i in edge for j in graph[i] if j not in ids}
        delta = np.mean([model[i].xyz for i in ids], axis=0) - np.mean(
            [model[j].xyz for j in contacts], axis=0
        )
        axis = int(np.argmax(abs(delta)))
        if axis == 1 or abs(delta[axis]) < 40:
            continue
        replacements = []
        rows = []
        shorter = False
        for i in edge:
            p = model[i]
            if (
                not np.allclose(p.matrix[:, 1], [0, 1, 0])
                or not np.allclose(p.matrix, p.matrix.round())
                or not np.allclose(p.xyz, p.xyz.round())
            ):
                break
            size = parts.profile(p.part)
            span = abs(p.matrix) @ (size.high - size.low)
            length = round(span[axis] / 20)
            # Share a compact footprint across courses while preserving the inner end.
            target = min(length, 4)
            desired = span.copy()
            desired[axis] = 20 * target
            q = next(
                (
                    n
                    for n in parts.RECT["plate"]
                    if n in parts.APPROVED
                    and np.allclose(
                        abs(p.matrix) @ (parts.profile(n).high - parts.profile(n).low),
                        desired,
                    )
                ),
                None,
            )
            if not q:
                break
            pos = p.xyz.copy()
            pos[axis] -= np.sign(delta[axis]) * 10 * (length - target)
            shorter |= target < length
            replacements.append(
                replace(p, part=q, color=parts.match(q, p.color), xyz=pos)
            )
            yaw = 90 if abs(p.matrix[0, 2]) > 0.5 else 0
            rows.append(f"{q} at {pos.astype(int).tolist()} yaw {yaw}")
        if len(replacements) != len(edge) or not shorter:
            continue
        trials += 1
        if trials > 3:
            break
        cut = [p for i, p in enumerate(model) if i not in ids] + replacements
        report = physical.analyze(cut)[0]
        if report["exportable"] and report["assembly"]["replay_verified"]:
            yield (
                f"{label}: for a shorter profile use studyPlan replace, then install these verified internal supports in suitable colors: "
                + ", ".join(rows)
                + ". Design a new outer contour from scratch on the exposed end. Do not restore the old extension."
            )


# Measured interfaces of the reviewed 31161 build. Never apply placement
# numbers to a different revision, even when the catalog name is unchanged.
DRAGON_FRAME = "9b0687b8f04db5333843166d4a22a3c7416a36762bc7fbe6549c6cf6dcf82fea"


def animal_interfaces(model, digest):
    if digest != DRAGON_FRAME:
        return ""

    def indices(section, numbers):
        return ",".join(
            str(i)
            for i, piece in enumerate(model, 1)
            if piece.section == section and piece.part in numbers
        )

    return f"""Start with the working animal assemblies. For a four-legged animal preserve the torso, shoulder beam and hip pins. Adapt the existing legs, including ankles. Change the coat with studyColor before changing geometry. For example, greens 2,10,28,288 can become brown 70 with fallback 484, belly 27 can become tan 19. Match the requested markings. Use new construction only for missing or incompatible anatomy.
Measured interfaces on this exact source, use only those relevant to the requested animal:
* Wingless: studyPlan wings replace removes both wings cleanly. Keep torso intact. Section tail includes load-bearing BACK plates. Keep that section, shorten only the tip. Removing 432 through 445 and 451,452 keeps the root and two segments. For a longer tail remove just 440 through 445. For smooth coats remove raised spikes {indices("tail", {"22388"})},{indices("neck", {"22388"})},{indices("legs", {"22388"})}.
* Paws: adapt legs. Remove claw tips AND bars {indices("legs", {"53451", "23443"})}. Replace each toe clip in {{{indices("legs", {"15712"})}}} via studyRemove(i) then studyLocal(i,"3070b",19,0,0,0) for a flat tan pad. Round tiles here cannot stand flat. Keep all ankle joints.
* Head: adapt face. Keep ball, socket and plate 286..288. For a different skull clear 289..307,675..679,686..711 ONLY. Use studyLocal(288,...) throughout the tilted head. In this frame forward is -Z, up -Y, studs at odd tens. A tested mounting surface uses 4032a at (0,-8,-20,180 yaw), 3020 at (0,8,-20,90 yaw), 3022 at (0,0,-40), 3023b at (0,-8,-50), then 3020 at (0,-16,-20,90 yaw). This leaves a 2x4 stud deck at y=-16, x=±10, z=-50,-30,-10,10. Shape the new head, ears, eyes and muzzle to the request. Keep the neck behind it clear. Check every new connection."""
