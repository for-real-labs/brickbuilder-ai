"""Compare continuous surfaces in alternate stock without changing their shape.

One trial covers a whole named section, color and profile at once. The original
stays eligible. A replacement has to pass the usual physical and assembly tests.
"""

import json
import re
from collections import defaultdict
from functools import lru_cache

import numpy as np

from .ldraw import Instance, palette
from .part_advisor import COURSES
from .parts import COLOR_CODES, NAMED, RECT, colors, profile, rectangles, rgb, rotation
from .paths import write_json

# Profile groups share cross-section and connection planes. Rectangular runs
# are packed only in their original layer, never vertically through a bond.
PROFILE_GROUPS = {family[0]: tuple(NAMED[k] for k in family) for family in COURSES}
# The finishing pass runs after compilation. A slim curved slope may have
# either handedness. Keep its real ID when applying a new surface finish.
PROFILE_GROUPS["curve"] = ("29119", "29120", NAMED["curve2"])
GROUPS = {part: group for group, ids in {**PROFILE_GROUPS, **RECT}.items() for part in ids}
ALIASES = {
    "brown": (6, 70, 308),
    "gray": (71, 72, 151, 503),
    "grey": (71, 72, 151, 503),
    "red": (4, 320, 335),
    "orange": (25, 68, 191, 462, 484),
    "blue": (1, 9, 73, 212, 272, 379),
    "green": (2, 10, 27, 74, 288, 330, 378),
    "pink": (5, 13),
    "yellow": (14, 226),
    "tan": (19, 28),
    "navy": (272,),
    "olive": (330,),
    "gold": (297,),
    "silver": (80, 179),
    "purple": (22, 85, 30),
    "charcoal": (0, 72),
    "sage": (378,),
    "burgundy": (320,),
    "maroon": (320,),
    "crimson": (4, 320),
    "cream": (19, 15),
}


def words(text):
    return set(re.findall("[a-z0-9]+", text.lower()))


def requested_colors(prompt, surfaces=()):
    """Conservatively protect colors named anywhere in the user's own brief."""
    terms = words(prompt)
    locked = {c for name, ids in ALIASES.items() if name in terms for c in ids}
    for c in COLOR_CODES:
        if c in palette() and words(palette()[c][0]) <= terms:
            locked.add(c)
    locked.update(
        map(int, re.findall(r"\b(?:ldraw|colou?r|code)\s*#?\s*(\d{1,3})\b", prompt, re.IGNORECASE))
    )
    # Also covers a user's unusual shade name, e.g. "chestnut". The planner
    # must quote an actual phrase in the original request.
    for surface in surfaces:
        quote = surface.get("color_request", "").strip().casefold()
        if quote and quote in prompt.casefold():
            locked.add(surface["color"])
    return locked


@lru_cache(maxsize=128)
def lab(c):
    """OKLab from the local LDraw sRGB swatch."""
    srgb = rgb(c) / 255
    linear = np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)
    lms = np.cbrt(
        np.array(
            [
                [0.41222147, 0.53633254, 0.05144599],
                [0.21190350, 0.68069955, 0.10739696],
                [0.08830246, 0.28171884, 0.62997870],
            ]
        )
        @ linear
    )
    return (
        np.array(
            [
                [0.21045426, 0.79361779, -0.00407205],
                [1.97799850, -2.42859221, 0.45059371],
                [0.02590404, 0.78277177, -0.80867577],
            ]
        )
        @ lms
    )


@lru_cache(maxsize=128)
def nearby(c):
    # Never switch material, tint glass, or alter special finishes. Reject
    # large hue shifts even when the two paints have similar lightness.
    if c not in palette() or any(palette()[c][2:]):
        return ()
    out = []
    neutrals = {0, 15, 71, 72, 151, 503}
    for alt in COLOR_CODES & palette().keys():
        if alt == c or any(palette()[alt][2:]):
            continue
        # Keep gray surfaces neutral. Accept a small tint only for paints
        # that are both close to black, where hue is harder to distinguish.
        if (c in neutrals) != (alt in neutrals) and max(lab(c)[0], lab(alt)[0]) > 0.32:
            continue
        delta = lab(alt) - lab(c)
        dist = float(np.linalg.norm(delta))
        a, b = lab(c)[1:], lab(alt)[1:]
        if (
            c not in neutrals
            and alt not in neutrals
            and a @ b < 0.8 * np.linalg.norm(a) * np.linalg.norm(b)
        ):
            continue
        if dist <= 0.155 and np.linalg.norm(delta[1:]) <= 0.095:
            out.append((dist, alt))
    return tuple(sorted(out))


def preferences(section, c, surfaces):
    terms = words(section)
    options = set()
    evidence = False
    for row in surfaces:
        if row["color"] == c and terms & words(row["section"]):
            options.update(row.get("alternatives", ()))
            evidence |= row.get("color_source") in ("photo", "subject")
    return options, evidence


def groups(parts):
    found = defaultdict(list)
    for i, p in enumerate(parts):
        kind = GROUPS.get(p.part)
        if (
            kind
            and p.section
            and np.array_equal(p.matrix[:, 1], [0, 1, 0])
            and np.array_equal(p.matrix, p.matrix.round())
        ):
            found[(p.section, kind, p.color)].append(i)
    return found


def bands(parts, ids, kind, axis):
    """Find contiguous runs. Each tuple is start, end and original part index."""
    lines = defaultdict(list)
    for i in ids:
        p = parts[i]
        spec = profile(p.part)
        if kind in RECT:
            ext = np.abs(p.matrix) @ [spec.width, 0, spec.depth]
            width, depth = int(ext[axis]), int(ext[2 - axis])
            key = (p.xyz[1], p.xyz[2 - axis], depth)
            center = p.xyz[axis]
        else:
            x, y, z = p.matrix.T @ p.xyz
            width = spec.width
            center = x
            key = (y, z, p.matrix.tobytes())
        lines[key].append((center - 10 * width, center + 10 * width, i))
    for key, items in lines.items():
        run = []
        for row in sorted(items):
            if run and row[0] != run[-1][1]:
                yield key, run
                run = []
            run.append(row)
        if run:
            yield key, run


@lru_cache(maxsize=2048)
def stock(kind, axis, depth, c):
    if kind in RECT:
        return tuple(
            sorted(
                (w if axis == 0 else d, part, face)
                for (role, w, d), (part, face) in rectangles().items()
                if role == kind and (d if axis == 0 else w) == depth and c in colors(part)
            )
        )
    return tuple((profile(n).width, n, "") for n in PROFILE_GROUPS[kind] if c in colors(n))


@lru_cache(maxsize=4096)
def fit(width, items):
    """Minimize seams, preferring even widths to a tiny last piece."""
    if not items or not 1 <= width <= 240:
        return None
    best = {0: (0, 0, ())}
    for i in range(1, width + 1):
        choices = []
        for w, part, face in items:
            if i - w in best:
                n, s, q = best[i - w]
                choices.append((n + 1, s + w * w, q + ((w, part, face),)))
        if choices:
            best[i] = min(choices)
    return best[width][2] if width in best else None


def layout(rows, kind, axis, c):
    output = []
    for key, run in rows:
        span = (run[-1][1] - run[0][0]) / 20
        if not span.is_integer():
            return None
        pack = fit(int(span), stock(kind, axis, key[2] if kind in RECT else 0, c))
        if not pack or len(pack) > len(run):
            return None
        output.append(pack)
    return output


def proposals(parts, prompt, surfaces=()):
    protected = requested_colors(prompt, surfaces)
    for (section, kind, color), ids in groups(parts).items():
        if len(ids) < 2 or any(palette()[color][2:]):
            continue
        preferred, seen = preferences(section, color, surfaces)
        candidates = [(0.0, color)]
        if color not in protected:
            candidates.extend(nearby(color))
        for axis in (0, 2) if kind in RECT else (0,):
            rows = list(bands(parts, ids, kind, axis))
            if len(rows) == len(ids):
                continue
            for dist, tint in candidates:
                packed = layout(rows, kind, axis, tint)
                if not packed:
                    continue
                remaining = sum(map(len, packed))
                saved = len(ids) - remaining
                # Color drift must buy a meaningful reduction in visible seams.
                # Require more benefit when the original paint was observed.
                penalty = dist * (2.4 if seen else 1.7) * len(ids)
                if tint in preferred:
                    penalty *= 0.6
                if saved < (1 if tint == color else 3) or saved <= penalty:
                    continue
                yield {
                    "section": section,
                    "kind": kind,
                    "color": color,
                    "tint": tint,
                    "axis": axis,
                    "before": len(ids),
                    "after": remaining,
                    "saved": saved,
                    "distance": round(dist, 4),
                    "priority": round(saved - penalty, 3),
                }


def shortlist(parts, prompt, surfaces, limit=4):
    best = {}
    for option in proposals(parts, prompt, surfaces):
        key = option["section"], option["kind"], option["color"]
        if key not in best or option["priority"] > best[key]["priority"]:
            best[key] = option
    return sorted(best.values(), key=lambda row: -row["priority"])[:limit]


def contact_points(parts):
    """Count coincident sites too. Losing even one attachment disallows the edit."""
    studs, sockets = [], []
    for p in parts:
        spec = profile(p.part)
        for row in spec.studs:
            studs.append(tuple(np.round(np.r_[p.xyz + p.matrix @ row[:3], p.matrix @ row[3:]], 5)))
        for socket in spec.sockets:
            sockets.append(tuple(np.round(p.xyz + p.matrix @ socket, 5)))
    return sorted(studs), sorted(sockets)


def replace(parts, section, kind, color, tint, axis):
    """Apply a single reproducible stock decision inside an exported program."""
    key = (section, kind, color)
    ids = groups(parts).get(key)
    if (
        not ids
        or axis not in ((0, 2) if kind in RECT else (0,))
        or (color != tint and tint not in {c for _, c in nearby(color)})
    ):
        raise ValueError("Invalid surface stock request")
    rows = list(bands(parts, ids, kind, axis))
    packed = layout(rows, kind, axis, tint)
    if not packed:
        raise ValueError("Surface has no continuous fit in this color")
    result = []
    for (_, run), sequence in zip(rows, packed, strict=True):
        first = parts[run[0][2]]
        if len(sequence) == len(run) and all(tint in colors(parts[i].part) for _, _, i in run):
            result.extend(
                Instance(parts[i].part, tint, parts[i].xyz, parts[i].matrix, section)
                for _, _, i in run
            )
            continue
        step = np.eye(3)[axis] if kind in RECT else first.matrix[:, 0]
        start = run[0][0]
        for width, number, face in sequence:
            center = start + width * 10
            xyz = first.xyz + step * (center - first.xyz @ step)
            result.append(
                Instance(number, tint, xyz, rotation(face) if face else first.matrix, section)
            )
            start += width * 20
    if len(ids) <= len(result) or contact_points([parts[i] for i in ids]) != contact_points(result):
        raise ValueError("Packing did not reduce seams with identical connections")
    removed = set(ids)
    return [p for i, p in enumerate(parts) if i not in removed] + result


def trial(design, records, drafts):
    """Add at most one local color/stock comparison to the existing visual vote."""
    from .review import eligible, stage

    if not design.o.workshop or design.o.strategy != "G" or not design.target:
        return
    best = None
    for key, info in records.items():
        if not eligible(info) or not drafts[key]:
            continue
        if info.get("figure"):
            from .continuous import compact

            parts = drafts[key].parts
            saved = len(parts) - len(compact(parts))
            if saved and (best is None or saved >= best[1]["priority"]):
                best = (
                    key,
                    {
                        "section": "Continuous supports",
                        "kind": "continuous",
                        "saved": saved,
                        "priority": saved,
                        "color": None,
                        "tint": None,
                    },
                )
        for option in shortlist(drafts[key].parts, design.o.prompt, design.surfaces, 1):
            if best is None or option["priority"] >= best[1]["priority"]:
                best = (key, option)
    if not best:
        return
    base, option = best
    src = (design.path / base / "design.lua").read_text()
    args = (
        '"continuous"'
        if option["kind"] == "continuous"
        else ",".join(
            json.dumps(option[k], ensure_ascii=False)
            for k in ("section", "kind", "color", "tint", "axis")
        )
    )
    code = src + "\nfitStock(" + args + ")\n"
    basis = records[base].get("body_study", {}).get("basis")
    kwargs = {"study": design.path / basis} if basis else {}
    draft, info = stage(design.path, "stock", code, **kwargs)
    records["stock"] = info
    drafts["stock"] = draft
    write_json(design.path / "stock-trial.json", dict(base=base, eligible=eligible(info), **option))
