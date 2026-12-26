"""Estimate which planned details are actually visible in the rendered design."""

import json
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from pydantic import Field, ValidationError, field_validator, model_validator

from ..focus_plan import Data


class Detail(Data):
    """A focus region in the same global X,Z,width,depth,bottom,top grid as a module."""

    name: str = Field(max_length=72)
    box: tuple[float, float, float, float, float, float]
    colors: list[int] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def region(self):
        _, _, w, d, low, high = self.box
        if min(w, d) <= 0 or low >= high or max(map(abs, self.box)) > 2048:
            raise ValueError("Use a bounded box with a positive volume.")
        return self

    def bounds(self):
        x, z, w, d, bottom, top = self.box
        return np.array([[x * 20, -top * 8, z * 20], [(x + w) * 20, -bottom * 8, (z + d) * 20]])


class ArtPlan(Data):
    details: list[Detail] = Field(default_factory=list, max_length=3)

    @field_validator("details", mode="before")
    @classmethod
    def valid_details(cls, raw):
        # These are visual hints. Preserve the main blueprint when the
        # optional annotations are malformed, without relaxing part checks.
        if not isinstance(raw, list):
            return []
        result = []
        for item in raw[:3]:
            if isinstance(item, Detail):
                result.append(item)
            elif isinstance(item, dict):
                try:
                    result.append(Detail.model_validate_json(json.dumps(item)))
                except (ValidationError, TypeError, ValueError):
                    continue
        return result


def intent(module):
    """Keep only the art direction through edits, never the old placement recipe."""
    details = getattr(module, "details", ())
    checks = getattr(module, "checks", ())
    if not (checks or details):
        return ""
    visual = [str(check)[:120] for check in checks[:6]]
    note = "Visual goals (design suggestions only, user and inventory take priority): " + json.dumps(visual)
    if details:
        note += (
            "\nFocal regions in order, box=[x,z,width,depth,bottom,top], colors of visible detail: "
            + json.dumps([t.model_dump() for t in details], separators=(",", ":"))
        )
    return note


@dataclass
class View:
    name: str
    area: np.ndarray
    behind: np.ndarray
    rects: list
    image: Image.Image | None = None


class Sightlines:
    """Measure projected material in square studs, with fractional credit through glass.

    The result describes painted surfaces inside a box, never the identity,
    aesthetics, structural integrity or completeness of a feature.
    """

    def __init__(self, details, parts):
        self.details = details
        self.colors = np.array([p.color for p in parts])
        self.views = []

    def camera(self, name):
        def collect(camera, center, factor, owner, depth, alpha, opaque):
            h, w = owner.shape
            # Even at final review resolution the temporary position grid
            # stays bounded. Each sample represents a square of screen area.
            stride = max(1, (max(h, w) + 599) // 600)
            off = stride // 2
            y, x = np.mgrid[off:h:stride, off:w:stride]
            indices = owner[y, x]
            weight = np.where(indices >= 0, alpha[indices], 0.0)
            direct = self._areas((camera, center, factor), x - w / 2, y - h / 2, indices, depth[y, x], weight)
            behind = np.zeros(len(self.details))
            if opaque is not None:
                ids, z = opaque
                behind = self._areas(
                    (camera, center, factor), x - w / 2, y - h / 2, ids[y, x], z[y, x], 1 - weight
                )
            scale = (stride / (20 * factor)) ** 2
            rects = []
            for target in self.details:
                bounds = target.bounds()
                mid = (camera @ bounds.mean(0) - center) * factor + [w / 2, h / 2, 0]
                half = abs(camera) @ (bounds[1] - bounds[0]) * (factor / 2)
                rects.append((mid[:2] / 2, half[:2] / 2))
            self.views.append(View(name, (direct + behind) * scale, behind * scale, rects))

        return collect

    def _areas(self, frame, x, y, ids, z, weight):
        camera, center, factor = frame
        mask = (ids >= 0) & (weight > 0)
        screen = np.stack([x[mask], y[mask], z[mask]], axis=1)
        xyz = (screen / factor + center) @ camera
        colors = self.colors[ids[mask]]
        opacity = weight[mask]
        areas = []
        for target in self.details:
            lo, hi = target.bounds()
            inside = np.all((xyz >= lo - 0.01) & (xyz <= hi + 0.01), axis=1)
            if target.colors:
                inside &= np.isin(colors, target.colors)
            areas.append(opacity[inside].sum())
        return np.asarray(areas)

    def best(self, i):
        return max(self.views, key=lambda view: view.area[i])

    def report(self):
        lines = []
        for i, target in enumerate(self.details):
            v = self.best(i)
            lines.append(
                f"{i + 1} {target.name}: {v.area[i]:.2f} sq studs best at {v.name}, {v.behind[i]:.2f} through glazing"
            )
        return "Estimated visible surface by part color in the planned boxes. Verify by eye. " + " | ".join(
            lines
        )

    def closeups(self):
        """Crop exactly the planned region from its most informative assembled view."""
        sheet = Image.new("RGB", (256 * len(self.details), 224), (243, 244, 247))
        draw = ImageDraw.Draw(sheet)
        for i, target in enumerate(self.details):
            v = self.best(i)
            mid, half = v.rects[i]
            # Clamp to the image. Even an erroneous plan cannot ask PIL to
            # allocate a crop many times larger than the rendered model.
            if np.any(mid + half < 0) or np.any(mid - half >= v.image.size):
                draw.text((i * 256 + 10, 100), f"{i + 1}  Outside this view", fill=(21, 50, 84))
                continue
            size = min(max(v.image.size), max(48, round(2.5 * max(half))))
            lo = np.maximum(0, np.minimum(mid - size / 2, np.array(v.image.size) - size)).astype(int)
            hi = np.minimum(lo + size, v.image.size)
            photo = v.image.crop((*lo, *hi))
            scale = min(252 / photo.width, 196 / photo.height)
            photo = photo.resize(
                (max(1, round(photo.width * scale)), max(1, round(photo.height * scale))),
                Image.Resampling.LANCZOS,
            )
            sheet.paste(photo, (i * 256 + (256 - photo.width) // 2, (196 - photo.height) // 2))
            draw.text(
                (i * 256 + 6, 198),
                f"{i + 1}  {v.name}",
                font=ImageFont.load_default(size=15),
                fill=(21, 50, 84),
            )
        return sheet
