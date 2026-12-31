"""Measure the visible tips and horizontal extents of isolated reference objects."""

import cv2
import numpy as np
from PIL import Image, ImageOps


def profile(image):
    alpha = np.asarray(image.convert("RGBA").getchannel("A"))
    binary = (alpha >= 128).astype(np.uint8)
    if binary.all() or not binary.any():
        return ""
    x, y, w, h = cv2.boundingRect(binary)
    binary = binary[y : y + h, x : x + w]
    if min(w, h) < 32:
        return ""
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    outline = max(contours, key=cv2.contourArea)
    if cv2.contourArea(outline) < 0.08 * w * h:
        return ""
    points = cv2.approxPolyDP(outline, 0.009 * max(w, h), True).reshape(-1, 2)
    tips = []
    for i, p in enumerate(points):
        a = points[i - 1] - p
        b = points[(i + 1) % len(points)] - p
        if a[0] * b[1] - a[1] * b[0] <= 0:
            continue
        if a @ b < -0.18 * np.linalg.norm(a) * np.linalg.norm(b):
            continue
        tips.append(
            (
                min(np.linalg.norm(a), np.linalg.norm(b)),
                *np.rint(p * 100 / [w, h]).astype(int),
            )
        )
    tips = sorted(sorted(tips, reverse=True)[:24], key=lambda t: t[2])
    rows = []
    for pct in range(5, 100, 10):
        line = binary[int(h * pct / 100)]
        xs = np.flatnonzero(line)
        if len(xs):
            rows.append(f"{pct}={round(100 * xs[0] / w)}..{round(100 * xs[-1] / w)}")
    return (
        f"Width/height {w / h:.3f}. Outer x ranges at y%: "
        + " ".join(rows)
        + ". Sharp outer tips (x,y): "
        + " ".join(f"({x},{y})" for _, x, y in tips)
    )


def describe(photos):
    if not photos:
        return ""
    with Image.open(photos[0]) as source:
        measured = profile(ImageOps.exif_transpose(source))
    if not measured:
        return ""
    return (
        """
Measurements from the subject silhouette, cropped to opaque pixels. Coordinates in percent of cropped width and height, x right and y DOWN. Use one common stud scale. Compare each major projection and its neighboring gaps with the photo. Tips include corners and can miss rounded ends.
"""
        + measured
        + "\n"
    )


def registration(target, candidate, picture, model, parts):
    """Map missing or excess regions to nearby placements in the exported guide."""
    from pip_premium_chatgpt.engine.ldraw import geometry
    from pip_premium_chatgpt.engine.render import projection

    section = ""
    sections = []
    for line in model.read_text().splitlines():
        if line.startswith("0 // "):
            section = line[5:65]
        elif line.startswith("1 "):
            sections.append(section)
    if len(sections) != len(parts) or not any(sections):
        return []
    camera, scale, offset, _, _ = projection(parts, (180, 12), picture.width)
    x, y, r, b = (
        picture.getchannel("A").point(lambda v: 255 if v >= 128 else 0).getbbox()
    )
    k = len(target) / max(r - x, b - y)
    center = np.array([(r + x) / 2, (y + b) / 2])
    projected = []
    for p in parts:
        mesh = geometry(p.part)
        mid = p.xyz + p.matrix @ ((mesh.low + mesh.high) / 2)
        xyz = camera @ mid * scale + offset
        projected.append((xyz[:2] - center) * k + len(target) * 0.5)
    projected = np.array(projected)
    pitch = 20 * k * scale
    errors = []
    for kind, delta, other in (
        ("missing", target & ~candidate, candidate),
        ("excess", candidate & ~target, target),
    ):
        n, labels, stats, _ = cv2.connectedComponentsWithStats(delta.astype(np.uint8))
        dist = cv2.distanceTransform((~other).astype(np.uint8), cv2.DIST_L2, 5)
        for j in sorted(range(1, n), key=lambda j: -stats[j, cv2.CC_STAT_AREA])[:10]:
            area = int(stats[j, cv2.CC_STAT_AREA])
            if area < max(12, pitch * pitch):
                continue
            # Use the deepest point of each discrepancy, ignoring thin edge noise.
            v, u = np.unravel_index(
                np.argmax(np.where(labels == j, dist, 0)), labels.shape
            )
            depth = float(dist[v, u]) / pitch
            if depth < 0.65:
                continue
            i = int(np.argmin(np.linalg.norm(projected - [u, v], axis=1)))
            if not sections[i]:
                continue
            p = parts[i]
            errors.append(
                (
                    area * depth,
                    {
                        "kind": kind,
                        "section": sections[i],
                        "part": p.part,
                        "origin": [
                            round(float(value), 2) for value in p.xyz / [20, -8, 20]
                        ],
                        "depth": round(depth, 1),
                        "xy": [round(100 * int(a) / len(target)) for a in (u, v)],
                    },
                )
            )
    return [region for _, region in sorted(errors, key=lambda e: -e[0])[:5]]


def guidance(regions):
    if not regions:
        return ""
    lines = [
        "Approximate mismatches in the centered comparison square. Depth is distance to the other silhouette in projected studs. Nearby module and part origin (x studs, y plates up, z studs) are clues only. Check the image before moving anything."
    ]
    for e in regions:
        lines.append(
            f"{e['kind']} at {e['xy']}%, depth {e['depth']}, near {e['section']} #{e['part']} at {e['origin']}"
        )
    return "\n" + "\n".join(lines)
