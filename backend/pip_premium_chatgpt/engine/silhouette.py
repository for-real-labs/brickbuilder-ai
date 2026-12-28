"""Compare an independent outline with a projection of the constructed part meshes."""

import math

PLAN = """
Include "outlines" in the JSON. Trace the MAIN SUBJECT ALONE, excluding background, plinth,
terrain and scenic accessories. Include attached projections, roof overhangs, wheels, legs,
external supports etc. Continue behind small occluders. Trace one best image, at most two if
they give different useful views. Use the actual perspective of each image. Prefer user photos.
Only with no photo, use a selected real subject whose features suit this brief. Never trace
a LEGO example. Without an adequate image, give a conceptual orthographic profile consistent
with the brief, marked inference, or [] if ambiguous. Each outline is an object with
"source":"photo" or "subject" or "inference", "image":1-based image number (0 if inferred),
"yaw":degrees (0 straight front, +90 side with nose/front pointing RIGHT on screen, -90 with
front pointing LEFT, 180 rear), "elevation":degrees (0 level, positive looking down),
"confidence":"high" or "medium" or "low", "points":[[x,y],...].
Trace a simple closed polygon clockwise around the outside edge with 6-36 vertices at
extrema, corners and curves. Start at any point, omit closing duplicate. Use a tight crop
around the SUBJECT. Screen x from 0 on the left to 100 on the right. y from 0 at top
downwards in THE SAME UNITS. A subject twice as wide as tall therefore ends at y=50.
Preserve actual aspect ratio. Include negative spaces between legs and under overhangs.
Use low confidence for severe occlusion or uncertain pose. Approximate traces are guides.
"""


def _simple(points):
    """Reject crossing or overlapping non-adjacent sides, including repeated vertices."""

    def orientation(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    edges = list(zip(points, points[1:] + points[:1], strict=True))
    for i, (a, b) in enumerate(edges):
        for j in range(i + 2, len(edges)):
            if i == 0 and j == len(edges) - 1:
                continue
            c, d = edges[j]
            if any(
                max(a[k], b[k]) < min(c[k], d[k]) or max(c[k], d[k]) < min(a[k], b[k])
                for k in range(2)
            ):
                continue
            if (
                orientation(a, b, c) * orientation(a, b, d) <= 0
                and orientation(c, d, a) * orientation(c, d, b) <= 0
            ):
                return False
    return True


def parse(rows, photos, candidates, selected):
    """Only evidence from retained images is allowed to influence selection."""
    result = []
    if not isinstance(rows, list):
        return result

    def number(v, low, high):
        return type(v) in (int, float) and low <= v <= high and math.isfinite(v)

    for row in rows[:2]:
        if not isinstance(row, dict):
            continue
        source, idx = row.get("source"), row.get("image")
        if type(idx) is not int:
            continue
        if source == "photo" and 1 <= idx <= len(photos):
            file = photos[idx - 1]["file"]
        elif source == "subject" and not photos and 1 <= idx <= len(candidates):
            ref = candidates[idx - 1]
            if ref not in selected or ref["role"] != "subject":
                continue
            file = ref["file"]
        elif source == "inference" and idx == 0:
            file = None
        else:
            continue
        yaw, el = row.get("yaw"), row.get("elevation")
        conf = row.get("confidence")
        pts = row.get("points")
        if (
            conf not in ("low", "medium", "high")
            or not number(yaw, -180, 180)
            or not number(el, -90, 90)
            or not isinstance(pts, list)
            or not 3 <= len(pts) <= 64
        ):
            continue
        if not all(
            isinstance(p, list) and len(p) == 2 and number(p[0], 0, 100) and number(p[1], 0, 600)
            for p in pts
        ):
            continue
        if pts[0] == pts[-1]:
            pts = pts[:-1]
        if len(pts) < 3 or len(set(map(tuple, pts))) != len(pts) or not _simple(pts):
            continue
        xs, ys = zip(*pts, strict=True)
        area2 = abs(
            sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(pts, pts[1:] + pts[:1], strict=True))
        )
        if max(xs) - min(xs) < 90 or max(ys) - min(ys) < 4 or area2 < 200:
            continue
        if any(o["file"] == file and o["yaw"] == yaw and o["elevation"] == el for o in result):
            continue
        result.append(
            {
                "source": source,
                "file": file,
                "yaw": yaw,
                "elevation": el,
                "confidence": conf,
                "points": pts,
            }
        )
    return result


def scenic(section):
    return section.lower().startswith("scene:")


def subject(parts):
    """Filter based on explicit section metadata only, never color or a fitted crop."""
    # The repair pass creates extra fasteners in BOTH the scenery and model.
    # They have no inherited section and can otherwise leave isolated tree
    # connections high above the roof after the scenery is hidden.
    return [p for p in parts if not scenic(p.section) and p.section not in ("Tie", "Interior bond")]


def _normalize(mask, size):
    """Fit the longer dimension; never stretch to force a profile match."""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import binary_closing, binary_fill_holes

    # Close subpixel hairlines at seams. Solid glass and internal openings don't
    # change the external contour. Keep concavities open to the exterior.
    mask = binary_fill_holes(binary_closing(np.pad(mask, 2)))
    yy, xx = np.nonzero(mask)
    if not len(xx):
        raise ValueError("No visible contour")
    box = mask[yy.min() : yy.max() + 1, xx.min() : xx.max() + 1]
    h, w = box.shape
    scale = (size - 16) / max(w, h)
    shape = max(1, round(w * scale)), max(1, round(h * scale))
    im = Image.fromarray(box).resize(shape, Image.Resampling.NEAREST)
    canvas = Image.new("1", (size, size))
    canvas.paste(im, ((size - shape[0]) // 2, (size - shape[1]) // 2))
    return np.asarray(canvas), h / w


def _envelope(mask, axis):
    """Return the upper or left edge and the opposite edge at five positions."""
    import numpy as np

    if axis:
        mask = mask.T
    yy, xx = np.nonzero(mask)
    w = xx.max() - xx.min() + 1
    rows = []
    for i in range(1, 10, 2):
        x = round(xx.min() + (w - 1) * i / 10)
        col = np.flatnonzero(mask[:, x])
        rows.append(
            [round(100 * (v - yy.min()) / w, 1) for v in (col.min(), col.max())]
            if len(col)
            else None
        )
    return rows


def body_mask(parts, angle, size=448):
    """Filled CAD projection in the same units used for the traced subject."""
    import numpy as np

    from .render import render

    img = render(parts, angle, size=size, aa=1, bg=None)
    return _normalize(np.asarray(img.getchannel("A")) > 0, size)[0]


def compare(parts, trace, output=None, *, size=448):
    """Rasterize CAD at the frozen camera angle. Measure against the original trace."""
    import numpy as np
    from PIL import Image, ImageDraw

    from .render import render

    shape = np.array(trace["points"], float)
    shape -= shape.min(axis=0)
    shape *= (size - 16) / shape.max()
    canvas = Image.new("1", (size, size))
    ImageDraw.Draw(canvas).polygon([tuple(p) for p in (shape + 8).round().astype(int)], fill=1)
    target, ratio = _normalize(np.asarray(canvas), size)
    angle = (trace["yaw"], trace["elevation"])
    img = render(parts, angle, size=size, aa=1, bg=None)
    actual, measured = _normalize(np.asarray(img.getchannel("A")) > 0, size)
    union = (target | actual).sum()
    iou = round(float((target & actual).sum() / union), 4)
    # Both guides share one coordinate frame. The colors encode mask membership.
    palette = np.array([[245, 247, 247], [5, 143, 150], [220, 94, 32], [38, 58, 65]], np.uint8)
    if output is not None:
        Image.fromarray(palette[target.astype(int) + 2 * actual.astype(int)]).save(output)
    return {
        "source": trace["source"],
        "file": trace["file"],
        "confidence": trace["confidence"],
        "angle": list(angle),
        "overlay": output.name if output is not None else None,
        "iou": iou,
        "target_height_per_width": round(ratio, 3),
        "actual_height_per_width": round(measured, 3),
        "missing_fraction": round(float((target & ~actual).sum() / union), 4),
        "extra_fraction": round(float((actual & ~target).sum() / union), 4),
        "target_y": _envelope(target, 0),
        "actual_y": _envelope(actual, 0),
        "target_x": _envelope(target, 1),
        "actual_x": _envelope(actual, 1),
    }


def measure(parts, traces, folder):
    from .paths import write_json

    main = subject(parts)
    results = []
    if main:
        for i, trace in enumerate(traces, 1):
            results.append(compare(main, trace, folder / f"outline-{i}.png"))
    report = {"subject_parts": len(main), "omitted": len(parts) - len(main), "views": results}
    write_json(folder / "outlines.json", report)
    return report


def evidence(folder):
    import json

    from .provider import image_block, say

    path = folder / "outlines.json"
    if not path.exists():
        return []
    result = []
    pose = folder / "photo-angle.png"
    if pose.is_file():
        result.extend(
            [
                say(
                    "Same build from the estimated photo direction with a perspective lens. "
                    "Check visible junctions and feature proportions against the original."
                ),
                image_block(pose, 820),
            ]
        )
    for row in json.loads(path.read_text())["views"]:
        y, x = row["angle"]
        result.append(
            say(
                f"Measured subject silhouette at yaw {y}, elevation {x}. "
                "Dark = shared, teal = missing mass, orange = excess. Centered with uniform "
                "scale. Compare against the actual images. Perspective and approximate traces "
                "can mislead. Ignore discrepancies unsupported by the original. "
                f"Source {row['source']}, confidence {row['confidence']}. "
                f"Overlap {row['iou']:.1%}. Height/width target {row['target_height_per_width']}, "
                f"built {row['actual_height_per_width']}. "
                "Top/bottom at 10,30,50,70,90% across, in % of width from top: "
                f"target {row['target_y']}, built {row['actual_y']}. "
                "Correct the profile through part geometry before adding detail."
            )
        )
        result.append(image_block(folder / row["overlay"], 448))
    return result


def score(rows):
    """Soft signal only. No scoring for inferred, untrusted or uncertain profiles."""
    usable = []
    for row in rows:
        trust = {"photo": 1, "subject": 0.5}.get(row["source"], 0)
        trust *= {"high": 1, "medium": 0.5}.get(row["confidence"], 0)
        if trust:
            usable.append((row["iou"], trust))
    if not usable:
        return None
    return {
        "overlap": round(sum(i * t for i, t in usable) / sum(t for i, t in usable), 4),
        "weight": 0.25 * max(t for i, t in usable),
    }
