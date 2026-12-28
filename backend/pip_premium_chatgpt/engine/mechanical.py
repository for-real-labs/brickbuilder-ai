"""Rigid, measured poses for supplementary connectors. No generic overlap permission."""

import hashlib
import json
from collections import defaultdict
from functools import cache

import numpy as np

from . import backfill, ldraw, parts
from .paths import DATA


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


def extend_rod(host, color):
    """Step 145. The 7.5 LDU stem seats in the next 10 LDU bore."""
    if host.part != "37762":
        raise ValueError("Expected a 37762 segment")
    return ldraw.Instance(
        host.part, color, host.xyz + 32 * host.matrix[:, 1], host.matrix.copy(), host.section
    )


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


def connections(model, moving, issue):
    """Resolve each receiver once, including its clocking and insertion depth."""
    # Physical analysis indexes pitched stud sites at fractional precision.
    # Use the same integer buckets for every connector, then verify exact poses.
    buckets = defaultdict(list)
    for i, p in enumerate(model):
        buckets[p.part, tuple(np.rint(p.xyz).astype(int))].append(i)
    occupied = set()
    links = {}
    for i in sorted(moving):
        p = model[i]
        entry = registry()[p.part]
        frame = p.matrix @ np.reshape(entry["rotation"], (3, 3)).T
        origin = p.xyz - frame @ entry["offset"]
        candidates = buckets.get((entry["host"], tuple(np.rint(origin).astype(int))), ())
        matches = [
            j
            for j in candidates
            if np.max(abs(model[j].xyz - origin)) < 1e-6
            and np.max(abs(model[j].matrix - frame)) < 1e-7
        ]
        if p.part == "37762":
            # Either a registered bar or another segment, never both. Each
            # segment must itself have a host. Equal frames imply a strictly
            # increasing axial position, so a chain cannot support itself.
            start = p.xyz - 32 * p.matrix[:, 1]
            for j in buckets.get((p.part, tuple(np.rint(start).astype(int))), ()):
                if np.max(abs(model[j].xyz - start)) < 1e-6 and np.max(
                    abs(model[j].matrix - p.matrix)
                ) < 1e-7:
                    matches.append(j)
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
