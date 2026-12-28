"""Turn requests for a surface into measured, color-compatible construction choices."""

from functools import lru_cache

from .parts import NAMED, layout_colors, match, profile

FAMILIES = {
    "pitch": "slope4 slope3 slope2 slope ramp2 ramp ramp4 steep cheese2 cheese ridge",
    "curve": "sweep airfoil bonnet bow2 bow hood hump roll curve2 curve fin",
    "return": "inverse2 inverse undercurve undercurve1 bevelLeft bevelRight",
    "glass": "glazing sideGlass window",
    "wall": "arch2 arch window fence wideMasonry masonry log scoop",
    "round": "dome taper platter drum disk cone post round",
    "plant": "leaf flower frond trefoil canopy bamboo",
    "trim": "grille bar ingot dot coin quarter cheese",
}
PLAN = """
Also return "surfaces", up to 8 critical material or profile choices, each
{"section":"short name","family":"pitch|curve|return|glass|wall|round|plant|trim","color":number,
"color_source":"request|photo|subject|inference","color_request":"exact color words from user or empty",
"alternatives":[up to two visually acceptable nearby LDraw color codes]}.
Distinguish a requested subject from a requested color. Only mark request for a color
the user actually named. Leave alternatives empty for explicitly specified colors.
For inferred surfaces consider a nearby paint that preserves value, contrast and material.
Use pitch for sloping faces, return for undersides or projecting lower edges, glass for
panes. Cover visually important sections, even small ones. Use the closest LDraw code
0 black, 1 blue, 2 green, 4 red, 14 yellow, 15 white, 19 tan, 25 orange, 28 dark tan,
40 smoke, 47 clear, 70 reddish brown, 71 light grey, 72 dark grey, 272 navy, 288 dark green,
308 dark brown, 320 dark red, 330 olive, 378 sage, 379 sand blue, 484 dark orange.
"""


def parse(rows, prompt=""):
    from .parts import COLOR_CODES

    requests = []
    for r in rows[:8] if isinstance(rows, list) else []:
        if not isinstance(r, dict) or not isinstance(r.get("family"), str):
            continue
        name, family, color = r.get("section"), r["family"], r.get("color")
        if family not in FAMILIES or type(color) is not int or not 0 <= color <= 511:
            continue
        if isinstance(name, str) and name.strip():
            row = {"section": " ".join(name.split())[:60], "family": family, "color": color}
            source = r.get("color_source")
            quote = r.get("color_request")
            if (
                source == "request"
                and isinstance(quote, str)
                and quote.strip()
                and quote.strip().casefold() in prompt.casefold()
            ):
                row.update(color_source="request", color_request=quote.strip()[:80])
            elif source in ("photo", "subject", "inference"):
                row["color_source"] = source
            alternatives = r.get("alternatives")
            if isinstance(alternatives, list) and "color_request" not in row:
                row["alternatives"] = [
                    v for v in alternatives if type(v) is int and v in COLOR_CODES and v != color
                ][:2]
            requests.append(row)
    return requests


# Only group cross-sections with the same depth, height and clutch pattern per
# stud of width. E.g. hood cannot join curve (different underside recess).
COURSES = (
    ("slope", "slope2", "slope3", "slope4"),
    ("ramp", "ramp2"),
    ("curve", "curve2"),
    ("bow", "bow2"),
    ("cheese", "cheese2"),
    ("inverse", "inverse2"),
    ("undercurve1", "undercurve"),
)


@lru_cache(maxsize=512)
def course(name, length, color):
    """Fit the span exactly. Prioritize matching color, number of seams, then even widths."""
    family = next((group for group in COURSES if name in group), None)
    if not family or not 1 <= length <= 240:
        raise ValueError("Unknown course profile or invalid span")
    options = [(k, profile(NAMED[k]).width, color in layout_colors(NAMED[k])) for k in family]
    # One color for the entire row when a substitution is unavoidable.
    possible = [((0, 0), ())]
    for width in range(1, length + 1):
        fits = []
        for k, w, exact in options:
            if exact and w <= width and possible[width - w]:
                (count, spread), seq = possible[width - w]
                fits.append(((count + 1, spread + w * w), seq + (k,)))
        possible.append(min(fits) if fits else None)
    if possible[length]:
        return possible[length][1], color
    return course(name, length, match(NAMED[family[0]], color))


def guidance(requests, prompt=""):
    from .materials import nearby, requested_colors

    locked = requested_colors(prompt, requests)
    rows = []
    for r in requests:
        c = r["color"]
        choices = []
        for name in FAMILIES[r["family"]].split():
            num = NAMED[name]
            if c in layout_colors(num):
                p = profile(num)
                choices.append(f"{name} {p.width}x{p.depth}x{p.height}")
        family_names = set(FAMILIES[r["family"]].split())
        suggestions = []
        if c not in locked:
            for group in COURSES:
                if not family_names.intersection(group):
                    continue
                exact = max(
                    (profile(NAMED[k]).width for k in group if c in layout_colors(NAMED[k])), default=0
                )
                if not exact:
                    continue
                alternatives = []
                for dist, tint in nearby(c):
                    for k in group:
                        width = profile(NAMED[k]).width
                        if width > exact and tint in layout_colors(NAMED[k]):
                            alternatives.append(
                                (-width, tint not in r.get("alternatives", ()), dist, tint, k)
                            )
                if alternatives:
                    w, _, _, tint, k = min(alternatives)
                    suggestions.append(f"{k} in {tint} spans {-w} instead of {exact} studs")
        if choices:
            line = f"{r['section']} / color {c}: " + ", ".join(choices)
            if c in locked:
                line += ". Preserve the named color."
            elif suggestions:
                line += ". Optional wider stock: " + ", ".join(suggestions)
            rows.append(line)
    if not rows:
        return ""
    return (
        "Catalog matches in exact colors (piece names, F width in studs x depth in studs x "
        "height in plates). Preserve explicit colors, the silhouette, supports, openings and "
        "finish. For inferred colors weigh a small shift against the actual part savings, "
        "fewer seams and the appearance of the whole surface. Use one coherent shade. "
        "Protect deliberate textures, patterns and accents.\n" + "\n".join(rows)
    )


def adjacent_options(parts):
    """Find actual touching pairs with an exact same-color single-piece counterpart.

    Local axes allow a run to live on a rotated panel. Only suggest changes:
    a seam can be intentional or separate two movable sections.
    """
    from collections import Counter

    from .parts import RECT, rectangles

    @lru_cache(maxsize=512)
    def candidates(n, c):
        p = profile(n)
        for kind, stock in RECT.items():
            if n not in stock:
                continue
            result = []
            for axis in (0, 2):
                w = p.width * (2 if axis == 0 else 1)
                d = p.depth * (2 if axis == 2 else 1)
                option = rectangles().get((kind, w, d))
                if option and c in layout_colors(option[0]):
                    result.append((axis, f"{kind} {w}x{d}"))
            return result
        for family in COURSES:
            if n in (NAMED[k] for k in family):
                return [
                    (0, k)
                    for k in family
                    if profile(NAMED[k]).width == 2 * p.width and c in layout_colors(NAMED[k])
                ]
        return []

    def key(p, xyz):
        return (p.section, p.part, p.color, p.matrix.tobytes(), tuple(xyz.round(3)))

    occupied = {key(p, p.xyz) for p in parts}
    found = Counter()
    for p in parts:
        for axis, name in candidates(p.part, p.color):
            s = profile(p.part)
            step = 20 * (s.width if axis == 0 else s.depth)
            if key(p, p.xyz + step * p.matrix[:, axis]) in occupied:
                found[p.section, p.part, p.color, name] += 1
    return [
        {"section": s, "part": n, "color": c, "alternative": name, "adjacencies": qty}
        for (s, n, c, name), qty in found.most_common(4)
    ]
