"""Rigid, measured poses for supplementary connectors. No generic overlap permission."""

import hashlib
import json
from functools import cache

import numpy as np

from . import backfill, ldraw, parts
from .paths import DATA

LOOSE = frozenset({"display_seat", "tabletop", "tab_seat"})


@cache
def registry():
    return json.loads((DATA / "mechanical_fits.json").read_text())


@cache
def mesh_digest(number):
    mesh = ldraw.geometry(number)
    return backfill.signature(mesh, backfill.measurements().get(number, {"socket_candidates": []}))


def signature(number, entry):
    """Pin the exact pose, withdrawal direction and both meshes to the replayed case."""
    pose = {key: entry[key] for key in ("kind", "host", "offset", "rotation", "pull")}
    payload = mesh_digest(number) + mesh_digest(entry["host"]) + json.dumps(pose, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


@cache
def profile(number):
    entry = registry()[number]
    mesh = ldraw.geometry(number)
    if signature(number, entry) != entry["signature"]:
        raise ValueError("Mechanical geometry changed for " + number)
    # No underside or incidental stud attachments. Only the measured frame below.
    low, high = mesh.low.astype(float), mesh.high.astype(float)
    w, h, d = np.ceil((high - low) / [20, 8, 20]).astype(int)
    return parts.Profile(low, high, np.empty((0, 3)), np.empty((0, 6)), w, d, h)


def place(host, number, color):
    entry = registry()[number]
    if host.part != entry["host"]:
        raise ValueError("Incorrect mechanical host")
    return ldraw.Instance(
        number,
        color,
        host.xyz + host.matrix @ entry["offset"],
        host.matrix @ np.reshape(entry["rotation"], (3, 3)),
        host.section,
    )


def connections(model, moving, ids, issue):
    """Resolve each receiver once, including its clocking and insertion depth."""
    occupied = set()
    links = {}
    for i in sorted(moving):
        p = model[i]
        entry = registry()[p.part]
        frame = p.matrix @ np.reshape(entry["rotation"], (3, 3)).T
        if entry["kind"] in LOOSE and not np.allclose(
            frame @ entry["pull"], [0, -1, 0], atol=1e-7, rtol=0
        ):
            issue("tilted_display_seat", i)
            continue
        origin = p.xyz - frame @ entry["offset"]
        candidates = ids.get((entry["host"], tuple(np.rint(origin).astype(int))), ())
        matches = [
            j
            for j in candidates
            if np.max(abs(model[j].xyz - origin)) < 1e-6
            and np.max(abs(model[j].matrix - frame)) < 1e-7
        ]
        if len(matches) != 1:
            issue("unseated_" + entry["kind"], i)
            continue
        j = matches[0]
        if j in occupied:
            issue("occupied_connector", i, j)
            continue
        occupied.add(j)
        links[j, i] = tuple(frame @ entry["pull"])
    return links
