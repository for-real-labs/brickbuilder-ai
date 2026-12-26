"""Orthographic LDraw previews. Rasterize triangles one part at a time."""

import math

import numpy as np
from numba import njit
from PIL import Image
from scipy.ndimage import gaussian_filter

from .geometry import boxes


@njit(cache=True)
def rasterize(faces, paint, rgb, depth, owner, number):
    height, width = depth.shape
    for i in range(len(faces)):
        a, b, c = faces[i]
        ux, uy, uz = b - a
        vx, vy, vz = c - a
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        if abs(nz) < 1e-8:
            continue
        length = math.sqrt(nx * nx + ny * ny + nz * nz)
        light = (-0.42 * nx - 0.74 * ny + 0.52 * nz) * (1 if nz > 0 else -1) / length
        shade = 0.64 + 0.50 * max(light, 0.0) + 0.08 * abs(nz / length)
        gloss = 34 * max(0.0, light) ** 14 + 5.0
        left, right = math.ceil(min(a[0], b[0], c[0])), math.floor(max(a[0], b[0], c[0]))
        top, bottom = math.ceil(min(a[1], b[1], c[1])), math.floor(max(a[1], b[1], c[1]))
        for y in range(max(0, top), min(height, bottom + 1)):
            for x in range(max(0, left), min(width, right + 1)):
                u = ((x - a[0]) * vy - (y - a[1]) * vx) / nz
                v = ((y - a[1]) * ux - (x - a[0]) * uy) / nz
                if u < 0 or v < 0 or u + v > 1:
                    continue
                z = a[2] + u * uz + v * vz
                if z > depth[y, x]:
                    depth[y, x], owner[y, x] = z, number
                    for j in range(3):
                        rgb[y, x, j] = min(255, paint[i, j] * shade + gloss)


def framing(lib, parts, yaw, pitch, width):
    """Share the exact supersampled camera with the measured repair views."""
    if not parts:
        raise ValueError("No known parts to render")
    a, b = map(math.radians, (yaw, pitch))
    s, c, t, d = math.sin(a), math.cos(a), math.sin(b), math.cos(b)
    camera = np.array([[c, 0, s], [s * t, d, -c * t], [s * d, -t, -c * d]])
    limits = boxes(lib, parts)
    mid = limits.mean(1) @ camera.T
    half = (limits[:, 1] - limits[:, 0]) @ abs(camera.T) / 2
    lo, hi = (mid - half).min(0), (mid + half).max(0)
    if not np.isfinite(hi - lo).all() or max(hi - lo) < 0.001:
        raise ValueError("Invalid model extent")
    center = (hi + lo) / 2
    factor = width * 1.9 / max((hi - lo)[:2])
    w, h = np.maximum(48, np.ceil((hi - lo)[:2] * factor + width * 0.1).astype(int))
    return camera, center, factor, w, h


def render(lib, parts, yaw=0, pitch=10, width=900, showcase=False, *, glazing=False, observe=None, frame=None):
    camera, center, factor, w, h = frame if frame is not None else framing(lib, parts, yaw, pitch, width)
    depth = np.full((h, w), -1e10, dtype=np.float32)
    owner = np.full((h, w), -1, dtype=np.int32)
    rgb = np.full((h, w, 3), [243, 244, 247], dtype=np.uint8)
    palette = {code: value[1] for code, value in lib.colors.items()}
    palette[16] = (172, 175, 184)
    # Keep the original preview path for the comparison baseline. Composite
    # the nearest glass surface once, so a closed mesh cannot self-occlude.
    opacity = getattr(lib, "opacity", {}) if glazing else {}
    alpha = np.array([opacity.get(p.color, 1) for p in parts], dtype=np.float32)
    order = sorted(range(len(parts)), key=lambda i: alpha[i] < 1)
    backing = opaque = None
    count = 0
    for i in order:
        piece = parts[i]
        if alpha[i] < 1 and backing is None:
            backing = rgb.copy()
            if observe is not None:
                opaque = owner.copy(), depth.copy()
        faces, paint = lib.mesh(piece.name)
        count += len(faces)
        if count > 16000000:
            raise ValueError("Preview exceeds triangle budget")
        xyz = (camera @ piece.xyz - center) * factor + [w / 2, h / 2, 0]
        screen = faces @ (camera @ piece.rotation * factor).T + xyz
        if paint.min() == paint.max() == 16:
            colors = np.broadcast_to(
                np.array(palette.get(piece.color, palette[16]), np.uint8), (len(paint), 3)
            )
        else:
            labels, index = np.unique(np.where(paint == 16, piece.color, paint), return_inverse=True)
            colors = np.array([palette.get(code, palette[16]) for code in labels], np.uint8)[index]
        rasterize(screen, colors, rgb, depth, owner, i)
    if backing is not None:
        mask = (owner >= 0) & (alpha[owner] < 1)
        amount = alpha[owner[mask], None]
        rgb[mask] = rgb[mask] * amount + backing[mask] * (1 - amount)
    if observe is not None:
        # Retain the actual nearest solid behind glazing. The visible
        # color is a blend, so RGB alone cannot identify that surface.
        observe(camera, center, factor, owner, depth, alpha, opaque)
    edge = (owner != np.roll(owner, 1, 0)) | (owner != np.roll(owner, 1, 1))
    rgb[edge & (owner >= 0)] = rgb[edge & (owner >= 0)] * 0.65
    if showcase:
        # Screen-space occlusion, excluding empty background.
        mask = owner >= 0
        ao = np.ones((h, w), np.float32)
        for radius in (max(1, width // 280), max(2, width // 95)):
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                delta = np.roll(depth, (dx * radius, dy * radius), (1, 0)) - depth
                ao -= 0.085 * ((delta > radius * 0.75) & (delta < radius * 13))
        ao = gaussian_filter(ao, 1)
        rgb[mask] = rgb[mask] * ao[mask, None]
    return Image.fromarray(rgb).resize((w // 2, h // 2), Image.Resampling.LANCZOS)
