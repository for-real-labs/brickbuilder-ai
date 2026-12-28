"""Build the old mounting footprints with elements in the Standard supplier palette.

Template IDs name *input* envelopes only. Only the expanded, physically checked
elements can appear in a build, a saved study, a render or an inventory.
"""

from collections import defaultdict
from dataclasses import replace

import numpy as np

from .ldraw import IDENTITY, Instance

# The two rim diameters keep their original tires, shaft and clearance rules.
RIM_COMPAT = {"42716": "56145", "54087": "56145", "41896": "56908"}
MOLDS = {
    **RIM_COMPAT,
    "3023": "3023b",
    "6141": "4073",
    "4589": "59900",
    "4287b": "4287",
    "3660b": "3660",
    "60470b": "60470a",
    "32123b": "32123",
    "30055": "15332",
    "14769p0k": "14769p01",
    "14769p0p": "14769p0d",
    "15068pt2": "15068",
    "2431pt6": "2431",
    "4162pt3": "4162",
    "42918p02": "42918",
    "63864p02": "63864",
    "98138p09": "98138",
    "87079pt6": "87079",
    "98138p0y": "98138",
    "98138px6": "98138",
    "85861": "24866",
}
# First element for paint selection before the template is expanded.
MODULES = {
    "32952": "87087",
    "11211": "87087",
    "99207": "73825",
    "99781": "36841",
    "93606": "61678",
    "11477": "29119",
    "5906": "67810",
    "5848": "1871",
    "60474": "3031",
    "11833": "3023b",
    "6267": "60581",
    "65735": "60581",
    "3829c01": "2819",
    "80015": "3023b",
}
COMPONENTS = set(MODULES.values()) | {"29120"}


def _brackets(parts):
    """A two-row side bracket adds a 4 LDU lip. Move its face, including
    the other layers attached to that face, by the same amount."""
    from .parts import profile

    if not any(p.part == "32952" for p in parts):
        return {}, set()
    sockets, studs, posts = {}, {}, {}
    for i, p in enumerate(parts):
        shape = profile(MOLDS.get(p.part, p.part))
        m = p.matrix
        normal = tuple(-m[:, 1])
        for site in shape.sockets:
            sockets[tuple(p.xyz + m @ site), normal] = i
        for site in shape.studs:
            key = tuple(p.xyz + m @ site[:3]), tuple(m @ site[3:])
            if p.part == "32952" and site[5]:
                posts[key] = (i, site[1])
            else:
                studs[key] = i
    edges = defaultdict(set)
    for key, i in studs.items():
        if (j := sockets.get(key)) is not None:
            edges[i].add(j)
            edges[j].add(i)
    roots = defaultdict(set)
    lower, upper = set(), set()
    offsets = {}
    for key, (i, y) in posts.items():
        if (j := sockets.get(key)) is not None:
            roots[i].add(j)
            roots[j].add(i)
            offsets[i] = 4 * np.array(key[1])
            (lower if y == 30 else upper).add((i, j))
    shifted = {}
    brackets = set()
    # A short shared backing plate can use one stud. Separate rows and long
    # fascia plates carrying lamps and trim need both studs on the bracket.
    long_faces = {
        (i, j)
        for i, j in lower & upper
        if max(profile(parts[j].part).width, profile(parts[j].part).depth) >= 8
    }
    for i, _ in sorted((lower - upper) | long_faces):
        if i in brackets:
            continue
        seen = set()
        queue = [i]
        while queue:
            k = queue.pop()
            if k in seen:
                continue
            seen.add(k)
            queue.extend(roots[k])
            if k not in offsets:
                queue.extend(edges[k])
        group = seen & offsets.keys()
        if any(not np.array_equal(offsets[j], offsets[i]) for j in group):
            continue
        brackets.update(group)
        shifted.update({j: offsets[i] for j in seen - group})
    return shifted, brackets


def expand(p, bracket=False):
    from .parts import match, rotation

    n = p.part

    def at(number, x=0, y=0, z=0, turn=IDENTITY):
        return Instance(
            number, match(number, p.color), p.xyz + p.matrix @ [x, y, z], p.matrix @ turn, p.section
        )

    if n == "85861":
        return [at("24866", turn=rotation("F"))]
    if n in MOLDS:
        return [at(MOLDS[n])]
    if n == "32952":
        if bracket:
            return [at("73825", 0, 32), at("3005", 0, 8), at("3024")]
        return [at("87087"), at("3024", 0, 24), at("3024", 0, 32)]
    if n in {"99207", "99781", "11211", "93606"}:
        return [at(MODULES[n], x) for x in (-10, 10)]
    if n == "11477":
        # Hand the cut toward the outside of a pair.
        return [at("29119" if p.xyz @ p.matrix[:, 0] >= 0 else "29120")]
    if n == "5906":
        return [at("67810", 0, 8)]
    if n == "5848":
        return [at("1871", 0, -8)]
    if n == "60474":
        return [at("3031")]
    if n == "11833":
        return [at("3023b", 0, 0, z) for z in (-30, 30)] + [
            at("3023b", x, 0, 0, rotation("R")) for x in (-30, 30)
        ]
    if n == "6267":
        return [at("60581", x, 24, -10) for x in (-80, 0, 80)] + [
            at("3001", x) for x in (-80, 0, 80)
        ]
    if n == "65735":
        return (
            [at("60581", x, 24) for x in (-40, 40)]
            + [at("3005", x, y) for x in (-90, 90) for y in (24, 48, 72)]
            + [at("3009", -40), at("3010", 60)]
        )
    if n == "3829c01":
        return [at("15573"), at("2819", 0, -24)]
    if n == "80015":
        return [at("3023b", 0, 0, -70), at("3023b", 70, 0, 0, rotation("R"))]
    color = match(n, p.color)
    return [p] if p.color == color else [at(n)]


def _cross_ties(parts, brackets):
    """Tie adjacent brackets into the chassis with a single brick and plate pair.

    Keep each bracket and its source command. Shared trim stays within the
    same section, paint and orientation as the two one-stud supports.
    """

    def key(p, xyz):
        return (tuple(xyz), tuple(p.matrix.flat), p.color, p.section)

    remaining = {key(parts[i], parts[i].xyz): i for i in brackets}
    ties = {}
    for i in sorted(brackets):
        a = parts[i]
        if remaining.pop(key(a, a.xyz), None) is None:
            continue
        for sign in (1, -1):
            j = remaining.pop(key(a, a.xyz + sign * 20 * a.matrix[:, 0]), None)
            if j is not None:
                ties[i] = ("3004", sign * 10, 8)
                ties[j] = ("3023b", -sign * 10, 0)
                break
    return ties


def assemble(parts, sources):
    from .parts import match

    elements, commands = [], []
    shifted, brackets = _brackets(parts)
    ties = _cross_ties(parts, brackets)
    for i, (p, source) in enumerate(zip(parts, sources, strict=True)):
        if i in shifted:
            p = replace(p, xyz=p.xyz + shifted[i])
        group = expand(p, i in brackets)
        if i in ties:
            number, x, y = ties[i]
            group[1:] = [
                Instance(
                    number,
                    match(number, p.color),
                    p.xyz + p.matrix @ [x, y, 0],
                    p.matrix,
                    p.section,
                )
            ]
        for element in group:
            elements.append(element)
            commands.append(source)
    return elements, commands
