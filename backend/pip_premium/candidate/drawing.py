"""Coordinate drawings for the sculpting editor. Artistic review stays unmarked."""

from math import ceil, floor

from PIL import Image, ImageDraw, ImageFont

from ..render import framing, render
from .materials import MaterialViews

# X and Z in studs. The vertical axis is positive upwards in plates.
_AXES = (("X", 20), ("H", -8), ("Z", 20))
_VIEWS = (
    ("Perspective", 32, 22),
    ("Reverse", 212, 22),
    ("Rear", 180, 0),
    ("Front", 0, 0),
    ("Right", 90, 0),
    ("Top", 0, 90),
)


def ticks(frame, axis):
    """Project whole grid coordinates onto one axis of an orthographic tile."""
    camera, center, factor, w, h = frame
    index = abs(camera[axis]).argmax()
    direction = camera[axis, index]
    if abs(direction) < 0.999999:
        raise ValueError("A coordinate scale requires an axis-aligned view.")
    name, unit = _AXES[index]
    pixels = (w, h)[axis]
    # The raster is downsampled to floor(pixels/2), even on odd extents.
    ratio = (pixels // 2) / pixels
    scale = factor * direction * unit * ratio
    origin = (pixels / 2 - center[axis] * factor) * ratio
    interval = max(1, ceil(36 / abs(scale)))
    step = next((v for v in (1, 2, 4, 5, 8, 10, 15, 20, 25, 50, 100) if v >= interval), interval)
    low, high = sorted((-origin / scale, (pixels // 2 - origin) / scale))
    return name, [
        (n, round(origin + scale * n)) for n in range(ceil(low / step) * step, floor(high) + 1, step)
    ]


def drawing(lib, parts):
    """Six consistent views of the actual selected geometry. Mark only the margins."""
    width, height, size = 360, 356, 300
    image = Image.new("RGB", (3 * width, 2 * height), (243, 244, 247))
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=14)
    ink = (21, 50, 84)
    materials = MaterialViews()
    for i, (title, yaw, pitch) in enumerate(_VIEWS):
        x, y = i % 3 * width, i // 3 * height
        tile = render(
            lib, parts, yaw, pitch, size, showcase=True, glazing=True, observe=materials.camera(1, title)
        )
        left = x + 37 + (size - tile.width) // 2
        top = y + 24 + (size - tile.height) // 2
        image.paste(tile, (left, top))
        label = title
        if i >= 2:
            frame = framing(lib, parts, yaw, pitch, size)
            u, across = ticks(frame, 0)
            v, down = ticks(frame, 1)
            label += f"     {u} across    {v} vertical"
            edge = top + tile.height
            draw.line((left, top, left, edge, left + tile.width, edge), fill=ink)
            for number, offset in across:
                draw.line((left + offset, edge, left + offset, edge + 4), fill=ink)
                draw.text((left + offset, edge + 7), str(number), fill=ink, anchor="mt", font=font)
            for number, offset in down:
                draw.line((left - 4, top + offset, left, top + offset), fill=ink)
                draw.text((left - 7, top + offset), str(number), fill=ink, anchor="rm", font=font)
        draw.text((x + 37, y + 3), label, fill=ink, font=font)
    return materials.append_to(image)
