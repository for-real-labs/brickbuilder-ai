"""Resolve official part meshes, then draw the same studio setup for either engine."""

import ctypes as ct
import os
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

from .ldraw import geometry, palette
from .paths import native_library

VIEWS = {"front": (0, 8), "angle": (34, 23), "rear": (180, 8), "side": (90, 8), "top": (0, 90)}


@lru_cache(maxsize=1)
def raster():
    src = Path(__file__).with_name("raster.cpp")
    lib, needs_build = native_library(src)
    if needs_build:
        temp = lib.with_suffix(f".{os.getpid()}.so")
        subprocess.run(
            [
                os.environ.get("CXX", "c++"),
                "-std=c++17",
                "-O3",
                "-pthread",
                "-shared",
                "-fPIC",
                str(src),
                "-o",
                str(temp),
            ],
            check=True,
        )
        temp.replace(lib)
    d = ct.CDLL(str(lib))
    integer, scalar, ptr = ct.c_int, ct.c_float, ct.c_void_p
    d.frame_new.restype = ptr
    d.frame_new.argtypes = [integer, integer, scalar]
    d.set_perspective.argtypes = [ptr, scalar, scalar, scalar]
    d.place.argtypes = [ptr, integer, ptr, ptr, integer, integer, ptr, ptr]
    d.finish.argtypes = [ptr, ptr, integer]
    d.frame_free.argtypes = [ptr]
    for f in [d.set_perspective, d.place, d.finish, d.frame_free]:
        f.restype = None
    return d


@lru_cache(maxsize=1024)
def ink(c):
    if c > 0xFFFFFF:
        return c & 0xFFFFFF
    _, rgb, glass, metal = palette().get(c, ("Unknown", 0xB6B7B9, False, False))
    return (
        rgb
        | (int(metal) << 24)
        | (int(glass) << 25)
        | (int(c in (40, 47)) << 26)
        | (int(c == 40) << 27)
    )


@lru_cache(maxsize=4096)
def mesh_inks(part):
    colors = geometry(part).colors
    out = np.full(len(colors), -1, np.int32)
    for c in np.unique(colors):
        if c != 16:
            out[colors == c] = ink(int(c))
    return out


def camera(az, el):
    a, e = np.radians([az, el])
    c, s = np.cos(a), np.sin(a)
    return np.array(
        [
            [c, 0, -s],
            [s * np.sin(e), np.cos(e), c * np.sin(e)],
            [s * np.cos(e), -np.sin(e), c * np.cos(e)],
        ]
    )


def projection(frameparts, view, size, yaw=0, aa=1, aspect=1.0, distance=None):
    """Camera and pixel transform shared by the renderer and photo fitter."""
    az, el = VIEWS[view] if isinstance(view, str) else view
    cam = camera(az + yaw, el)
    # LDraw has downward Y and the raster takes the largest camera Z.
    # Reverse screen X to view the printed face from outside the model.
    cam[0] *= -1
    center = focal = None
    # Bounds of each rotated part rather than the model's (often very loose) box.
    xyz = np.asarray([p.xyz for p in frameparts])
    r = np.asarray([p.matrix for p in frameparts])
    lo = np.array([geometry(p.part).low for p in frameparts])
    hi = np.array([geometry(p.part).high for p in frameparts])
    mids = (xyz + np.einsum("ijk,ik->ij", r, (lo + hi) * 0.5)) @ cam.T
    half = np.einsum("ijk,ik->ij", np.abs(cam @ r), (hi - lo) * 0.5)
    mn, mx = (mids - half).min(0), (mids + half).max(0)
    if distance is not None:
        # Pinhole projection for photo review. Distance is in body lengths.
        # Frame the projected part bounds without distorting any dimension.
        if not np.isfinite(distance) or distance < 1:
            raise ValueError("Camera distance must be at least one body length")
        center = (mn + mx) * 0.5
        focal = float(max(mx - mn) * distance)
        low, high = (mids - center - half), (mids - center + half)
        uv = np.concatenate(
            [
                corners[:, :2] * focal / (focal - z[:, 2:3])
                for corners in (low, high)
                for z in (low, high)
            ]
        )
        mn, mx = np.r_[uv.min(0), 0], np.r_[uv.max(0), 0]
    w, h = aa * size, aa * round(size / aspect)
    scale = 0.924 * min(w / max(mx[0] - mn[0], 1), h / max(mx[1] - mn[1], 1))
    offset = np.array([w / 2, h / 2, 0]) - scale * (mn + mx) * 0.5
    return cam, scale, offset, center, focal


def render(
    parts,
    view="angle",
    size=960,
    *,
    yaw=0,
    aa=2,
    bg="#f3f5f7",
    framing=None,
    threads=5,
    aspect=1.0,
    distance=None,
):
    cam, scale, offset, center, focal = projection(
        framing or parts, view, size, yaw, aa, aspect, distance
    )
    w, h = aa * size, aa * round(size / aspect)
    lib = raster()
    f = lib.frame_new(w, h, scale)
    if distance is not None:
        lib.set_perspective(f, focal * scale, *offset[:2])
        offset = -scale * center
    frame = np.empty((h, w, 4), np.uint8)
    try:
        for i, p in enumerate(parts, 1):
            g = geometry(p.part)
            colors = mesh_inks(p.part)
            pos = np.ascontiguousarray(cam @ p.xyz * scale + offset, np.float32)
            mat = np.ascontiguousarray(cam @ p.matrix * scale, np.float32)
            lib.place(
                f,
                len(g.faces),
                g.faces.ctypes.data,
                colors.ctypes.data,
                i,
                ink(p.color),
                mat.ctypes.data,
                pos.ctypes.data,
            )
        lib.finish(f, frame.ctypes.data, threads)
    finally:
        lib.frame_free(f)
    image = Image.fromarray(frame)
    if bg is not None:
        canvas = Image.new("RGB", image.size, bg)
        canvas.paste(image, mask=image.getchannel("A"))
        image = canvas
    return image.resize((w // aa, h // aa), Image.Resampling.LANCZOS) if aa > 1 else image


def views(parts, folder, size=960, yaw=0, names=("angle", "front", "rear")):
    folder = Path(folder)
    folder.mkdir(exist_ok=True, parents=True)
    for name in names:
        render(parts, name, size, yaw=yaw).save(folder / (name + ".png"))
