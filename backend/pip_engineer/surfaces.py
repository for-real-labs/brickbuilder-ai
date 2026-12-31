"""Reject transverse surface crossings, including tilted attachments to studded parts."""

import ctypes as ct
import os
import subprocess
from functools import lru_cache

import numpy as np

from pip_premium_chatgpt.engine.ldraw import geometry
from pip_premium_chatgpt.engine.paths import ROOT, native_library


@lru_cache(maxsize=1)
def _checker():
    src = ROOT / "engine" / "crossing.cpp"
    lib, needs_build = native_library(src)
    if needs_build:
        temp = lib.with_suffix(f".{os.getpid()}.so")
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
    check = ct.CDLL(str(lib)).crossing
    check.argtypes = [ct.c_void_p, ct.c_int] * 2
    check.restype = ct.c_int
    return check


def cut(faces, low, high):
    take = ((faces.max(1) >= low - 0.01) & (faces.min(1) <= high + 0.01)).all(1)
    return np.ascontiguousarray(faces[take], dtype=np.float64)


def opposed_studs(parts):
    """Coincident stud bases facing each other can evade transverse mesh tests."""
    seen = {}
    for i, p in enumerate(parts):
        for s in geometry(p.part).studs:
            pos = tuple((p.xyz + p.matrix @ s[:3]).round(2))
            normal = p.matrix @ s[3:]
            if pos in seen:
                j, direction = seen[pos]
                if j != i and normal @ direction < -0.999:
                    yield j, i
            seen[pos] = i, normal


def crossings(parts, moved=None):
    if moved is None:
        yield from opposed_studs(parts)
    meshes = [geometry(p.part).faces @ p.matrix.T + p.xyz for p in parts]
    low = np.stack([m.min((0, 1)) for m in meshes])
    high = np.stack([m.max((0, 1)) for m in meshes])
    check = _checker()
    for i, a in enumerate(meshes):
        if moved is not None and i not in moved:
            continue
        stop = i if moved is None else len(parts)
        nearby = ((low[:stop] < high[i] - 0.01) & (high[:stop] > low[i] + 0.01)).all(1)
        for j in np.flatnonzero(nearby):
            if moved is not None and j in moved:
                continue
            first = cut(a, low[j], high[j])
            second = cut(meshes[j], low[i], high[i])
            if (
                len(first)
                and len(second)
                and check(
                    first.ctypes.data, len(first), second.ctypes.data, len(second)
                )
            ):
                yield int(j), i
