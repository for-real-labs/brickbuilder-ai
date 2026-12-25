"""Architectural analogues. A stud-grid projection is only a search hint.

An arch, crane, canopy or truss can illustrate the same construction. Check
the void, the span across it and repeated loads on either side. For glazed
frames check for actual transparent parts between an upper and lower course.
"""

import numpy as np

SPAN = {
    "gateway",
    "gate",
    "arch",
    "archway",
    "bridge",
    "arcade",
    "truss",
    "portal",
    "tower",
    "pylon",
    "gantry",
    "colonnade",
    "portico",
    "pier",
    "trestle",
    "pergola",
    "passage",
    "viaduct",
    "lintel",
}
GLAZED = {
    "lantern",
    "beacon",
    "cupola",
    "skylight",
    "atrium",
    "observatory",
    "greenhouse",
    "conservatory",
    "lightbox",
    "displaycase",
    "glazed",
}


def context(tokens):
    if "mudguard" in tokens:
        return set()
    if tokens & SPAN:
        return SPAN | {"pillar", "column", "post", "beam", "crane", "support", "frame", "opening"}
    if tokens & GLAZED:
        return GLAZED | {
            "window",
            "transparent",
            "glass",
            "clear",
            "tower",
            "cap",
            "canopy",
            "dome",
            "gallery",
            "roof",
        }
    return set()


def _opening(lo, hi, axis):
    """Scan downward from a possible lintel for long contiguous open bays."""
    left, top = lo[:, axis].min(), lo[:, 1].min()
    w = hi[:, axis].max() - left
    h = hi[:, 1].max() - top
    if w < 80 or h < 72:
        return 0
    # At most 40 x 40, one projection at a time.
    xs = np.linspace(left + 8, left + w - 8, min(40, int(w / 10)))
    ys = np.linspace(top + 4, top + h - 4, min(40, int(h / 8)))
    projected = np.zeros((len(ys), len(xs)), dtype=bool)
    for a, b in zip(lo, hi):
        ix = np.searchsorted(xs, [a[axis], b[axis]])
        iy = np.searchsorted(ys, [a[1], b[1]])
        projected[iy[0] : iy[1], ix[0] : ix[1]] = True
    # A visible void must be below a crosspiece and have solid flanks.
    interior = (
        ~projected
        & np.maximum.accumulate(projected, 0)
        & np.maximum.accumulate(projected, 1)
        & np.maximum.accumulate(projected[:, ::-1], 1)[:, ::-1]
    )
    longest = 0
    heights = np.zeros(len(xs), dtype=int)
    for row in interior:
        heights = (heights + 1) * row
        run = min(len(xs), max(3, int(len(xs) / 6)))
        longest = max(longest, int(np.lib.stride_tricks.sliding_window_view(heights, run).min(axis=1).max()))
    return longest / len(ys)


def score(tags, parts, library, lo, hi):
    if "mudguard" in tags:
        return 0
    if tags & SPAN:
        depth = np.ptp(np.vstack((lo, hi)), axis=0)
        opening = max(_opening(lo, hi, 0), _opening(lo, hi, 2))
        if opening < 0.25:
            return -10
        return 12 + 14 * opening + 4 * min(1, depth[1] / max(depth[0], depth[2], 1))
    if tags & GLAZED:
        glass = [i for i, p in enumerate(parts) if library.colors.get(p.color, ("",))[0].startswith("Trans_")]
        if not glass:
            return -8
        low, high = lo[glass].min(axis=0), hi[glass].max(axis=0)
        depth = high - low
        centered = (lo + hi) / 2
        inside = np.all(
            (centered[:, [0, 2]] >= low[[0, 2]] - 10) & (centered[:, [0, 2]] <= high[[0, 2]] + 10), axis=1
        )
        capped = (inside & (centered[:, 1] < low[1])).any() and (inside & (centered[:, 1] > high[1])).any()
        return 10 * int(capped) + min(10, len(glass) * 2) + 5 * int(min(depth) > 35)
    return 0
