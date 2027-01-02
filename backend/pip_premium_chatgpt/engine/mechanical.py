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
    if number == "6039":
        return parts.Profile(
            np.array([-20, 0, -20]), mesh.high,
            np.array([[x, 40, z] for x in (-10, 10) for z in (-10, 10)]),
            mesh.studs, 2, 2, 5,
        )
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


SHORT_FLAG = {
    "kind": "bar_socket",
    "host": "87994",
    "offset": [0, 60, 0],
    "rotation": [1, 0, 0, 0, -1, 0, 0, 0, -1],
    "pull": [0, 1, 0],
    "signature": "6980de3818f5faa58cc384cd52d098dae378e74203163761d1765537c8b440f3",
}


def mount_entry(host, number):
    if (host, number) == ("87994", "80326"):
        return SHORT_FLAG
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
    for i in moving:
        flag = model[i]
        if flag.part != "80326":
            continue
        origin = flag.xyz + 60 * flag.matrix[:, 1]
        for j in buckets.get(("87994", tuple(np.rint(origin).astype(int))), ()):
            if np.array_equal(model[j].matrix[:, 1], [0, -1, 0]):
                alternate[i] = SHORT_FLAG
                break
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


def door_inserts(model):
    """Closed leaves with both pins centered in a 60596 frame."""
    frames = {}
    for i, frame in enumerate(model):
        if frame.part != "60596" or not np.array_equal(frame.matrix[:, 1], [0, 1, 0]):
            continue
        for side in (-1, 1):
            pos = frame.xyz + frame.matrix @ [side * 32, 0, 5]
            rot = frame.matrix @ np.diag([-side, 1, -side])
            frames[tuple(pos), tuple(rot.flat)] = i
    result = {
        j: frames[key]
        for j, leaf in enumerate(model)
        if leaf.part in {"60621", "60623"}
        and (key := (tuple(leaf.xyz), tuple(leaf.matrix.flat))) in frames
    }


    # The small shutter holder accepts a left or right castle door.
    holders = {}
    for i, p in enumerate(model):
        if p.part == "3581" and np.array_equal(p.matrix[:, 1], [0, 1, 0]):
            for turn in ("L", "R"):
                rot = p.matrix @ parts.rotation(turn)
                holders[tuple(p.xyz + p.matrix @ [0, 0, -12]), tuple(rot.flat)] = i
    for j, leaf in enumerate(model):
        if leaf.part != "6105":
            continue
        host = holders.get((tuple(leaf.xyz), tuple(leaf.matrix.flat)))
        if host is not None:
            if mesh_digest("3581") != "c0fa09ae98e3af6680c3601f9e210e4563a67cf1a78adb37980f24d823349837":
                raise ValueError("Changed shutter holder geometry")
            result[j] = host
    return result


def hinged_wedges(model):
    """The recessed sockets at the thick end of 48933 sit 8 LDU below its top."""
    lids = {
        tuple(np.round(p.xyz, 4)): p
        for p in model if p.part == "3938"
    }
    result = set()
    for i, p in enumerate(model):
        if p.part != "48933":
            continue
        seat = p.xyz + 8 * p.matrix[:, 1]
        lid = lids.get(tuple(np.round(seat, 4)))
        if lid is not None and np.allclose(lid.matrix, p.matrix, atol=1e-7, rtol=0) and np.max(abs(lid.xyz - seat)) < 1e-5:
            if mesh_digest(p.part) != "06daa800369ac38ad6f2f7cd82a4af779555d25b3e49f5b53631564fceb991ea":
                raise ValueError("Changed wedge geometry")
            result.add(i)
    return result


def diagonal_windows(model):
    """A single stud centers in the open channel under the rounded frame."""
    posts = {
        tuple(p.xyz): i
        for i, p in enumerate(model)
        if p.part in {"3024", "87087", "3005"} and np.array_equal(p.matrix[:, 1], [0, 1, 0])
    }
    result = {}
    for i, p in enumerate(model):
        if p.part != "30044" or not np.array_equal(p.matrix[:, 1], [0, 1, 0]):
            continue
        if abs(abs(p.matrix[0, 0]) - 2**-0.5) > 1e-7:
            continue
        seat = p.xyz + [0, 64, 0]
        host = posts.get(tuple(seat))
        if host is not None:
            result[i] = host
    return result
