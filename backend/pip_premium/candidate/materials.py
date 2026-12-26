"""Show which sightlines meet transparent plastic, a solid or the background."""

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# Diagnostic colors are deliberately different from the model palette.
_KEY = (
    ("Background", (255, 208, 127)),
    ("Opaque", (209, 216, 225)),
    ("Clear to background", (1, 124, 125)),
    ("Clear over opaque", (34, 64, 132)),
)


class MaterialViews:
    """A separate key for the same cameras and geometry as the unmarked renders."""

    def __init__(self):
        self.tiles = {}
        self.scores = {}

    def camera(self, row, label, observe=None):
        def capture(camera, center, factor, owner, depth, alpha, opaque):
            if observe:
                observe(camera, center, factor, owner, depth, alpha, opaque)
            # Sample the actual depth-buffer winners. A clear surface could
            # have another transparent layer or an air gap behind it. The
            # mask does not establish a sealed enclosure or a connection.
            stride = (max(owner.shape) + 511) // 512
            sample = slice(stride // 2, None, stride)
            ids = owner[sample, sample]
            mask = (ids >= 0).astype(np.uint8)
            if opaque is not None:
                clear = (ids >= 0) & (alpha[ids] < 1)
                mask[clear] = 2
                mask[clear & (opaque[0][sample, sample] >= 0)] = 3
                # Large unbacked transparent areas are easy to confuse
                # with openings. Skip small highlights and backed lights.
                area = np.count_nonzero(mask == 2) * (stride / (20 * factor)) ** 2
                if area >= 1:
                    self.scores[label] = max(area, self.scores.get(label, 0))
            self.tiles[row, label] = mask

        return capture

    def append_to(self, drawing):
        key = self.preview()
        if key is None:
            return drawing
        width = max(drawing.width, key.width)
        out = Image.new("RGB", (width, drawing.height + key.height), "white")
        out.paste(drawing, ((width - drawing.width) // 2, 0))
        out.paste(key, ((width - key.width) // 2, drawing.height))
        return out

    def preview(self):
        if not self.scores:
            return None
        labels = sorted(self.scores, key=self.scores.get, reverse=True)[:2]
        rows = sorted({row for row, _ in self.tiles})
        width, cell, height = 626, 300, 167
        out = Image.new("RGB", (width, height * len(rows) + 42), "white")
        draw = ImageDraw.Draw(out)
        font = ImageFont.load_default(size=14)
        ink = (21, 46, 70)
        for x, (name, color) in zip((14, 145, 246, 443), _KEY):
            draw.rectangle((x, 11, x + 15, 26), fill=color)
            draw.text((x + 21, 10), name, fill=ink, font=font)
        palette = np.array([color for _, color in _KEY], dtype=np.uint8)
        for n, row in enumerate(rows):
            for index, label in enumerate(labels):
                x = (width - cell * len(labels)) // 2 + index * cell
                y = 33 + n * height
                caption = f"Row {row}   {label}" if len(rows) > 1 else label
                draw.text((x + cell // 2, y), caption, fill=ink, font=font, anchor="mt")
                tile = Image.fromarray(palette[self.tiles[row, label]])
                ratio = min((cell - 8) / tile.width, (height - 22) / tile.height)
                tile = tile.resize(
                    (max(1, round(tile.width * ratio)), max(1, round(tile.height * ratio))),
                    Image.Resampling.NEAREST,
                )
                out.paste(tile, (x + (cell - tile.width) // 2, y + 19 + (height - 22 - tile.height) // 2))
        return out
