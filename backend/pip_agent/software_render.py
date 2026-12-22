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
_HALFWAY = _KEY_LIGHT + np.array([0.0, 0.0, -1.0])
_HALFWAY /= np.linalg.norm(_HALFWAY)


@njit(nogil=True)
def _draw_triangles(points, colors, depth, pixels, owners, part_index):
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
                    if part_index:
                        owners[y, x] = part_index


@njit(nogil=True)
def _contact_shading(depth, owners, pixels, focal):
    """Subtle seams and nearby occlusion between distinct physical pieces in the depth buffer."""
    height, width = depth.shape
    for y in range(1, height - 1):
        for x in range(1, width - 1):
            owner = owners[y, x]
            if owner == 0:
                continue
            distance = 1.0 / depth[y, x]
            # Estimate this surface's depth gradient to avoid shading two flush, sloping plates.
            dx = dy = 0.0
            if owners[y, x-1] == owner:
                dx = distance - 1.0 / depth[y, x-1]
            elif owners[y, x+1] == owner:
                dx = 1.0 / depth[y, x+1] - distance
            if owners[y-1, x] == owner:
                dy = distance - 1.0 / depth[y-1, x]
            elif owners[y+1, x] == owner:
                dy = 1.0 / depth[y+1, x] - distance
            radius = max(2, min(12, round(focal * 12 / distance)))
            occlusion = 0.0
            for sx, sy in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (1, -1), (-1, 1)):
                nx, ny = x + sx*radius, y + sy*radius
                if 0 <= nx < width and 0 <= ny < height and owners[ny, nx] != 0 and owners[ny, nx] != owner:
                    separation = distance + radius*(sx*dx + sy*dy) - 1.0 / depth[ny, nx]
                    if 2 < separation < 48:
                        occlusion += min(1.0, separation / 12) * (1 - separation / 48)
            # Shade one side of a joint once, irrespective of triangle boundaries inside a part.
            seam = ((owners[y, x-1] != 0 and owners[y, x-1] != owner and abs(distance - dx - 1.0/depth[y, x-1]) < 5)
                    or (owners[y-1, x] != 0 and owners[y-1, x] != owner and abs(distance - dy - 1.0/depth[y-1, x]) < 5))
            factor = 1.0 - 0.032*occlusion - (0.17 if seam else 0)
            for channel in range(3):
                pixels[y, x, channel] = round(pixels[y, x, channel]*factor)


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
    owners: np.ndarray = field(init=False)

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
        self.owners = np.zeros((height, width), dtype=np.int32)

    def draw(self, triangles: np.ndarray, materials: np.ndarray, part_index: int):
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
        # Bright fill light keeps white brickwork readable. A broad reflection picks out curved fittings.
        highlight = np.maximum(normals @ _HALFWAY, 0) ** 18
        rgb = materials[:, :3]
        shaded[:, :3] = np.clip(np.rint(rgb * (0.76 + 0.24 * light[:, None])
                                        + np.sqrt(rgb) * 1.6 * highlight[:, None]), 0, 255)
        width, height = self.size
        focal = min(width, height) / (2 * math.tan(math.radians(FIELD_OF_VIEW) / 2))
        projected[:, :, 2] = 1 / projected[:, :, 2]
        projected[:, :, 0] = width / 2 + focal * projected[:, :, 0] * projected[:, :, 2]
        projected[:, :, 1] = height / 2 - focal * projected[:, :, 1] * projected[:, :, 2]
        opaque = shaded[:, 3] == 255
        _draw_triangles(projected[opaque], shaded[opaque], self.depth, self.pixels, self.owners, part_index)
        if not opaque.all():
            _draw_triangles(projected[~opaque], shaded[~opaque], self.transparent_depth, self.transparent_pixels,
                            self.owners, 0)

    def save(self, path: Path):
        focal = min(self.size) / (2 * math.tan(math.radians(FIELD_OF_VIEW) / 2))
        _contact_shading(self.depth, self.owners, self.pixels, focal)
        front = np.where((self.transparent_depth > self.depth)[:, :, None], self.transparent_pixels, 0)
        picture = Image.alpha_composite(Image.fromarray(self.pixels), Image.fromarray(front))
        if not picture.getbbox():
            raise RenderError("The renderer did not produce an image")
        picture.save(path, "PNG")
        _finish(path)


class SoftwareRenderer:
    def __init__(self, library: LDrawLibrary, size: tuple[int, int] = (1280, 960), *, large_models: bool = False):
        self._max_triangles = 16_000_000 if large_models else _MAX_TRIANGLES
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
            for part_index, line in enumerate(flat_view(model.read_text(encoding="utf-8")).splitlines(), start=1):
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
                if count > self._max_triangles:
                    raise RenderError("The model has too much geometry to render")
                if not len(triangles):
                    continue
                world = triangles @ transform[3:].reshape(3, 3).T + transform[:3]
                materials = self._face_materials(part, color, colors)
                for observer in cameras:
                    observer.draw(world, materials, part_index)
        except (OSError, ValueError):
            raise RenderError("Could not read the model geometry for rendering") from None

        out_dir.mkdir(parents=True, exist_ok=True)
        results = []
        for observer in cameras:
            target = out_dir / f"{prefix}-{observer.name}.png"
            observer.save(target)
            results.append(RenderedView(observer.name, target))
        return results


def render_repair(library, shapes, rows, selected, target: Path) -> Path:
    """Draw the exact reported placements, independent of LDraw export order."""
    def bounds(row):
        shape = shapes.get(row.part)
        matrix = np.reshape(row.matrix, (3, 3))
        center = matrix @ ((np.asarray(shape.lo) + shape.hi) / 2) + row.position
        radius = np.abs(matrix) @ ((np.asarray(shape.hi) - shape.lo) / 2)
        return center - radius, center + radius

    boxes = [bounds(rows[i]) for i in selected]
    low = np.min([a for a, _ in boxes], axis=0) - 20
    high = np.max([b for _, b in boxes], axis=0) + 20
    view = _View("front-right", (640, 512), (*low, *high), None)
    count = 0
    for i, row in enumerate(rows):
        if i not in selected:
            a, b = bounds(row)
            if np.any(a > high) or np.any(b < low):
                continue
        triangles, _ = library.colored_surface(row.part)
        count += len(triangles)
        if count > _MAX_TRIANGLES:
            raise RenderError("Too much geometry for a repair close-up")
        color = (245, 20, 175, 255) if i in selected else (90, 120, 150, 90)
        colors = np.full((len(triangles), 4), color, dtype=np.uint8)
        view.draw(triangles @ np.reshape(row.matrix, (3, 3)).T + row.position, colors, i + 1)
    view.save(target)
    return target
