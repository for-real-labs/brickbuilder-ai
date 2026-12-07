"""Render the flat LDraw models emitted by Pip into depth-tested PNGs on the CPU."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

import numpy as np
from numba import njit
from PIL import Image

from .ldraw import LDrawLibrary, normalize_part_id
from .render import FIELD_OF_VIEW, RenderError, RenderedView, _finish, camera

_MAX_TRIANGLES = 4_000_000
_KEY_LIGHT = np.array([-0.45, 0.69, -0.56])


@njit(nogil=True)
def _draw_triangles(points, colors, depth, pixels):
    height, width = depth.shape
    for index, triangle in enumerate(points):
        ax, ay, az = triangle[0]
        bx, by, bz = triangle[1]
        cx, cy, cz = triangle[2]
        area = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
        if abs(area) < 1e-9:
            continue
        left = max(0, math.floor(min(ax, bx, cx)))
        right = min(width - 1, math.ceil(max(ax, bx, cx)))
        top = max(0, math.floor(min(ay, by, cy)))
        bottom = min(height - 1, math.ceil(max(ay, by, cy)))
        for y in range(top, bottom + 1):
            for x in range(left, right + 1):
                px, py = x + 0.5, y + 0.5
                b = ((px - ax) * (cy - ay) - (py - ay) * (cx - ax)) / area
                c = ((bx - ax) * (py - ay) - (by - ay) * (px - ax)) / area
                a = 1.0 - b - c
                if min(a, b, c) < -1e-8:
                    continue
                inverse_depth = a * az + b * bz + c * cz
                if inverse_depth > depth[y, x]:
                    depth[y, x] = inverse_depth
                    pixels[y, x] = colors[index]


@dataclass
class _View:
    name: str
    size: tuple[int, int]
    bounds: Sequence[float]
    elevation: float | None
    eye: np.ndarray = field(init=False)
    frame: np.ndarray = field(init=False)
    depth: np.ndarray = field(init=False)
    pixels: np.ndarray = field(init=False)
    transparent_depth: np.ndarray = field(init=False)
    transparent_pixels: np.ndarray = field(init=False)

    def __post_init__(self):
        eye, target = camera(self.bounds, self.name, self.elevation)
        self.eye = np.asarray(eye)
        forward = np.asarray(target) - self.eye
        forward /= np.linalg.norm(forward)
        up = (0, 0, 1) if self.name == "top" else (0, -1, 0)
        right = np.cross(forward, up)
        right /= np.linalg.norm(right)
        self.frame = np.stack((right, np.cross(right, forward), forward), axis=1)
        width, height = self.size
        self.depth = np.zeros((height, width), dtype=np.float32)
        self.pixels = np.zeros((height, width, 4), dtype=np.uint8)
        self.transparent_depth = np.zeros_like(self.depth)
        self.transparent_pixels = np.zeros_like(self.pixels)

    def draw(self, triangles: np.ndarray, materials: np.ndarray):
        projected = (triangles - self.eye) @ self.frame
        visible = np.isfinite(projected).all(axis=(1, 2)) & (projected[:, :, 2] > 0.01).all(axis=1)
        if not visible.any():
            return
        projected, materials = projected[visible], materials[visible]
        normals = np.cross(projected[:, 1] - projected[:, 0], projected[:, 2] - projected[:, 0])
        lengths = np.linalg.norm(normals, axis=1)
        normals /= np.maximum(lengths[:, None], 1e-9)
        # Library faces may be double-sided. Light the side facing this camera.
        normals *= np.where((normals * projected[:, 0]).sum(axis=1) > 0, -1, 1)[:, None]
        light = (normals * _KEY_LIGHT).sum(axis=1).clip(0, 1)
        shaded = materials.copy()
        shaded[:, :3] = np.rint(materials[:, :3] * (0.55 + 0.45 * light[:, None]))
        width, height = self.size
        focal = min(width, height) / (2 * math.tan(math.radians(FIELD_OF_VIEW) / 2))
        projected[:, :, 2] = 1 / projected[:, :, 2]
        projected[:, :, 0] = width / 2 + focal * projected[:, :, 0] * projected[:, :, 2]
        projected[:, :, 1] = height / 2 - focal * projected[:, :, 1] * projected[:, :, 2]
        opaque = shaded[:, 3] == 255
        _draw_triangles(projected[opaque], shaded[opaque], self.depth, self.pixels)
        if not opaque.all():
            _draw_triangles(projected[~opaque], shaded[~opaque], self.transparent_depth, self.transparent_pixels)

    def save(self, path: Path):
        front = np.where((self.transparent_depth > self.depth)[:, :, None], self.transparent_pixels, 0)
        picture = Image.alpha_composite(Image.fromarray(self.pixels), Image.fromarray(front))
        if not picture.getbbox():
            raise RenderError("The renderer did not produce an image")
        picture.save(path, "PNG")
        _finish(path)


class SoftwareRenderer:
    def __init__(self, library: LDrawLibrary, size: tuple[int, int] = (1280, 960)):
        self.library = library
        self.size = size
        self._materials: dict[tuple[str, int], np.ndarray] = {}

    def _material(self, code: int) -> tuple[int, int, int, int]:
        if 0x2000000 <= code <= 0x2FFFFFF:
            return (code >> 16 & 255, code >> 8 & 255, code & 255, 255)
        color = self.library.colors().get(code)
        try:
            rgb = bytes.fromhex(color.hex.removeprefix("#")) if color else b""
        except ValueError:
            rgb = b""
        if len(rgb) != 3:
            rgb = bytes((160, 166, 174))
        return (*rgb, 130 if color and color.transparent else 255)

    def _face_materials(self, part: str, color: int, codes: np.ndarray) -> np.ndarray:
        key = (part, color)
        if key not in self._materials:
            unique, indices = np.unique(codes, return_inverse=True)
            palette = np.asarray([self._material(color if code == 16 else int(code)) for code in unique],
                                 dtype=np.uint8)
            self._materials[key] = palette[indices]
        return self._materials[key]

    def render(self, model: Path, out_dir: Path, views: Sequence[str], bounds: Sequence[float], *,
               prefix: str = "view", elevation: float | None = None) -> list[RenderedView]:
        if not views:
            raise RenderError("Choose at least one view")
        cameras = [_View(view, self.size, bounds, elevation) for view in views]
        count = 0
        try:
            from src.utils.pip_source_model import flat_view
            for line in flat_view(model.read_text(encoding="utf-8")).splitlines():
                fields = line.split(maxsplit=14)
                if not fields or fields[0] != "1":
                    continue
                if len(fields) != 15:
                    raise RenderError("Invalid part placement in the model")
                part, color = normalize_part_id(fields[14]), int(fields[1], 0)
                transform = np.asarray(fields[2:14], dtype=np.float64)
                if not np.isfinite(transform).all():
                    raise RenderError("Invalid part transform in the model")
                triangles, colors = self.library.colored_surface(part)
                count += len(triangles)
                if count > _MAX_TRIANGLES:
                    raise RenderError("The model has too much geometry to render")
                if not len(triangles):
                    continue
                world = triangles @ transform[3:].reshape(3, 3).T + transform[:3]
                materials = self._face_materials(part, color, colors)
                for observer in cameras:
                    observer.draw(world, materials)
        except (OSError, ValueError):
            raise RenderError("Could not read the model geometry for rendering") from None

        out_dir.mkdir(parents=True, exist_ok=True)
        results = []
        for observer in cameras:
            target = out_dir / f"{prefix}-{observer.name}.png"
            observer.save(target)
            results.append(RenderedView(observer.name, target))
        return results
