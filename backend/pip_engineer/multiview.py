"""Render the actual instruction export from four directions for visual review."""

from PIL import Image, ImageChops, ImageDraw

from pip_premium_chatgpt.engine.ldraw import load
from pip_premium_chatgpt.engine.render import render

from . import spatial_plan

VIEWS = (
    ("Front", (180, 12)),
    ("Side", (90, 5)),
    ("Rear", (0, 12)),
    ("Three-quarter", (135, 18)),
)


def sheet(folder):
    path = folder / "views.png"
    model = folder / "model.ldr"
    if not model.is_file() or (
        path.exists() and path.stat().st_mtime_ns >= model.stat().st_mtime_ns
    ):
        return path
    parts = load(model)
    size = 600
    page = Image.new("RGB", (size * 2, (size + 24) * 2), "white")
    draw = ImageDraw.Draw(page)
    for i, (name, angle) in enumerate(VIEWS):
        image = render(parts, angle, size=size, aa=1)
        x, y = i % 2 * size, i // 2 * (size + 24)
        page.paste(image, (x, y + 24))
        draw.text((x + 12, y + 5), name, fill="#24374a")
    page.save(path)
    return path


def angles(parts):
    """Signed long-axis angles out of the reference plane, in degrees."""
    import math

    result = {"paired_tips": [], "left_fan": [], "right_fan": []}
    for q in parts:
        if q.part in ("61406", "61406p05"):
            key = "paired_tips"
        elif q.part == "3565":
            key = "left_fan" if q.matrix[0, 2] > 0 else "right_fan"
        else:
            continue
        result[key].append(
            round(math.degrees(math.asin(max(-1, min(1, -float(q.matrix[2, 2]))))), 1)
        )
    return result


def flat(metrics):
    # Only flag the particular failure we can measure reliably.
    if (
        len(metrics["paired_tips"]) != 2
        or min(len(metrics["left_fan"]), len(metrics["right_fan"])) < 2
    ):
        return False
    return any(max(map(abs, values)) < 5 for values in metrics.values())


def review(folder):
    if not (folder / "model.ldr").is_file():
        return {}
    path = sheet(folder)
    profiles = {}
    with Image.open(path) as page:
        size = page.width // 2
        for i, (name, _) in enumerate(VIEWS):
            x, y = i % 2 * size, i // 2 * (size + 24) + 24
            view = page.crop((x, y, x + size, y + size))
            background = Image.new("RGB", view.size, "#f3f5f7")
            mask = ImageChops.difference(view, background).convert("L")
            box = mask.getbbox()
            if box:
                width, height = mask.crop(box).size
                upper = (
                    mask.crop(box)
                    .crop((0, 0, width, max(1, height * 3 // 4)))
                    .getbbox()
                )
                profiles[name] = {
                    "width_over_height": round(width / height, 3),
                    "upper_width_over_height": round((upper[2] - upper[0]) / height, 3)
                    if upper
                    else 0,
                }
    model = folder / "model.ldr"
    parts = load(model)
    measurements = angles(parts)
    result = {
        "image": path.name,
        "angles": measurements,
        "profiles": profiles,
    }
    for parent in (folder, *folder.parents):
        plan = parent / "spatial-plan.txt"
        if plan.is_file():
            result["spatial_comparison"] = spatial_plan.comparison(
                plan.read_text(), measurements, spatial_plan.body_size(model, parts)
            )
            break
        if (parent / "study.txt").is_file():
            break
    return result
