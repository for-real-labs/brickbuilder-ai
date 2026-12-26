"""Small construction examples for the planner, measured in this job's workspace."""

import re
from dataclasses import dataclass
from subprocess import TimeoutExpired

from PIL import Image

from .. import catalog, systems
from ..focus_plan import text
from ..geometry import sections
from ..render import render
from ..tools import encode_image
from . import assembly, dimensions
from .rings import TIPS
from .strength import require_braces

SEAT_TERMS = "chair seat seating bucket cockpit passenger furnish furniture benches cabin"
CONTROL_TERMS = "steering controls pilot cockpit helm dashboard driver"
LINK_TERMS = "segment segmented curl curled jointed articulated appendage flexible"
UNIT_TERMS = "repeat repeated pair matching identical variation motif ornament pod housing module twin paired"
ROD_TERMS = "rod mast needle aerial antenna post wire lever spindle piston shaft vertical railings"
RAIL_TERMS = "rail handrail railing ladder rung handle grab pipe piping tube bar"
TIP_TERMS = "flare flared finial lip tapered cap dome spire point funnel stack chimney nozzle exhaust trumpet"
COLUMN_TERMS = "pillar leg piston column fluted pedestal flanged hydraulic strut"


def _terms(words):
    return catalog.tokens(words) | catalog.concepts(words)


def _colors(stock, ids):
    return sorted(set.intersection(*(set(stock.get(pid, ())) for pid in ids.split())))


def running_gear(words):
    """Separate coupled driving wheels from road tyres and incidental rails."""
    return bool(
        re.search(
            r"\b(?:locomotives?|steam (?:engines?|trains?)|driving wheels?|spoked drivers?|coupling rods?)\b",
            words.lower(),
        )
    )


_SCALE_CUES = (
    ("mudguard", "mudguard"),
    ("windscreen canopy cockpit glazing", "windscreen"),
    ("window", "window"),
    ("propeller rotor turbine", "propeller 6041 41530"),
    ("gear cog clockwork", "technic gear 3648 3649"),
    ("hinge joint articulated hinged", "hinge"),
    ("axle shaft", "technic axle"),
    ("arch arcade doorway", "arch"),
    ("lamp headlight light lens eye dish dial", "dish"),
    ("seat cockpit chair", "seat"),
    ("claw talon grip tooth", "claw"),
    ("wing feather wedge fin tapered", "wedge plate"),
    ("leaf plant flower foliage kelp seaweed", "plant leaves"),
    ("bracket sideways", "bracket"),
    ("slope curved rounded streamlined shell aerodynamic", "slope curved"),
)


def road_wheels(words):
    return not running_gear(words) and bool(
        _terms(words) & {"car", "vehicle", "truck", "lorry", "van", "racer", "tyre", "mudguard"}
        or re.search(r"\b(?:bus(?:es)?|(?:road|rolling|driven|front|rear) wheels?)\b", words.lower())
    )


def scale_queries(words):
    """Look up part families separately. One paint color cannot filter an entire brief."""
    terms = _terms(words)
    if running_gear(words):
        yield "train wheel 85489a"
    elif road_wheels(words):
        yield "tyre wheel 18977 92402"
        if "car" in terms:
            yield "windscreen"
    for triggers, query in _SCALE_CUES:
        if terms.intersection(triggers.split()):
            yield query


def driver_options(stock, *, drive=False):
    """Only suggest beam pitches and finishes shared by the parts on the same crank."""
    if not stock.get("85489a") or not all(0 in stock.get(p, ()) for p in ("3700", "3707", "3673")):
        return {}
    if drive and not all(0 in stock.get(p, ()) for p in ("32556", "47905", "3941", "87087")):
        return {}
    extra = " 32524 3062b 4032a" if drive else ""
    return {
        layout: colors
        for layout, pid in (((2, 6), "32524"), ((3, 5), "32525"), ((3, 6), "41239"), ((3, 7), "32278"))
        if (colors := _colors(stock, pid + extra))
    }


def driver_scales(studio, stock):
    def footprints(options, end_clearance):
        return [(count, pitch, (count - 1) * pitch + end_clearance) for count, pitch in options]

    if not (coupled := driver_options(stock)):
        return ""
    lo, hi = studio.lib.bounds("85489a.dat")
    diameter = float(hi[0] - lo[0]) / 20
    note = (
        f"Coupled spoked wheels use 85489a, diameter {diameter:g} studs, colors {stock['85489a']}. "
        "The 85489b and road tyres cannot take this mounting. Plan along Z. "
        "Static assemblies on track H15.5 plates. (axle count, pitch, depth) in studs. "
        f"Coupling beam W10 {footprints(coupled, 8)}."
    )
    if linked := driver_options(stock, drive=True):
        note += (
            f" For visible pistons and main rods prefer the complete linkage W12 plus clearance "
            f"{footprints(linked, 16)}. Reserve this before sizing the body."
        )
    return note


def driver_palette(options):
    preferred = [71, 179, 72, 0, 297, 4, 15]
    return " ".join(
        f"{n}x{pitch}={sorted(colors, key=lambda c: preferred.index(c) if c in preferred else 10 + c)[:8]}"
        for (n, pitch), colors in options.items()
    )


def axle_options(studio, stock):
    if 0 not in stock.get("2458", ()):
        return
    for rim, tyre, large, clearance in (("66727", "18977", False, 8), ("55981", "92402", True, 10)):
        if 0 in stock.get(tyre, ()) and stock.get(rim):
            lo, hi = studio.lib.bounds(tyre + ".dat")
            yield large, round(float(hi[0] - lo[0]) / 20, 2), clearance, stock[rim]


def arch_options(stock):
    for flush, ids in ((False, "62361 3023b 24309"), (True, "62361 93273 85984")):
        if colors := _colors(stock, ids):
            yield flush, colors


def axle_scales(studio, stock, scales):
    """Compare the same envelopes against each available wheel and its clear opening."""
    lines = []
    road = []
    for large, diameter, clearance, _ in axle_options(studio, stock):
        ratios = [
            (i, round(width / diameter, 1), round(depth / diameter, 1), height - clearance)
            for i, (width, depth, height) in enumerate(scales)
            if width >= 6 and depth >= 4 and height >= clearance
        ]
        lines.append(f"large={large} D={diameter:g} {ratios}")
        for i, _, _, _ in ratios:
            width, depth, height = scales[i]
            # Score proportions at actual body width for each envelope. For a
            # flared lip allow half a stud each side outside the nominal axle.
            crowns = [
                "h11 flush" if flush else "h13 raised"
                for flush, _ in arch_options(stock)
                if height >= (11 if flush else 13)
            ]
            if large and depth >= 12 and width >= 7 and crowns:
                fit = f"axle width {width - 1}, fairing lip to width {width}, {' or '.join(crowns)}"
            else:
                fit = f"axle width {width}"
            road.append((abs(width / diameter - 3), i, large, fit))
    if not lines:
        return ""
    if road:
        _, i, large, fit = min(road)
        lines.append(f"Closest to three diameters for a low road body: scale {i}, large={large}, {fit}")
    return (
        "For f.axle, (scale index, widths in tire diameters, lengths in tire diameters, "
        "plates above the tire clearance). Excludes impossible openings. "
        + " / ".join(lines)
        + ". For compact road vehicles consider width around three tire diameters. "
        "Adapt to the real subject and prioritize explicit sizes. Plan wheel openings and cabin together."
    )


def unit_tool(stock):
    """Offer only single-plate foundations. The final ledger checks all copies."""
    sizes = {(2, 1): "3023b", (2, 2): "3022", (3, 2): "3021", (4, 2): "3020", (6, 2): "3795", (4, 4): "3031"}
    available = [size for size, pid in sizes.items() if stock.get(pid)]
    if not available:
        return ""
    colors = _colors(stock, " ".join(sizes[size] for size in available))
    if not colors:
        # Restricted lots can have no shared color. Prefer a single
        # reliable example to implying every size has the same palette.
        available = available[:1]
        colors = _colors(stock, sizes[available[0]])
    tip = (
        "For repeated details define u=f.unit('name',w,d,base) once on its own w×d plate at h0. "
        "Use the same tools on u, building upward from h1. f.mount(u,x,z,h,a=0) places an intact copy "
        "on a studded deck at h, x,z minimum corner after yaw. Leave its volume clear. "
        "Nest with v=u.unit(...), u.mount(v,...). Reuse the same object. "
        f"Plate sizes (may swap) {available} colors {colors[:20]}."
    )
    if stock.get("87087"):
        tip += (
            " f.mount(u,x,z,h,a,wall=c) stands it on an outside wall. Local +Z goes UP, +H outward. "
            "x,z,h starts a wall strip w wide along +X (a=0/180) or +Z (90/270), "
            "height max(3,2.5*d) plates. Both ends get 87087 anchors, w>=2."
            f" Anchor c {sorted(stock['87087'])[:16]}."
        )
    return tip


def _bar_tools(terms, stock):
    rods = {size: _colors(stock, pid)[:22] for size, pid in [(3, "87994"), (4, "30374")] if stock.get(pid)}
    if not rods:
        return
    if terms.intersection(ROD_TERMS.split()) and stock.get("60897"):
        yield (
            "f.rod(x,z,h,a,length,color,base=0,drop=1) vertical 0.4-stud thin bar, one 60897 clip "
            "at integer x,z,h replaces a 1x1 plate, can grip from above or below. Bar is ONE stud "
            "outward (0 front,90 left,180 back,270 right), clear along full height for insertion. "
            "Bottom h-drop, top h-drop+2.5*length. Set drop in half plates 0.5..6 for 3L, "
            "0.5..8.5 for 4L. For fine tips use this instead of round bricks. Static decoration only. "
            f"Length to colors {rods}, clip base {_colors(stock, '60897')[:20]}."
        )
    if terms.intersection(RAIL_TERMS.split()) and stock.get("61252"):
        yield (
            "f.rail(x,z,h,a,length,color,base=0) horizontal 0.4-stud thin bar, one stud outward at "
            "h+0.75. Exact lengths 3,4 or 6..96 made from stocked bars. Two clips per bar replace "
            "its first and last plate at h. Runs along +X (+Z for 90/270). Keep one end clear for "
            "axial insertion. Static. "
            f"Length to colors {rods}, clip base {_colors(stock, '61252')[:20]}."
        )


def piston_caps(words, stock):
    if not _terms(words).intersection(COLUMN_TERMS.split()):
        return ""
    body = _colors(stock, "87087 87081 3941 4032a")
    if not body:
        return ""
    choices = []
    for cap, cap_brick, cap_tile in ((1, "", "98138"), (2, "14769", "")):
        rods = _colors(stock, "3062b 3003 " + cap_brick)
        trim = _colors(stock, "87081 4032a " + cap_tile)
        if rods and trim:
            choices.append(
                f"cap={cap} height>={15 + 3 * cap} leave {cap} stud(s) clear around head, "
                f"rod {rods[:15]} band {trim[:15]}"
            )
    if not choices:
        return ""
    return f" Optional side caps make a complete unit. Body {body[:15]}. " + ". ".join(choices)


def tip_tool(stock):
    """Expose only styles with a common color for every piece of each layer group."""
    choices = []
    for style, rows in TIPS.items():
        tones = []
        for group in range(max(i for _, _, i in rows) + 1):
            allowed = _colors(stock, " ".join(pid for pid, _, i in rows if i == group))
            if not allowed:
                break
            tones.append(allowed[:16])
        else:
            choices.append(f"{style} {sum(n for _, n, _ in rows)} plates {tones}")
    if not choices:
        return ""
    mounts = _colors(stock, "87087 4032a")
    sideways = (
        f" Optional a=0/90/180/270 on two adjacent side studs at h+3 with base color {mounts[:12]}. "
        "Projects one extra plate."
        if mounts
        else ""
    )
    return (
        "f.tip(x,z,h,style,color,trim,end=None,a=None,base=0) terminal on 2x2 deck, no top studs. "
        "Flare widens from narrow neck, cup has rounded lip, point narrows, dome is convex. "
        "Height and available colors in order [color, trim, optional end]. Set end for flare and cup. "
        + ", ".join(choices) + "." + sideways
    )


def linkage_tools(words, stock):
    terms = _terms(words)
    yield from _bar_tools(terms, stock)
    if terms.intersection(TIP_TERMS.split()) and (tools := tip_tool(stock)):
        yield tools
    if terms.intersection(SEAT_TERMS.split()):
        upholstery = _colors(stock, "85984 15068 87087 3069b")
        frame = _colors(stock, "3021 3020 3069b 3004 32028")
        if upholstery and frame:
            yield (
                "f.seat(x,z,h,color,base=0,a=0,depth=3,high=True) individual sculpted chair, curved "
                "sideways-built cushion, headrest. Footprint 2 wide by depth 3 or 4, faces -Z, yaw as f.part. "
                "Height 10 plates or 8 if high=False. Install on open floor before glazing. "
                f"Colors {upholstery[:22]}, base {frame[:22]}."
            )
    if terms.intersection(CONTROL_TERMS.split()):
        rims = _colors(stock, "16091 87087")
        base = _colors(stock, "3023b 3069b 18674")
        if rims and base:
            yield (
                "f.control(x,z,h,rim=0,base=71,a=0) real steering wheel on a small instrument panel. "
                "Fixed display. Reserve 2x3, 7 plates tall. First row is the support, wheel faces the "
                "operator seated just behind it at z+3 (when a=0). "
                f"Rim {rims[:20]}, base {base[:20]}."
            )
    if terms.intersection(LINK_TERMS.split()):
        body = _colors(stock, "61252 3024 3021 3022 3023b 60470a 63864 3069b")
        bands = _colors(stock, "63864 2412b")
        if body and bands and 71 in stock.get("87994", ()):
            cover = _colors(stock, "3710 24309 3623 50950 54200 2412b 15068")
            stripe = _colors(stock, "3020 3021 98138 3023b 63864")
            wall = set(body).intersection(_colors(stock, "3623 87087"))
            mount = (
                " At a tall wall with a 45 degree start, use a reinforced side mount "
                f"from h-1 to h+2. Wall body colors {sorted(wall)[:18]}."
                if wall
                else " Mount on top only. Side mount unavailable."
            )
            option = ""
            if cover and stripe:
                option = (
                    " Optional taper=coverColor for smooth rounded armor, four studs across the root tapering "
                    "to two. Leave 2 studs over outer bends. Best with first two angles [45,90]. "
                    f"Cover {cover[:20]}, use accent {stripe[:20]}."
                )
            yield (
                "f.links(x,z,h,a,angles,color,accent,pin=71,taper=None) slim articulated strip with alternating "
                "2- and 3-wide leaves, exposed crossbars and grille bands. Mount at a 3x1 edge at h "
                "(1x3 on sides), anchor height 2. First pivot 1 stud out, then 3 studs per link. "
                "1-6 ABSOLUTE angles in 45 degree steps from level, change <=45 each including first. "
                "0 extends outward, 90 down, -90 up. Keep shaft ends clear. Static detail, no loads. "
                f"Colors {body[:24]}, accent {bands[:24]}." + mount + option
            )
    if terms.intersection(COLUMN_TERMS.split()):
        body = _colors(stock, "3943b 87081")
        metal = _colors(stock, "18897 87081 3941 4032a 3003 87087 18674 98138 14769")
        accent = _colors(stock, "3069b 4032a 3062b 43898")
        if body and metal and accent:
            yield (
                "f.column(x,z,h,height,color,metal,accent,foot=4,style='stays',cap=2) segmented column "
                "with flanged foot, banded shaft and four projecting concentric side bosses. "
                "x,z = front left of the 4x4 shaft. Foot diameter 4 or 6, top 4x4 round at h+height. "
                "Support central four studs. Reserve 8x8 centered on shaft (space centers >=8). "
                "Height 24..42 plates step 3. Style 'stays' for paired rods, 'cone' for flared base, "
                f"'plain' for narrow stem. Cap diameter 2 or 3. Colors {body[:20]}, metal {metal[:20]}, "
                f"accent {accent[:20]}."
            )


@dataclass(frozen=True)
class Sample:
    terms: str
    call: str
    support: str = ""
    yaw: int = 32

    @property
    def snippet(self):
        return (self.support + "\n    " if self.support else "") + self.call

    @property
    def program(self):
        return "def design(f):\n    " + self.snippet


# All snippets are fixed here. No prompt, file content, or generated instruction
# can become part of a sample program. The fixture color scheme is illustrative.
SAMPLES = (
    Sample(
        "stripe stripes striped fairing curved hood bonnet contour hull taper fairings",
        "f.skin(0,0,2,[1,1,15,1,1,15,1,1],[(0,0.5),(3,3),(7,3),(10,0.5)])",
        "f.box(0,0,0,8,10,2,1)",
        50,
    ),
    Sample(
        "underside overhang mandible bill beak keel pontoon airfoil overhangs",
        "f.skin(0,0,8,[25,25],[(0,.5),(4,3),(8,3),(12,.5)],under=True)\n"
        "    f.skin(0,0,10,[25,25],[(0,.5),(4,3),(8,3),(12,.5)])",
        "f.box(0,0,0,2,18,2,72)\n    f.box(0,12,2,2,6,6,70)\n    f.box(0,0,8,2,17,2,0)",
        70,
    ),
    Sample(
        "panel relief armor door flank cladding side fairing",
        "f.relief(0,0,1,0,[1,15],[(0,0.5),(3,3),(6,0.5)],1)",
        "f.box(0,0,0,6,2,7,1)",
        42,
    ),
    Sample(
        UNIT_TERMS,
        "f.mount(u,0,0,1)\n    f.mount(u,3,0,1,180)",
        "f.box(0,0,0,5,2,1,72)\n    u=f.unit('pod',2,2,0)\n    u.part(15068,0,0,1,1)",
    ),
    Sample(TIP_TERMS, "f.tip(1,1,1,'flare',0,297,0)", "f.box(0,0,0,4,4,1,0)"),
    Sample(ROD_TERMS, "f.rod(1,0,6,0,3,179,0,drop=5.5)", "f.box(0,0,0,3,2,7,1)"),
    Sample(RAIL_TERMS, "f.rail(0,0,2,0,4,179,0)", "f.box(0,0,0,4,2,3,1)"),
    Sample(SEAT_TERMS, "f.seat(0,0,0,19,0,depth=4)"),
    Sample(CONTROL_TERMS, "f.control(0,0,0)", yaw=145),
    Sample(LINK_TERMS, "f.links(0,0,0,0,[45,90,90,45,0],72,15,taper=1)", yaw=53),
    Sample(COLUMN_TERMS, "f.column(0,0,0,27,1,72,15,6,'stays',3)"),
    Sample(
        "wing feather quill sweep vane fringe",
        "f.fan(0,0,34,0,[6,8,10],1,1,15,72,spread=True)",
        "f.box(0,0,2,4,3,32,72)",
    ),
    Sample(
        "gear clockwork transmission cog",
        "f.gears(2,0,9,0,[(24,71),(40,71)])",
        "f.box(0,0,0,11,3,18,72)",
    ),
    Sample(
        "driver driving crank connecting coupling piston crosshead",
        "f.drivers(2,12,4,3,5,drive=True)",
        "f.track(2,0,8,26)\n    f.box(3,1,5,6,24,3,0)\n    f.box(3,1,11,6,24,3,0)",
        73,
    ),
    Sample(
        "driver driving crank connecting",
        "f.drivers(0,4,4,3,6)",
        "f.track(0,0,8,20)\n    f.box(1,1,5,6,18,3,0)\n    f.box(1,1,11,6,18,3,0)",
        65,
    ),
    Sample(
        "mudguard tyre chassis fender",
        "f.axle(0,3,8,guard=1,curved=True)",
        "f.box(2,0,1,4,6,4,1)",
        60,
    ),
    Sample(
        "arch fairing wide wheel fender",
        "f.axle(0,4,10,large=True,fairing=1)",
        "f.box(2,0,2,6,8,4,1)",
        60,
    ),
    Sample(
        "windscreen glazing canopy cockpit",
        "f.visor(0,0,4,6,1,40,0)",
        "f.box(0,0,0,6,9,4,72)",
    ),
    Sample(
        "boiler fuselage barrel duct cylindrical",
        "f.barrel(0,0,2,6,10,1,bands=[(4,15)])",
        "f.box(2,0,0,2,10,2,72)",
        57,
    ),
    Sample(
        "timepiece clock watch",
        "f.optic(2,0,5,0,4,71,15,0,mark='clock')",
        "f.box(0,0,0,6,2,14,72)",
    ),
    Sample(
        "eye eyes iris pupil gaze",
        "f.optic(2,0,5,0,4,297,46,0,pupil=0)",
        "f.box(0,0,0,6,2,14,19)",
    ),
    Sample(
        "claws claw gripping talon talons tooth",
        "f.claw(1,0,6,0,15,0)",
        "f.box(0,0,0,3,3,6,72)",
    ),
    Sample(
        "sprig leaf foliage branch garden flowering flower bloom bud",
        "f.sprig(2,2,3,0,70,2,10,(4,14))",
        "f.box(0,0,0,5,5,3,70)",
        40,
    ),
    Sample(
        "propeller rotor turbine propulsion",
        "f.propeller(2,0,8,0,3,71,0)",
        "f.box(0,0,0,6,4,14,15)",
        25,
    ),
    Sample(
        "lens dial lamp headlight",
        "f.optic(2,0,5,0,4,71,43,0)",
        "f.box(0,0,0,6,2,14,72)",
    ),
    Sample(
        "cheek housing shoulder cladding fairing",
        "f.shell(0,0,2,0,6,4,1,15,0)",
        "f.box(0,0,0,6,2,13,72)",
    ),
    Sample(
        "medallion ear roundel shield disk disc",
        "f.medallion(1,0,6,0,6,1,15,72)",
        "f.box(0,0,0,4,2,15,72)",
    ),
)


def _preview(studio, sample, compile_program):
    try:
        groups = sections(systems.run_guest(studio, compile_program(sample.program)))
        task = assembly.check_task(studio, [], groups, "sample")
        parts = task.parts
        require_braces(studio, parts)
        spans = dimensions.spans(studio.lib, parts)
        bounds = [(min if j in (0, 1, 4) else max)(u.bounds[j] for u in task.units) for j in range(6)]
        picture = render(
            studio.lib,
            parts,
            yaw=sample.yaw,
            pitch=18,
            width=240,
            showcase=True,
            glazing=True,
        )
    except (KeyError, ValueError, TimeoutExpired):
        return None
    return f"{sample.snippet} {bounds} ({len(parts)} parts)", picture, spans


def _space(spans, scales):
    """Compare component plus supports to each proposed size, including a possible X/Z exchange."""
    if not scales:
        return ""
    width, depth, height = (spans[axis][0] for axis in ("width", "depth", "height"))
    matches = []
    for i, (x, z, h) in enumerate(scales):
        for u, v, turn in ((x, z, ""), (z, x, " swap_xz")):
            if u * 20 >= width and v * 20 >= depth and h * 8 >= height:
                spare = (int(u - width / 20), int(v - depth / 20), int(h - height / 8))
                matches.append(f"{i}{turn} {spare}")
                break
    if not matches:
        return " No proposed size contains the full example as drawn."
    return " Spare W,D,H in each fitting scale: " + " / ".join(matches)


def cards(refs, words, tools, compile_program, *, scales=None):
    """Combine three relevant, available examples into one image. Reuse across calls."""
    terms = _terms(words)
    features = _terms(" ".join(f["feature"] for f in refs.features))

    def relevance(sample):
        targets = sample.terms.split()
        return 3 * len(features.intersection(targets)) + len(terms.intersection(targets))

    ranked = sorted(SAMPLES, key=relevance, reverse=True)
    shown = []
    seen = set()
    for sample in ranked:
        if not relevance(sample):
            break
        helper = sample.call.partition("(")[0]
        if helper in seen or helper + "(" not in tools:
            continue
        if sample not in refs.previews:
            refs.previews[sample] = _preview(refs.studio, sample, compile_program)
        if preview := refs.previews[sample]:
            shown.append(preview)
            seen.add(helper)
        if len(shown) == 3:
            break
    if not shown:
        return []
    sheet = Image.new("RGB", (len(shown) * 240, 240), (243, 244, 247))
    lines = [
        (
            "Measured technique examples left to right, each at its own scale. "
            "Coordinates include supports, studs and overhangs [minX,minZ,maxX,maxZ,minH,maxH]. "
            "Adapt colors and positions to the request. Check new combinations in context."
        )
    ]
    for i, (snippet, picture, spans) in enumerate(shown):
        lines.append(snippet + _space(spans, scales))
        sheet.paste(picture, (240 * i + (240 - picture.width) // 2, (240 - picture.height) // 2))
    return [text("\n".join(lines)), encode_image(sheet)]
