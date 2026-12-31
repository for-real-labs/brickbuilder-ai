"""Check projected taper directions and small exposed gaps around a rebuilt fan."""

import json
from dataclasses import replace
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageOps

from pip_premium_chatgpt.engine.render import projection, render

from .fanfit import hits, make_pose
from .fit import pivot_groups, turn, verify
from .frames import frame
from .infill import VIEW, bounds
from .layout import seats
from .remount import SIZE, pack, translate
from .surfaces import crossings
from .workshop import instances


def dark_edges(photo):
    """Extract long edges of near-black pieces in the cropped reference."""
    image = photo.crop(photo.getbbox())
    image.thumbnail((600, 600))
    pixels = np.asarray(image)
    rgb = pixels[:, :, :3]
    hi = rgb.max(2)
    mask = (pixels[:, :, 3] >= 128) & (hi < 95) & (hi - rgb.min(2) < 30)
    lines = cv2.HoughLinesP(
        cv2.Canny(np.uint8(mask) * 255, 40, 140),
        1,
        np.pi / 180,
        18,
        minLineLength=22,
        maxLineGap=5,
    )
    if lines is None:
        return []
    return [
        (
            (x + u) / 2 / image.width,
            (y + v) / 2 / image.height,
            float(np.degrees(np.arctan2(y - v, u - x))),
        )
        for x, y, u, v in lines[:, 0]
    ]


def align(parts, pairs, photo):
    candidates = [
        (a, g)
        for a, g in pivot_groups(parts, pairs, minimum=1)
        if len(g) == 1
        and parts[next(iter(g))].part in ("61406", "61406p05")
        and parts[next(iter(g))].color == 0
    ]
    if not candidates:
        return parts, []
    lines = dark_edges(photo)
    camera, scale, offset, *_ = projection(parts, VIEW, 512)
    x, y, r, b = render(parts, VIEW, 512, bg=None, aa=1).getbbox()
    trial = parts
    edits = []
    for a, g in candidates[:8]:
        q = parts[next(iter(g))]
        direction = -camera @ q.matrix[:, 2]
        if abs(direction[0]) < 0.4 or abs(direction[2]) > 0.35:
            continue
        dx, dy, _ = direction * np.sign(direction[0])
        angle = np.degrees(np.arctan2(-dy, dx))
        px, py, _ = camera @ parts[a].xyz * scale + offset + direction * 70 * scale
        near = [
            slope
            for u, v, slope in lines
            if abs(slope - angle) <= 12
            and np.hypot(u - (px - x) / (r - x), v - (py - y) / (b - y)) < 0.12
        ]
        if not near:
            continue
        delta = int(round((angle - np.mean(near)) / 3) * 3)
        if not delta:
            continue
        moved = turn(trial, a, g, delta)
        if next(crossings(moved, g), None) is None:
            trial = moved
            edits.append((a, delta))
    return trial, edits


def patches(parts, photo, allowed):
    backing = [q for q in parts if q.part == "3020" and q.matrix[2, 1] > 0.999]
    if not backing:
        return parts, []
    plate = backing[-1]
    plane = plate.xyz[2] + 8
    top = min(q.xyz[1] for q in backing)

    def view(items):
        return render(items, VIEW, SIZE, framing=parts, aa=1, bg=None, threads=1)

    x, y, r, b = view(parts).getbbox()
    im = Image.new("RGBA", (SIZE, SIZE))
    ref = photo.crop(photo.getbbox())
    ref.thumbnail((max(r - x, b - y),) * 2)
    im.paste(ref, ((x + r - ref.width) // 2, (y + b - ref.height) // 2))
    target = pack(im)
    cam, scale, *_ = projection(parts, VIEW, SIZE)
    center = np.mean([q.xyz for q in backing], axis=0)
    pool = seats(parts)

    @lru_cache(None)
    def shape(width, length, direction, ext):
        def place(pid, x, y, z, yaw):
            return replace(
                plate,
                part=pid,
                xyz=np.array([x, -z, -y]),
                matrix=np.array(frame(pitch=90, yaw=yaw)[1]),
            )

        base = ext - (length - 1) / 2
        pieces = [
            place(
                {(1, 4): "3710", (1, 6): "3666", (2, 4): "3020"}[width, length],
                10 * (width - 1),
                8,
                20 * base,
                90,
            )
        ]
        for j in range(length // 2):
            z = 20 * (ext - 0.5 - 2 * j)
            pieces.append(
                place(
                    "15068" if width == 2 else "11477",
                    10 * (width - 1),
                    8,
                    z,
                    direction if not j else 180,
                )
            )
        return pieces, pack(view([replace(q, xyz=q.xyz + center) for q in pieces]))

    opts = []
    for site in sorted(pool):
        x, y, z = site
        if z not in (plane, plane - 8) or not top - 40 <= y <= top + 100:
            continue
        if not any(abs(q.xyz[0] - x) <= 70 for q in backing):
            continue
        for width, length in [(1, 4), (1, 6), (2, 4)]:
            for ext in [1, 2]:
                if (x, y - 20 * ext, z) in pool or y - 20 * ext < top - 42:
                    continue
                if width == 2 and (x + 20, y, z) not in pool:
                    continue
                for direction in (0, 180):
                    pieces, m = shape(width, length, direction, ext)
                    if any(q.part not in allowed for q in pieces):
                        continue
                    dx, dy, _ = (
                        np.round(cam @ (np.array(site) - center) * scale)
                        .astype(int)
                        .tolist()
                    )
                    opts.append((translate(m, dx, dy), site, pieces))
    used = []
    trial = list(parts)
    for _ in range(6):
        scene = pack(view(trial))
        missing = target & ~scene
        ranked = sorted(
            [
                (
                    (m & missing).bit_count() - 1.9 * (m & ~target).bit_count(),
                    site,
                    pieces,
                )
                for m, site, pieces in opts
                if site not in used
            ],
            key=lambda a: -a[0],
        )
        lo, hi = bounds(trial)
        for value, site, pieces in ranked:
            if value < 14:
                return trial, used
            moved = [replace(q, xyz=q.xyz + site) for q in pieces]
            if hits(make_pose(moved), trial, lo, hi):
                continue
            trial.extend(moved)
            used.append(site)
            break
        else:
            break
    return trial, used


def candidate(workshop, source, dest, photo):
    info = json.loads((source / "parts.json").read_text())
    with Image.open(photo) as image:
        ref = ImageOps.exif_transpose(image).convert("RGBA")
    if not ref.getbbox() or ref.getchannel("A").getextrema()[0] > 16:
        return
    result = workshop.runner.run((source / "build.py").read_text())
    if result.error or not result.build:
        return
    parts, angles = align(instances(result.build), info["joints"], ref)
    fitted, sites = patches(parts, ref, workshop.allowed_ids)
    if (angles or sites) and verify(
        workshop, dest, fitted, {"angles": angles, "sites": sites}
    ):
        return dest
