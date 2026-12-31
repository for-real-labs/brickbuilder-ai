"""Reuse a detailed hinged assembly from a verified revision in this job only."""

import json
from dataclasses import replace

import networkx as nx
import numpy as np
from PIL import Image, ImageOps

from pip_premium_chatgpt.engine.render import render

from .fit import verify
from .outline import mask
from .surfaces import crossings
from .workshop import instances


def mounts(parts, pairs):
    graph = nx.Graph(pairs)
    by_section = {}
    for i, p in enumerate(parts):
        if p.part == "3937" and p.matrix[1, 1] > 0.999:
            by_section.setdefault(p.section, []).append(i)
    for name, feet in by_section.items():
        if len(feet) != 2:
            continue
        feet.sort(key=lambda i: parts[i].xyz[2])
        a, b = feet
        if not np.allclose(parts[b].xyz - parts[a].xyz, [0, 0, 40]):
            continue
        tops = {j for i in feet for j in graph[i] if parts[j].part == "3938"}
        if len(tops) != 2:
            continue
        mobile = nx.node_connected_component(
            nx.restricted_view(graph, feet, []), min(tops)
        )
        if tops <= mobile and 12 <= len(mobile) <= 200 and len(mobile) < len(parts) / 2:
            yield name, feet, mobile


def swaps(parts, pairs, other, links):
    donors = {name: (feet, group) for name, feet, group in mounts(other, links)}
    for name, feet, group in mounts(parts, pairs):
        if name not in donors:
            continue
        seats, donor = donors[name]
        if len({other[i].section for i in donor}) <= len(
            {parts[i].section for i in group}
        ):
            continue
        if any(
            not np.allclose(parts[a].matrix, other[b].matrix)
            for a, b in zip(feet, seats)
        ):
            continue
        anchor = parts[feet[0]]
        delta = anchor.xyz - other[seats[0]].xyz
        fixed = [p for i, p in enumerate(parts) if i not in group and i not in feet]
        mobile = [parts[i] for i in feet] + [
            replace(other[i], xyz=other[i].xyz + delta) for i in sorted(donor)
        ]
        yield fixed, mobile, name


def position(fixed, mobile, target):
    # Test short overhangs with two interlocking support levels spanning both hinge feet.
    def score(items):
        outline = mask(render(items, (180, 12), size=512, bg=None, aa=1))
        if outline is None:
            return 0
        return float((outline & target).sum() / (outline | target).sum())

    best = score(fixed + mobile)
    choice = fixed + mobile, 0
    anchor = mobile[0]
    for dx in (-60, -40, -20, 20, 40, 60):
        deck = [
            replace(
                anchor,
                part="3031",
                section="hinge_support",
                xyz=anchor.xyz + [dx - np.sign(dx) * 10, y, 20],
            )
            for y in (16, 8)
        ]
        moved = deck + [replace(p, xyz=p.xyz + [dx, -16, 0]) for p in mobile]
        quality = score(fixed + moved)
        if (
            quality > best
            and next(crossings(moved + fixed, set(range(len(moved)))), None) is None
        ):
            best = quality
            choice = fixed + moved, dx
    return choice


def read(workshop, folder):
    script = folder / ("seated.py" if (folder / "seated.py").is_file() else "build.py")
    if not script.is_file() or not (folder / "parts.json").is_file():
        return
    stock = json.loads((folder / "parts.json").read_text())
    if stock["counts"].get("3937", 0) < 2:
        return
    result = workshop.runner.run(script.read_text())
    if result.build and not result.error:
        return instances(result.build), stock["joints"]


def candidate(workshop, source, dest, photo, revisions):
    if not revisions or not (current := read(workshop, source)):
        return
    with Image.open(photo) as image:
        target = mask(ImageOps.exif_transpose(image))
    if target is None:
        return
    for folder in revisions:
        donor = read(workshop, folder)
        if not donor:
            continue
        for fixed, mobile, name in swaps(*current, *donor):
            trial, dx = position(fixed, mobile, target)
            if verify(
                workshop,
                dest,
                trial,
                {"revision": folder.name, "section": name, "shift": dx},
            ):
                return dest
            return
