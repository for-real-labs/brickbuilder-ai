"""Local measurements on isolated reference subjects and validated geometry."""

import numpy as np
from PIL import Image, ImageOps

from pip_premium_chatgpt.engine.ldraw import load
from pip_premium_chatgpt.engine.render import render

from . import landmarks

SIZE = 256


def mask(image):
    """Center and scale the entire silhouette uniformly, preserving its aspect."""
    alpha = image.convert("RGBA").getchannel("A")
    binary = alpha.point(lambda value: 255 if value >= 128 else 0)
    box = binary.getbbox()
    if box is None or binary.getextrema()[0] != 0:
        return None
    cut = binary.crop(box)
    scale = SIZE / max(cut.size)
    w, h = (max(1, round(dim * scale)) for dim in cut.size)
    canvas = Image.new("L", (SIZE, SIZE))
    canvas.paste(
        cut.resize((w, h), Image.Resampling.BOX), ((SIZE - w) // 2, (SIZE - h) // 2)
    )
    return np.asarray(canvas) >= 128


def measure(reference, model):
    """Intersection-over-union and the strongest local excesses and deficits."""

    def regions(delta):
        # Search overlapping 1/4-frame windows. Suppress repeated local peaks.
        totals = delta.reshape(16, 16, 16, 16).sum(axis=(1, 3))
        hits = []
        for _ in range(3):
            windows = np.lib.stride_tricks.sliding_window_view(totals, (4, 4)).sum(
                axis=(2, 3)
            )
            y, x = np.unravel_index(windows.argmax(), windows.shape)
            fraction = windows[y, x] / 4096
            if fraction < 0.08:
                break
            hits.append(
                [round((x + 2) * 6.25), round((y + 2) * 6.25), round(fraction * 100)]
            )
            totals[y : y + 4, x : x + 4] = 0
        return hits

    return {
        "iou": round(float((reference & model).sum() / (reference | model).sum()), 4),
        "missing": regions(reference & ~model),
        "excess": regions(model & ~reference),
    }


def outline(photo, folder):
    model = folder / "model.ldr"
    if not model.is_file() or photo is None:
        return None
    with Image.open(photo) as image:
        target = mask(ImageOps.exif_transpose(image))
    if target is None:
        return None
    parts = load(model)
    picture = render(parts, (180, 12), size=SIZE * 2, bg=None, aa=1)
    candidate = mask(picture)
    if candidate is None:
        return None
    result = measure(target, candidate)
    details = landmarks.registration(target, candidate, picture, model, parts)
    if details:
        result["regions"] = details
    return result


def describe(metrics):
    if not metrics:
        return ""
    return (
        "\nFront outline measurements, approximate because camera and perspective can differ. "
        "Each subject centered and scaled uniformly to fit one square. Each triple is x%, y% "
        "from top left and percent mismatched pixels in a quarter-width square there. "
        f"Missing material {metrics['missing']}. Excess material {metrics['excess']}. "
        "Inspect those areas visually. Preserve depth and visible individual pieces."
        + landmarks.guidance(metrics.get("regions"))
    )
