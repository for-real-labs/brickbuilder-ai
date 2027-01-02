"""Rigid, measured poses for supplementary connectors. No generic overlap permission."""

import hashlib
import json
from collections import defaultdict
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
    return backfill.signature(
        mesh, backfill.measurements().get(number, {"socket_candidates": []})
    )


def signature(number, entry):
    """Pin the exact pose, withdrawal direction and both meshes to the replayed case."""
    pose = {key: entry[key] for key in ("kind", "host", "offset", "rotation", "pull")}
    payload = (
        mesh_digest(number)
        + mesh_digest(entry["host"])
        + json.dumps(pose, sort_keys=True)
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def has_profile(number):
    return number in registry()


@cache
def profile(number):
    entry = registry()[number]
    mesh = ldraw.geometry(number)
    # A library update can retessellate an existing part. Only accept exact
    # mesh-and-pose signatures that have passed the mechanical replay suite.
    if signature(number, entry) not in (entry["signature"], *entry.get("additional_signatures", ())):
        raise ValueError("Mechanical geometry changed for " + number)
    if number == "32529":
        # The axle carries the joiner. Its two exposed studs carry the beam.
        low = mesh.low.astype(float)
        low[1] = 0
        return parts.Profile(low, mesh.high, np.empty((0, 3)), mesh.studs, 2, 1, 5)
    if number == "18838":
        # The two ends of the raised arch have measured sockets. The
        # lower four studs carry the stepped courses beside the crown.
        sockets = np.rint(backfill.measurements()[number]["socket_candidates"])
        return parts.Profile(
            np.array([-120, 0, -10]), np.array([120, 72, 10]),
            sockets, mesh.studs, 12, 1, 9,
        )
    # No underside or incidental stud attachments. Only the measured frame below.
    low, high = mesh.low.astype(float), mesh.high.astype(float)
    w, h, d = np.ceil((high - low) / [20, 8, 20]).astype(int)
    return parts.Profile(low, high, np.empty((0, 3)), np.empty((0, 6)), w, d, h)


def extend_rod(host, color):
    """Step 145. The 7.5 LDU stem seats in the next 10 LDU bore."""
    if host.part != "37762":
        raise ValueError("Expected a 37762 segment")
    return ldraw.Instance(
        host.part,
        color,
        host.xyz + 32 * host.matrix[:, 1],
        host.matrix.copy(),
        host.section,
    )


def mount_entry(host, number):
    if (host, number) == ("41682", "14704"):
        return BRACKET_SOCKET
    if (host, number) == ("14704", "2736"):
        return AXLE_BALL
    return registry()[number]


def place(host, number, color):
    entry = mount_entry(host.part, number)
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
    alternate = bracket_mounts(model, moving, buckets)
    occupied = set()
    links = {}
    for i in sorted(moving):
        p = model[i]
        entry = alternate.get(i) or registry()[p.part]
        if i in alternate and signature(p.part, entry) != entry["signature"]:
            raise ValueError("Mechanical geometry changed for " + p.part)
        frame = p.matrix @ np.reshape(entry["rotation"], (3, 3)).T
        if entry["kind"] in LOOSE and not np.allclose(
            frame @ entry["pull"], [0, -1, 0], atol=1e-7, rtol=0
        ):
            issue("tilted_display_seat", i)
            continue
        origin = p.xyz - frame @ entry["offset"]
        candidates = buckets.get(
            (entry["host"], tuple(np.rint(origin).astype(int))), ()
        )
        matches = [
            j
            for j in candidates
            if np.max(abs(model[j].xyz - origin)) < 1e-6
            and np.max(abs(model[j].matrix - frame)) < 1e-7
        ]
        if entry["kind"] == "ball" and p.part == "2736":
            matches = [j for j in matches if alternate.get(j) is BRACKET_SOCKET]
        if p.part == "37762":
            # Either a registered bar or another segment, never both. Each
            # segment must itself have a host. Equal frames imply a strictly
            # increasing axial position, so a chain cannot support itself.
            start = p.xyz - 32 * p.matrix[:, 1]
            for j in buckets.get((p.part, tuple(np.rint(start).astype(int))), ()):
                if (
                    np.max(abs(model[j].xyz - start)) < 1e-6
                    and np.max(abs(model[j].matrix - p.matrix)) < 1e-7
                ):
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


# Water's Edge 72 and 77. The bracket's two side studs carry the socket.
# Local socket center (0,4,-20) meets the axle ball center (-12,0,0).
BRACKET_SOCKET = {
    "signature": "a6e8c2d0c9a5f284a0be9f03172aed45389652bd9d911f573b2c0d539dd10b97",
    "host": "41682",
    "kind": "stud_socket",
    "rotation": [-1, 0, 0, 0, 0, 1, 0, 1, 0],
    "offset": [0, -10, -12],
    "pull": [0, 0, -1],
}
AXLE_BALL = {
    "signature": "c8b6754f641a8aebff6034cffaf84ae38daa0a8ac5cf5d942f45d4b3e38a993f",
    "host": "14704",
    "kind": "ball",
    "rotation": [0, -1, 0, 0, 0, 1, -1, 0, 0],
    "offset": [0, 4, -32],
    "pull": [0, 0, -1],
}


# Step 120. The axle follows the torso about socket X.
# The sphere keeps its center, so offset = [0, 4, -20] + 12 * rotation[:, 0].
# Release through the socket opening, independent of the axle direction.
TILTED_AXLE_BALL = {
    **AXLE_BALL,
    "signature": "fac0aa3e52db39593abd13ae7892b3f2c88f3a604de3bc0134365fa2c25d0e44",
    "rotation": [
        0, -1, 0,
        -0.190808995377, 0, 0.981627183448,
        -0.981627183448, 0, -0.190808995377,
    ],
    "offset": [0, 1.710292055476, -31.779526201376],
}


SEATED_AXLE_BALL = {
    **AXLE_BALL,
    "signature": "9bdb0c582e870815f356cc7b881d3fbd262a03a99d7bd7da3e0be7e465980c32",
    "rotation": [
        0, -1, 0,
        -0.258819045103, 0, 0.965925826289,
        -0.965925826289, 0, -0.258819045103,
    ],
    "offset": [0, 0.89417145877, -31.591109915469],
}


# The rear-facing bracket reverses the lean in the socket's frame.
REVERSED_AXLE_BALL = {
    **AXLE_BALL,
    "signature": "db056f3f938a8f58fa48de9ed6bcc10cfa0b99ef975cb41468df5e99173cbaa6",
    "rotation": [
        0, -1, 0,
        0.258819045103, 0, 0.965925826289,
        -0.965925826289, 0, 0.258819045103,
    ],
    "offset": [0, 7.10582854123, -31.591109915469],
}


def _axle_mount(matrix):
    """Match only the measured 11° and ±15° tilts in an axial socket frame."""
    for entry in (TILTED_AXLE_BALL, SEATED_AXLE_BALL, REVERSED_AXLE_BALL):
        socket = matrix @ np.reshape(entry["rotation"], (3, 3)).T
        if np.max(abs(socket - socket.round())) < 1e-7:
            return entry
    return AXLE_BALL


def tilted_axle(matrix):
    """Only a candidate frame. Connections still requires the mounted socket."""
    return _axle_mount(matrix) is not AXLE_BALL


def bracket_mounts(model, moving, buckets):
    """Select the alternate socket only on its measured bracket, in either input order."""
    mounts = {}
    for i in moving:
        p = model[i]
        if p.part in ("2736", "14704"):
            # 2736 can also enter a 32064a axle bore. Only select the
            # ball pose if the corresponding socket is actually present.
            entry = _axle_mount(p.matrix) if p.part == "2736" else BRACKET_SOCKET
            frame = p.matrix @ np.reshape(entry["rotation"], (3, 3)).T
            origin = p.xyz - frame @ entry["offset"]
            for j in buckets.get((entry["host"], tuple(np.rint(origin).astype(int))), ()):
                if (
                    np.max(abs(model[j].xyz - origin)) < 1e-6
                    and np.max(abs(model[j].matrix - frame)) < 1e-7
                ):
                    mounts[i] = entry
                    break
    return mounts


def sleeve_pins(model):
    """A horizontal 3L bar through three 4081b eyes on stud centers."""
    eyes = {}
    for i, p in enumerate(model):
        if p.part == "4081b" and np.array_equal(p.matrix[:, 1], [0, 1, 0]):
            center = p.xyz + p.matrix @ [0, 2, -20]
            eyes[tuple(center)] = i
    pins = {}
    for i, p in enumerate(model):
        if p.part != "87994" or not eyes:
            continue
        axis = p.matrix[:, 1]
        if axis[1] or np.max(abs(axis)) != 1:
            continue
        seats = [eyes.get(tuple(p.xyz + distance * axis)) for distance in (10, 30, 50)]
        if all(j is not None and abs(model[j].matrix[:, 0] @ axis) == 1 for j in seats):
            pins[i] = seats
    return pins


def sleeve_profile():
    # profile() checks the signed mesh. Only expose the upright stud and
    # underside of the plate, never the occupied horizontal bore.
    spec = profile("4081b")
    return parts.Profile(spec.low, spec.high, np.array([[0, 8, 0]]),
                         np.array([[0, 0, 0, 0, -1, 0]]), 1, 2, 2)
