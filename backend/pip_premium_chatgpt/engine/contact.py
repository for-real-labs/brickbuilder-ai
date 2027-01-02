"""Use the actual part surfaces to check fit and straight insertion paths."""

import ctypes as ct
import os
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np

from .ldraw import geometry
from .parts import APPROVED, MODULES, profile
from .paths import native_library

TOL = 0.005


@lru_cache(maxsize=1)
def _library():
    src = Path(__file__).with_suffix(".cpp")
    lib, needs_build = native_library(src)
    if needs_build:
        with tempfile.TemporaryDirectory(dir=lib.parent) as folder:
            temp = Path(folder) / lib.name
            subprocess.run(
                [
                    os.environ.get("CXX", "c++"),
                    "-std=c++17",
                    "-shared",
                    "-fPIC",
                    "-O3",
                    str(src),
                    "-o",
                    str(temp),
                ],
                check=True,
            )
            temp.replace(lib)
    return ct.CDLL(str(lib))


@lru_cache(maxsize=1)
def _checker():
    f = _library().check
    ptr = ct.c_void_p
    f.argtypes = [ptr, ct.c_int, ptr, ct.c_int, ptr, ct.c_int, ptr]
    f.restype = ct.c_int
    return f


def _seats(a, b, r, z):
    # Only a stud with a coincident, aligned socket is allowed. Never exempt
    # the whole pair just because they share at least one stud.
    from .backfill import supported
    from .mechanical import has_profile

    if any(
        part not in APPROVED and part not in MODULES and has_profile(part)
        for part in (a, b)
    ):
        # Non-mates of a fixed connector cannot use generic stud exemptions.
        return

    sa, sb = (
        profile(part) if part in APPROVED or part in MODULES else supported(part)
        for part in (a, b)
    )
    for reverse, (p, q, rot, pos) in enumerate(
        ((sa, sb, r, z), (sb, sa, r.T, -r.T @ z))
    ):
        if not len(q.sockets) or not len(p.studs):
            continue
        holes = q.sockets @ rot.T + pos
        for stud in p.studs:
            if np.max(abs(stud[3:] + rot[:, 1])) < 1e-5 and np.any(
                np.max(abs(holes - stud[:3]), axis=1) < 1e-4
            ):
                yield stud if not reverse else np.r_[r @ stud[:3] + z, r @ stud[3:]]


@lru_cache(maxsize=8192)
def _bounds(part):
    faces = geometry(part).faces
    return faces.min(1), faces.max(1)


@lru_cache(maxsize=120000)
def _test(a, b, pose, direction, seated_pose=None):
    r = np.frombuffer(pose)[:9].reshape(3, 3)
    z = np.frombuffer(pose)[9:]
    d = np.array(direction, dtype=float) if direction else np.zeros(3)
    lo = np.where(d > 1e-9, np.inf, 0)
    hi = np.where(d < -1e-9, np.inf, 0)
    # Cull triangles that cannot meet the other piece's entire envelope.
    ga, gb = geometry(a), geometry(b)
    offset = r @ ((gb.low + gb.high) / 2) + z
    ext = abs(r) @ ((gb.high - gb.low) / 2)
    amin, amax = _bounds(a)
    keep = ((amin <= offset + ext + hi + TOL) & (amax >= offset - ext - lo - TOL)).all(
        1
    )
    if not keep.any():
        return 0
    aa = np.ascontiguousarray(ga.faces[keep], dtype=float)
    offset = r.T @ ((ga.low + ga.high) / 2 - z)
    ext = abs(r.T) @ ((ga.high - ga.low) / 2)
    D = r.T @ d
    bmin, bmax = _bounds(b)
    keep = (
        (bmin <= offset + ext + np.where(D > 1e-9, np.inf, 0) + TOL)
        & (bmax >= offset - ext - np.where(D < -1e-9, np.inf, 0) - TOL)
    ).all(1)
    if not keep.any():
        return 0
    bb = np.ascontiguousarray(gb.faces[keep] @ r.T + z)
    f = _checker()

    def run(seats):
        return f(
            aa.ctypes.data,
            len(aa),
            bb.ctypes.data,
            len(bb),
            seats.ctypes.data,
            len(seats),
            d.ctypes.data if direction else None,
        )

    result = run(np.empty(0))
    if result and not direction:
        if seated_pose is not None:
            frame = np.frombuffer(seated_pose)
            r, z = frame[:9].reshape(3, 3), frame[9:]
        seats = np.array(list(_seats(a, b, r, z)), dtype=float)
        if len(seats):
            return run(seats)
    return result


def contact(a, b, direction=()):
    """Check two instances in the first one's frame. Reuse equivalent poses."""
    r = a.matrix.T
    pose = (
        np.concatenate(((r @ b.matrix).ravel(), r @ (b.xyz - a.xyz)))
        .round(7)
        .astype(float)
    )
    pose[pose == 0] = 0.0
    d = tuple((r @ direction).round(8)) if len(direction) else ()
    return _test(a.part, b.part, pose.tobytes(), d)


def envelopes(parts):
    a = np.array([p.matrix for p in parts])
    x = np.array([p.xyz for p in parts])
    low = np.array([geometry(p.part).low for p in parts], float)
    high = np.array([geometry(p.part).high for p in parts], float)
    mid = x + np.einsum("ijk,ik->ij", a, (high + low) / 2)
    ext = np.einsum("ijk,ik->ij", abs(a), (high - low) / 2)
    return mid - ext, mid + ext


def inspect(parts, joints, issue):
    lo, hi = envelopes(parts)
    checked = seated = 0
    axis = np.argmax(np.ptp(lo, axis=0))
    ids = lo[:, axis].argsort()
    ends = lo[ids, axis].searchsorted(hi[:, axis] - TOL)
    for k, i in enumerate(ids):
        candidates = ids[k + 1 : ends[i]]
        keep = ((lo[candidates] < hi[i] - TOL) & (hi[candidates] > lo[i] + TOL)).all(1)
        for j in candidates[keep]:
            x, y = sorted((int(i), int(j)))
            if (x, y) in joints:
                continue
            checked += 1
            state = contact(parts[x], parts[y])
            if state == 2:
                issue("surface_collision", x, y)
            elif state:
                seated += 1
    return {"pairs_checked": checked, "stud_fits": seated, "tolerance_ldu": TOL}


@lru_cache(maxsize=1)
def _joint_checker():
    f = _library().check_joint
    f.argtypes = [ct.c_void_p, ct.c_int, ct.c_void_p, ct.c_int, ct.c_void_p]
    f.restype = ct.c_int
    return f


def joint_crossing(host, child, cylinder):
    """Test all triangle crossings in the receiver frame during engagement."""
    a = np.ascontiguousarray(geometry(host.part).faces, dtype=float)
    b = np.ascontiguousarray(
        geometry(child.part).faces @ child.matrix.T + child.xyz, dtype=float
    )
    limits = np.ascontiguousarray(cylinder, dtype=float).reshape(3, 3)
    return _joint_checker()(
        a.ctypes.data, len(a), b.ctypes.data, len(b), limits.ctypes.data
    )
