"""Collision shapes built from real LDraw geometry.

Each part's surface is voxelised finely, the outside is flood-filled, and the remaining solid gets a
distance-to-surface ("depth") field. Two placed parts collide when surface points of one sit deeper than a
small tolerance inside the solid of the other. Studs resting in anti-stud cavities only touch, so they pass.
"""
from __future__ import annotations

import os

import numpy as np
from scipy import ndimage

from . import CACHE_DIR
from .ldraw import library

SHAPE_VERSION = 4
_OFFS = np.array([[0, 0, 0], [0.35, 0, 0], [-0.35, 0, 0], [0, 0.35, 0], [0, -0.35, 0], [0, 0, 0.35], [0, 0, -0.35]],
                 dtype=np.float32)


class Shape:
    __slots__ = ("origin", "voxel", "depth", "pts", "lo", "hi", "volume", "com", "dims")

    def depth_at(self, p_local: np.ndarray) -> np.ndarray:
        """Depth (LDU) inside this part's solid for points given in part coordinates; 0 outside."""
        idx = np.floor((p_local - self.origin) / self.voxel).astype(np.int64)
        ok = np.all((idx >= 0) & (idx < self.dims), axis=1)
        out = np.zeros(len(p_local), dtype=np.float32)
        if ok.any():
            ii = idx[ok]
            out[ok] = self.depth[ii[:, 0], ii[:, 1], ii[:, 2]] / 8.0
        return out


SAMPLE_CHUNK = 3_000_000    # surface samples held at once: a 6x16 plate has forty million of them


def sample_chunks(tris: np.ndarray, spacing: float, max_chunk: int = SAMPLE_CHUNK):
    """Points on every triangle, about ``spacing`` apart, a bounded number at a time."""
    A, B, C = tris[:, 0], tris[:, 1], tris[:, 2]
    e = np.maximum(np.maximum(np.linalg.norm(B - A, axis=1), np.linalg.norm(C - A, axis=1)),
                   np.linalg.norm(C - B, axis=1))
    n = np.clip(np.ceil(e / spacing), 1, 4096)
    nb = (2 ** np.ceil(np.log2(n))).astype(np.int64)
    for k in np.unique(nb):
        sel = np.nonzero(nb == k)[0]
        i, j = np.meshgrid(np.arange(k + 1), np.arange(k + 1), indexing="ij")
        m = (i + j) <= k
        u = (i[m] / k).astype(np.float32)
        v = (j[m] / k).astype(np.float32)
        step = max(1, max_chunk // len(u))
        for s in range(0, len(sel), step):
            ss = sel[s:s + step]
            a, b, c = A[ss], B[ss], C[ss]
            pts = a[:, None, :] + u[None, :, None] * (b - a)[:, None, :] + v[None, :, None] * (c - a)[:, None, :]
            yield pts.reshape(-1, 3)


def sample_tris(tris: np.ndarray, spacing: float, max_chunk: int = SAMPLE_CHUNK) -> np.ndarray:
    if len(tris) == 0:
        return np.zeros((0, 3), np.float32)
    return np.concatenate(list(sample_chunks(tris, spacing, max_chunk)), axis=0)


def build_shape(name: str) -> Shape:
    lib = library()
    tris, _ = lib.mesh(name)
    s = Shape()
    if len(tris) == 0:
        s.origin = np.zeros(3, np.float32); s.voxel = 1.0; s.depth = np.zeros((1, 1, 1), np.uint8)
        s.pts = np.zeros((0, 3), np.float32); s.lo = np.zeros(3); s.hi = np.zeros(3); s.volume = 0.0
        s.com = np.zeros(3); s.dims = np.array([1, 1, 1])
        return s
    flat = tris.reshape(-1, 3)
    lo, hi = flat.min(axis=0), flat.max(axis=0)
    size = hi - lo
    voxel = 0.5
    for voxel in (0.5, 1.0, 2.0, 4.0):
        cells = np.prod(np.ceil(size / voxel) + 8)
        if cells <= 6.5e6:
            break
    pad = 3
    origin = (lo - pad * voxel).astype(np.float32)
    dims = (np.ceil(size / voxel).astype(np.int64) + 2 * pad + 1)
    shell = np.zeros(dims, dtype=bool)
    surf = np.zeros(dims, dtype=bool)
    # The samples are used a chunk at a time and never held together: all of them at once is gigabytes for a
    # large plate. Each 2 LDU cell of the surface keeps the first sample that falls in it, as a test point.
    seen = np.zeros(0, np.int64)
    tests = np.zeros((0, 3), np.float32)
    for pts in sample_chunks(tris, voxel * 0.5, SAMPLE_CHUNK):
        for k, off in enumerate(_OFFS):
            idx = np.floor((pts + off * voxel - origin) / voxel).astype(np.int64)
            np.clip(idx, 0, dims - 1, out=idx)
            shell[idx[:, 0], idx[:, 1], idx[:, 2]] = True
            if k == 0:
                surf[idx[:, 0], idx[:, 1], idx[:, 2]] = True
        cell = np.floor(pts / 2.0).astype(np.int64)
        key = (cell[:, 0] * 73856093) ^ (cell[:, 1] * 19349663) ^ (cell[:, 2] * 83492791)
        key, first = np.unique(key, return_index=True)
        fresh = ~np.isin(key, seen)
        seen = np.concatenate([seen, key[fresh]])
        tests = np.concatenate([tests, pts[first[fresh]]])
    # outside = everything reachable from the border without crossing the (slightly thickened) surface
    lab, _n = ndimage.label(~shell)
    solid = lab != lab[0, 0, 0]
    # depth = distance to the true surface, only inside the solid
    edt = np.where(solid, ndimage.distance_transform_edt(~surf) * voxel, 0.0)
    s.origin = origin
    s.voxel = float(voxel)
    s.depth = np.minimum(edt * 8.0, 255).astype(np.uint8)
    s.dims = np.array(dims)
    # sparse surface test points (~2 LDU apart), in the order of their cells
    s.pts = tests[np.argsort(seen)].astype(np.float32)
    s.lo, s.hi = lo.astype(np.float64), hi.astype(np.float64)
    nz = np.argwhere(solid)
    s.volume = float(len(nz) * voxel ** 3)
    s.com = (nz.mean(axis=0) + 0.5) * voxel + origin if len(nz) else (lo + hi) / 2
    return s


_SHAPES: dict[str, Shape] = {}


def _cache_file(n: str) -> str:
    return os.path.join(CACHE_DIR, "shapes", n.replace("/", "__") + f".v{SHAPE_VERSION}.npz")


def is_cached(name: str) -> bool:
    """True when this part's shape is already on disk. A host that fills the cache ahead of the scripts asks."""
    return os.path.exists(_cache_file(library().fname(name)))


def shape(name: str) -> Shape:
    lib = library()
    n = lib.fname(name)
    if n in _SHAPES:
        return _SHAPES[n]
    d = os.path.join(CACHE_DIR, "shapes")
    path = _cache_file(n)
    s = None
    if os.path.exists(path):
        try:
            z = np.load(path)
            s = Shape()
            s.origin = z["origin"]; s.voxel = float(z["voxel"]); s.depth = z["depth"]; s.pts = z["pts"]
            s.lo = z["lo"]; s.hi = z["hi"]; s.volume = float(z["volume"]); s.com = z["com"]
            s.dims = np.array(s.depth.shape)
        except Exception:
            s = None
    if s is None:
        s = build_shape(n)
        try:
            os.makedirs(d, exist_ok=True)
            tmp = path + f".{os.getpid()}.tmp.npz"
            np.savez_compressed(tmp, origin=s.origin, voxel=s.voxel, depth=s.depth, pts=s.pts, lo=s.lo, hi=s.hi,
                                volume=s.volume, com=s.com)
            os.replace(tmp, path)
        except OSError:
            pass        # the sandboxed child on a server only reads the cache; the host fills it
    _SHAPES[n] = s
    return s
