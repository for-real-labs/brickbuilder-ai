"""Measured vertical inserts for 35480, as used in Water's Edge steps 38–40."""

from collections import defaultdict

import numpy as np

from . import mechanical, parts
from .ldraw import Instance

MESHES = {
    "35480": "a9ded96518b8f150487ae3950c472205f9e4e9ba305c003df93b77bdff16ab54",
    "93551": "221cbc319fd7a151582e95eb8aaed9121ebd0e31ea7036f74b860db3bfa48ec8",
    "93552": "f7465cf61ef649bb27b7904a9b1a22c86c77cc237dbfd5f77e0b2604ce7f8ec0",
    "87994": "5eb9a346aa87633864841402837b6d0df45344bf025e4bd597a99f809b928758",
    "37762": "0cf0706c30ba6c004b6885930ff4533a1058001c871b173cf495fd1f3baafead",
}
# Host, offset from the host origin, local rotation. The palette notch
# points at the neighboring stem. Each hollow stud has its own occupancy.
C = 0.5**0.5
FITS = {
    "93551": ("35480", (10, 4, 0), np.array([[C, 0, C], [0, 1, 0], [-C, 0, C]])),
    "93552": ("35480", (-10, 4, 0), np.eye(3)),
    "87994": ("35480", (10, -56, 0), np.eye(3)),
    "37762": ("87994", (0, -22, 0), np.diag([-1, -1, 1])),
}


def place(host, number, color):
    parent, offset, rotation = FITS[number]
    if host.part != parent:
        raise ValueError("Incorrect insert host")
    return Instance(
        number,
        color,
        host.xyz + host.matrix @ offset,
        host.matrix @ rotation,
        host.section,
    )


def joints(model, issue):
    """Match both positions and frames. A loose bar cannot support a candle."""
    hosts = defaultdict(list)
    for i, p in enumerate(model):
        if p.part in ("35480", "87994"):
            hosts[p.part, tuple(np.rint(p.xyz))].append(i)
    result = {}
    occupied = set()
    # Standalone palettes in steps 38–40 also sit straight or turned 90°.
    # Keep the same seat and normal. The surface check still tests its rim.
    parent, offset, rotation = FITS["93551"]
    turned = ("93551", (parent, offset, parts.rotation("L") @ rotation))
    straight = ("93551", (parent, offset, np.eye(3)))
    for number, (parent, offset, rotation) in (*FITS.items(), turned, straight):
        for i, p in enumerate(model):
            if p.part != number:
                continue
            frame = p.matrix @ rotation.T
            center = p.xyz - frame @ offset
            for j in hosts.get((parent, tuple(np.rint(center))), ()):
                host = model[j]
                if parent == "87994" and j not in result:
                    continue
                if not any(
                    np.max(abs(host.matrix - parts.rotation(f))) < 1e-7 for f in "FBLR"
                ):
                    continue
                if (
                    np.max(abs(host.xyz - center)) >= 1e-6
                    or np.max(abs(host.matrix - frame)) >= 1e-7
                ):
                    continue
                if any(
                    mechanical.mesh_digest(n) != MESHES[n] for n in (number, parent)
                ):
                    raise ValueError("Changed insert geometry")
                site = (j, offset[0])
                if site in occupied or i in result:
                    issue("occupied_connector", j, i)
                    continue
                occupied.add(site)
                result[i] = j
    return result


def kind(host):
    return "hollow_stud" if host == "35480" else "bar_socket"
