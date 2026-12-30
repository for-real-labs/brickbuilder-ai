"""Build offline construction studies from the public Pip Standard registries.

Run from backend with PYTHONPATH=. and LDRAW_DIR set. Never read generation storage.
The production worker reads only data, never Python from a donor or customer.
"""

import json
import re
from collections import Counter, defaultdict
from dataclasses import replace
from functools import cache, lru_cache
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np

from pip_agent import examples, vehicle_models
from pip_agent.app import Workbench
from pip_agent.examples.full_vehicle import BRACED_SIAN, EXAMPLES, load_vehicle
from pip_agent.examples.vehicle_accessories import workshop_options
from pip_agent.helpers import HELPERS
from pip_agent.kit import Kit, KitError
from pip_agent.palette import nearest_color
from pip_agent.recipes import CATALOG, script_with_recipes
from pip_agent.recipes.memory import KEYWORDS
from pip_agent.sandbox import execute_script
from pip_agent.stock import StockedParts
from pip_premium_chatgpt.engine import brickwith, build, ldraw, render
from pip_premium_chatgpt.engine.catalog import db
from pip_premium_chatgpt.engine.parts import APPROVED, NAMED, rectangles, standard
from pip_premium_chatgpt.engine.paths import REF

ROOT = Path(__file__).resolve().parents[1]
STANDARD = ROOT / "pip_agent"


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


@lru_cache(maxsize=1)
def bench():
    return Workbench.open(
        {"ldraw_dir": None, "catalog_path": None, "open_palette": False, "max_parts": 8000}
    )


def new_kit():
    b = bench()
    return Kit(b.library, b.shapes, b.palette, b.finder)


def instances(rows):
    return [
        ldraw.Instance(
            p.part.removesuffix(".dat"),
            int(p.color),
            np.array(p.position),
            np.reshape(p.matrix, (3, 3)),
            p.module,
        )
        for p in rows
    ]


def sample(helper, style):
    # One measured fixture per style. No virtual ground or unverified mounting
    # parts in the sample. The designer gets its dimensions and mounting needs.
    options = {
        "wall": {"length": 12, "height": 18},
        "railing": {"length": 12},
        "deck": {"width": 12, "depth": 8},
        "wheels": {"width": 6},
    }
    for width, depth in [(12, 8), (8, 8), (16, 12), (10, 10)]:
        kit = new_kit()
        kwargs = (
            {"width": width, "depth": depth}
            if helper.name == "roof"
            else options.get(helper.name, {})
        )
        try:
            helper.build(kit, 0, 0, 0, style=style, **kwargs)
            return instances(kit.build.placements)
        except KitError as exc:
            if helper.name != "roof":
                raise
            problem = exc
    raise problem


def from_public_script(script):
    kit = new_kit()
    execute_script(script, kit)
    return instances(kit.build.placements)


@cache
def replacement(number):
    stock = donor_stock()
    # These decorative round tiles have embedded artwork. Only the unprinted
    # base is orderable. Other stickers and custom meshes are never placed.
    if number in {"bbv-10252-1-89", "bbv-10252-1-90"}:
        return "98138"
    if number == "87580":
        return "18674"  # center stud at the same height, round corners
    return stock.find(number) or stock.similar(number)


@cache
def donor_stock():
    b = bench()
    return StockedParts(b.library, b.shapes, b.palette)


def stocked_excerpt(parts):
    """Adapt public, advisory geometry only. Reviewed builds must pass as submitted."""
    b = bench()
    for p in parts:
        if b.palette.allows(p.part, p.color):
            yield p
        elif p.part in {"11211", "99207", "99781", "93606", "11477"}:
            yield from brickwith.expand(p)
        elif p.part == "99780":
            for x in (-10, 10):
                yield replace(
                    p,
                    part="36840",
                    xyz=p.xyz + p.matrix @ [x, 0, 0],
                    color=nearest_color(b.library, b.palette, "36840", p.color),
                )
        elif number := replacement(p.part):
            color = nearest_color(b.library, b.palette, number, p.color)
            if color is not None:
                xyz, matrix = donor_stock().placed(p.part, number, p.xyz, p.matrix)
                yield replace(p, part=number, color=color, xyz=np.asarray(xyz, float),
                              matrix=np.asarray(matrix, float).reshape(3, 3))


# Describe the interface to the host, including dimensions or clearance
# requirements. A Standard API name must never become a workshop command.
STYLES = {
    "tree": (
        "woodland",
        "tree trunk foliage canopy branch",
        "Leave space around the two-stud trunk. Stagger the branch levels and vary the canopy outline.",
    ),
    "roof": (
        "architecture",
        "roof pitch eaves ridge",
        "Seat both eaves on opposed wall rails. Carry the pitch to a tied ridge and check the overhang.",
    ),
    "wall": (
        "architecture",
        "wall facade masonry",
        "Stagger the vertical joints, reserve the openings, and bridge both jambs with a lintel.",
    ),
    "window": (
        "architecture",
        "window glazing panes",
        "Match the opening to the frame. Reserve depth for the pane, then tie the frame into the wall.",
    ),
    "door": (
        "architecture",
        "door entrance doorway",
        "Match jamb spacing and lintel height to the frame. Leave room for the panel at the sill.",
    ),
    "arch": (
        "architecture",
        "arch archway span",
        "Support both spring points on equal piers, then tie the span into the course above.",
    ),
    "deck": (
        "architecture",
        "porch deck veranda platform",
        "Bridge the supports with overlapping floor plates. Leave the stair landing and railing anchors exposed.",
    ),
    "stairs": (
        "architecture",
        "stairs steps staircase tread",
        "Set the total rise first. Repeat a consistent tread depth from the landing down to firm ground.",
    ),
    "railing": (
        "architecture marine",
        "rail railing balustrade",
        "Space stanchions along exposed edge studs. Tie adjacent posts together and leave a clear entrance.",
    ),
    "wheels": (
        "car",
        "wheels tires axle",
        "Measure the carrier and both sidewalls. Seat the axle before closing body panels and leave rotation clearance.",
    ),
    "windscreen": (
        "car",
        "windscreen windshield glass",
        "Fit glazing to a clear studded sill and place the header at its actual height. Leave side clearance for pillars.",
    ),
    "seats": (
        "car",
        "seat seats upholstery cabin interior",
        "Reserve backrest depth, align the driver's seat to the wheel and keep a gap for the console.",
    ),
    "chassis": (
        "car",
        "chassis wheelbase frame axle",
        "Choose axle spacing and track before building the floor. Bridge both carriers and keep tires clear.",
    ),
    "vehicle_fitting": (
        "car marine rail flight",
        "vent intake fitting grille louver",
        "Expose mounting studs on a supported panel. Keep vents clear of glass, hatches and moving hardware.",
    ),
    "furniture": (
        "architecture household",
        "furniture furnishing interior",
        "Work out the footprint and seating level before closing the room. Keep the base attached to floor studs.",
    ),
    "plant": (
        "woodland",
        "plant bloom flowers leaves",
        "Anchor the stem first. Leave clearance around the petals and vary the height beside taller foliage.",
    ),
    "lamp": (
        "architecture household",
        "lamp lantern light",
        "Anchor the post, center the translucent light over it and keep a supported cap.",
    ),
    "chimney": (
        "architecture",
        "chimney stack flue",
        "Carry the stack down to stable supports. Reserve the roof opening and tie the cap across the top.",
    ),
    "column": (
        "architecture",
        "column pillar post",
        "Keep the shaft centered between the studded plinth and the capital that supports the next span.",
    ),
}

# Each recipe's transferable construction rule and the visible or mechanical
# reason to use it. Use Standard's names and aliases for discovery only.
RECIPES = {
    "attached diorama details": (
        "figure fauna bird architecture",
        "Find a real exposed stud behind the prop, hair or feather. Extend a hidden bracket from the load-bearing core and test that group before repeating.",
        "Keeps small details seated instead of floating beside the surface.",
    ),
    "bird driver": (
        "bird car",
        "Build the cockpit around a studded passenger seat. Seat the bird's tapered torso first and reserve head, beak and wing clearance before adding the wheel and glass.",
        "A recognizable driver fits below the windshield line without overlapping the controls.",
    ),
    "cable splice": (
        "bridge",
        "Align adjoining cable segments along one axis. Reserve the length occupied by the sleeve and verify insertion depth from both ends at the actual angle.",
        "Makes a continuous upper cable without double-occupying the splice.",
    ),
    "engine compartment": (
        "car marine rail",
        "Group cooling intakes and service hatches at the powerplant. Use a recessed dark backing and short repeating grilles beside the funnel or engine cover.",
        "Gives a powered vehicle readable machinery without scattering vents across unrelated panels.",
    ),
    "hinged plane": (
        "architecture flight fauna household",
        "Seat two coaxial hinges on a four-stud ledge, tie the moving leaves into one stiff panel and check its corners at the target pitch.",
        "A single inclined plane avoids stair-stepping and holds both sides at the same angle.",
    ),
    "light aircraft": (
        "flight",
        "Match one centerline through the motor, cabin and high wing. Bridge the wing roots across the cabin. Pair the floats around the keel and check propeller clearance.",
        "Independent motor, pontoon and airfoil supports preserve a light fuselage.",
    ),
    "molded skull": (
        "car figure",
        "Use one supported ornament stud. On an even grille use a centered jumper on the exposed trim support, then clear the surrounding slopes.",
        "A centered skull stays in the grille plane with clearance for the hood.",
    ),
    "open cockpit": (
        "car",
        "Start with a rolling six-by-24-stud roadster footprint. Seat the driver and steering column between the sills before adding the low screen and rear fairing.",
        "The open cabin keeps usable driver clearance above a continuous floor.",
    ),
    "pinned hanger": (
        "bridge",
        "Measure from the main cable to an exposed deck stud. Offset the foot half a stud, fit a hanger of the correct length and test both pin connections before mirroring.",
        "Each vertical suspender physically reaches both the deck and the cable.",
    ),
    "pinned pylon": (
        "bridge architecture",
        "Measure pin centers at the mast and pier. Use a 5-12-13 lower brace and paired 6-8-10 upper stays. Keep the joints accessible during assembly.",
        "The triangulated support braces the cantilever without forcing a pin into alignment.",
    ),
    "polar class cutter": (
        "marine",
        "Use the 52-stud cutter study for the relative stations of the swept ice bow, bridge, exhaust, open working deck and aircraft platform. Build up from a continuous waterline.",
        "The deck arrangement distinguishes an icebreaker from a cargo ship.",
    ),
    "sculpted diorama figures": (
        "figure fauna",
        "Block the pose with a connected spine and hips, offset the limbs and layer hair, clothing and held props on anchored offsets. Check the silhouette from behind.",
        "Preserves likeness and separation between small figures.",
    ),
    "suspension span": (
        "bridge",
        "Locate deck and tower pins first. Mirror a sagging cable run across the roadway, spacing vertical suspenders from the actual deck anchors. Check one complete bay first.",
        "Twin catenaries and aligned hangers distinguish a suspension span from diagonal stays.",
    ),
    "swept wings": (
        "fauna",
        "Tie both shoulders into a transverse beam. Place the wing hinges on matched axes and overlap the tapered membrane panels on ribs. Leave clearance at the root.",
        "A wide dragon or bat wing reads as a thin continuous surface with a supported sweep.",
    ),
    "waterline bow": (
        "marine",
        "Narrow the keel with paired inverted slopes, step out to a rounded waterline and bridge the seams with long deck plates. Match the corner radii across adjacent courses.",
        "A curved bow and stern flow into the sides without a vertical square end.",
    ),
    "wheel arch": (
        "car",
        "Measure the tire envelope at the axle, including both sidewalls. Support the projecting guard from the chassis, then seat a handed slope on its ledge and blend the crown into the hood.",
        "A raised fender lip clears the tire and continues the shoulder curve.",
    ),
}

# Trusted component fixtures from the public recipe tests and construction memory.
FIXTURES = {
    "attached diorama details": {
        "hidden prop seat": "arc_seat(place('3020',2,0,0,0),0,1,0,14,True)"
    },
    "sculpted diorama figures": {"sideways face detail": "front_face_detail(0,0,0,19,0)"},
    "pinned hanger": {
        "deck hanger": """
c=place_ldu('3708',0,(50,-192,0),(0,1,0,0,0,1,1,0,0))
d=place_ldu('3023b',4,(60,0,0))
assert pinned_hanger(c,d,(50,-192,0),(0,1),12,(60,0,0))
"""
    },
    "cable splice": {
        "cable coupling": """
a=place_ldu('3737',4,(50,0,0),(0,1,0,0,0,1,1,0,0))
b=place_ldu('50451',4,(50,0,260),(0,1,0,0,0,1,1,0,0))
assert cable_splice((a,(50,0,0),(0,1),10),(b,(50,0,260),(0,1),16),1)
"""
    },
    "suspension span": {"main cables": "mainlines(8,56,0)"},
    "engine compartment": {"radiator bank": ""},
    "molded skull": {
        "skull ornament": "mount_skull(place_ldu('15573',1,(60,-112,50)), (60,-112,50))"
    },
    "wheel arch": {
        "projecting fenders": """
carrier=place_ldu('18975',72,(0,-16,0))
for side in (-1,1):
    turn=(0,0,-side,0,1,0,side,0,0)
    pin=place_ldu('3749',19,(40*side,-6,0),(side,0,0,0,1,0,0,0,side))
    rim=place_ldu('18976',0,(50*side,-6,0),turn)
    tire=place_ldu('18977',0,(56*side,-6,0),turn)
    require_joints(carrier,pin,rim,tire)
    wheel_arch(carrier,(0,-6,0),side)
"""
    },
    "light aircraft": {
        "radial motor": "radial_motor(0,24,1)",
        "pontoons": "float_gear(0,0,0)",
        "high wing": "high_wing(0,41,9,braces=False,roundels=True)",
    },
    "swept wings": {"paired wing beam": "place('3020',2,8,0,0)\nskywings(10,1,0)"},
    "hinged plane": {"panel": "place('3020',2,0,0,0)\nf=hinged_plane(0,1,0)\nf('3710',2,1.5,1,2)"},
    "open cockpit": {"roadster": "open_roadster(0,0,0)"},
    "waterline bow": {
        "compact prow": "compact_bow(0,0,0)",
        "flared prow": "waterline_bow(0,0,0)",
        "lattice mast": "lattice_mast(0,0,0)",
        "inclined boom": "inclined_boom(0,0,0)",
        "open gallery": "open_gallery(0,0,0)",
        "porthole wall": "porthole_wall(0,0,0,12,1)",
        "glazed wheelhouse": "glazed_wheelhouse(0,0,0)",
        "winged bridge": "winged_bridge(0,0,0)",
        "deck plaque": "deck_plaque(0,0,0)",
        "deck funnel": "deck_funnel(0,0,0)",
        "ice surround": "ice_surround(0,0,0,16,16,10)",
        "deckhouse": "working_deckhouse(0,0,0)",
        "rescue launch": "rescue_launch(0,0,0)",
        "paired derricks": "paired_derrick_deck(0,0,0)",
        "stern flight deck": "stern_flight_deck(0,0,0)",
        "radar mast": "radar_mast(0,0,0)",
        "sloped forecastle": "sloped_forecastle(0,0,0,4,72)",
        "working hull": "working_hull(0,0,0)",
    },
}


def inventory(parts):
    return dict(Counter(p.part for p in parts).most_common())


def excerpt(parts):
    # A dispersed sample of a large assembly often contains no connection at
    # all. Prefer the neighborhood of a distinctive part, keeping original IDs.
    geometry = parts
    sizes = np.ptp(ldraw.bounds(geometry), axis=0)
    center = ldraw.bounds(geometry).sum(axis=0) * 0.5
    ranks = sorted(
        range(len(parts)),
        key=lambda i: (
            parts[i].part not in APPROVED,
            parts[i].part
            in {"3001", "3002", "3003", "3004", "3005", "3020", "3021", "3022", "3023b", "3024"},
            np.linalg.norm(parts[i].xyz - center),
        ),
    )
    pivot = parts[ranks[0]].xyz
    order = sorted(range(len(parts)), key=lambda i: np.linalg.norm(parts[i].xyz - pivot))[:14]
    sites = []
    for i in order:
        p = geometry[i]
        studs = ldraw.geometry(p.part).studs
        for stud in studs[:2]:
            xyz = p.xyz + p.matrix @ stud[:3]
            sites.append([i, *np.round(np.r_[xyz, p.matrix @ stud[3:]], 3).tolist()])
        if len(sites) >= 6:
            break
    return {
        "dimensions_ldu": np.round(sizes, 2).tolist(),
        "placements": [p.line() for p in parts],
        "sample": sorted(order),
        "studs_index_xyz_normal": sites[:6],
    }, geometry


class Book:
    """Self-contained reference bundle with stable entries and no user file paths."""

    def __init__(self, name):
        self.name = name
        self.records = {}
        self.files = {}

    def add(
        self,
        key,
        kind,
        domains,
        feature,
        shape,
        how,
        benefit,
        *,
        source,
        parts=(),
        author="BrickBuilder",
        license="MIT",
        **attributes,
    ):
        if key in self.records or slug(key) != key:
            raise ValueError(f"Duplicate or invalid study {key}")
        row = dict(
            id=key,
            kind=kind,
            domains=domains.split(),
            feature=feature,
            shape=shape,
            how=how,
            benefit=benefit,
            source=source,
            author=author,
            license=license,
            **attributes,
        )
        stock = db("available")
        visual = row.get("visual_only")
        stocked = [p for p in parts if str(p.color) in stock.get(p.part, {})]
        if not visual and len(stocked) != len(parts):
            raise ValueError(f"Unstocked part or finish in {key}")
        if set(row.get("parts_list", [])) - stock.keys():
            raise ValueError(f"Unknown part in {key}")
        if parts:
            picture = render.render(parts, "angle", 360 if kind == "model" else 256, threads=1)
            buffer = BytesIO()
            picture.save(buffer, "WEBP", quality=84)
            self.files[key + ".webp"] = buffer.getvalue()
            if visual:
                # Only images and stocked search IDs reach the designer. The LDR stays separate.
                row.update(parts=list(inventory(stocked)), source_count=len(parts))
                self.records[key] = row
                return
            info, _ = excerpt(parts)
            self.files[key + ".json"] = json.dumps(info, separators=(",", ":")).encode()
            row.update(
                count=len(parts),
                parts=list(inventory(parts)),
                dimensions_ldu=info["dimensions_ldu"],
            )
        self.records[key] = row

    def save(self, directory=None):
        path = (directory or REF / "portfolio") / f"{self.name}.zip"
        path.parent.mkdir(exist_ok=True)
        self.files["index.json"] = json.dumps(self.records, ensure_ascii=False).encode()
        with ZipFile(path.with_suffix(".tmp"), "w") as archive:
            for name, data in sorted(self.files.items()):
                archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
        path.with_suffix(".tmp").replace(path)
        print(self.name, Counter(r["kind"] for r in self.records.values()), path.stat().st_size)

    def assembly(self, key, domains, title, tags, note, parts, *, groups=None, **credit):
        self.add(
            key,
            "model",
            domains,
            title,
            tags,
            note,
            "Use the measured proportions and supports.",
            parts=parts,
            **credit,
        )
        by_label = defaultdict(list)
        for p in parts:
            by_label[p.section or "main"].append(p)
        if groups is None:
            groups = {
                label: ([label], label, note)
                for label in by_label
                if len(by_label[label]) < len(parts)
                and slug(label) not in ("main", "model")
                and not re.fullmatch(r"(?:submodel-)?[\d-]+", slug(label))
            }
        for label, (sections, terms, lesson) in groups.items():
            subset = [p for p in parts if p.section in sections]
            if not subset or set(sections) - by_label.keys():
                raise ValueError(
                    f"Missing section in {key}/{label}: {set(sections) - by_label.keys()}"
                )
            self.add(
                f"{key}-{slug(label)}",
                "section",
                domains,
                terms.replace("-", " "),
                title,
                lesson,
                f"Study the {label} in {title}.",
                parts=subset,
                parent=key,
                section=label,
                **credit,
            )


def lua_fixture(parts):
    """Only expose Lua when every actual pose can be expressed and reconstructed exactly.

    Standard uses the outside edge as zero. Workshop places the first stud at
    zero. Apply that half-stud translation to the entire module once.
    """
    if not all(p.part in APPROVED for p in parts):
        return []
    names = {number: label for label, number in NAMED.items()}
    shapes = {value: key for key, value in rectangles().items()}
    target = [replace(p, xyz=p.xyz - [10, 0, 10]) for p in parts]
    commands = []
    for p in target:
        for direction in ("B", "R", "F", "L"):
            rect = shapes.get((p.part, direction))
            if not rect and p.part not in names:
                continue
            origin = standard(p.part, 0, 0, 0, p.color, direction)
            if not np.array_equal(origin.matrix, p.matrix):
                continue
            offset = (p.xyz - origin.xyz) / [20, -8, 20]
            if not np.allclose(offset, offset.round()):
                return []
            x, y, z = map(int, offset.round())
            if rect:
                kind, w, d = rect
                commands.append([kind, x, z, y, w, d, p.color])
            else:
                commands.append(["piece", names[p.part], x, z, y, p.color, direction])
            break
        else:
            return []
    try:
        placed, _ = build.Plan(commands).compile()
    except (ValueError, KeyError):
        return []
    if Counter(p.line() for p in placed) != Counter(p.line() for p in target):
        return []
    return [f"{call}({','.join(map(json.dumps, params))})" for call, *params in commands]


def style_mount(helper, style, domain, how):
    # A single Standard helper can mix doors for houses, trains and cars.
    if helper == "door" and style.split("_")[0] == "car":
        return (
            "car",
            "Fit the handed door to the sill between the wheel arches. Check clearance at the pillar.",
        )
    if helper in ("door", "window") and style == "train":
        return (
            "rail",
            "Fit the opening to the railcar side and bridge the frame with a continuous header.",
        )
    if helper == "window" and style == "plane":
        return (
            "flight",
            "Fit the pane into its frame and maintain the fuselage curvature on both sides.",
        )
    return domain, how


def add_styles(book):
    for name, helper in HELPERS.items():
        domain, feature, how = STYLES[name]
        # A shared anchor that is also a style label would make "deck",
        # "veranda" and "porch" identical after tokenization.
        from pip_premium_chatgpt.engine.techniques import words

        variants = set().union(*(words(s) for s in helper.styles))
        common = " ".join(t for t in feature.split() if not words(t) & variants)
        for style in helper.styles:
            parts = sample(helper, style)
            label = style.replace("_", " ")
            note = (helper.notes or {}).get(style, "")
            title = f"{name.replace('_', ' ')} / {label}"
            mount, instructions = style_mount(name, style, domain, how)
            book.add(
                f"style-{slug(name)}-{slug(style)}",
                "style",
                mount,
                f"{name.replace('_', ' ')} {common} {label}",
                f"{title} {note}".strip(),
                instructions,
                f"Use the {label} profile for this {name.replace('_', ' ')}.",
                parts=parts,
                family=f"standard-{name}",
                source=f"pip_agent/helpers/{helper.build.__module__.split('.')[-1]}.py",
                style=style,
                helper=name,
                lua=lua_fixture(parts),
            )


def add_recipes(book):
    for key, recipe in CATALOG.items():
        label = key.removesuffix(" recipe")
        domain, how, benefit = RECIPES[label]
        slug_id = f"recipe-{slug(label)}"
        origin = "pip_agent/recipes/" + label.replace(" ", "_") + ".py"
        tags = KEYWORDS[label]
        fixtures = FIXTURES.get(label, {})
        if recipe.starter:
            fixtures = {label: recipe.starter}
        for name, code in fixtures.items():
            src = (
                script_with_recipes(f"# include: {key}\n{code}", [key])
                if recipe.interface
                else recipe.code + "\n" + code
            )
            parts = from_public_script(src)
            book.assembly(
                "worked-" + slug(name),
                domain,
                name,
                tags,
                how,
                parts,
                source=origin,
                component=not recipe.starter,
                recipe=slug_id,
            )
        ids = sorted(set(re.findall(r"""["'](\d{3,6}[a-z]?)["']""", recipe.code)))
        ids = [number for number in ids if bench().palette.colors_for(number)]
        book.add(
            slug_id,
            "recipe",
            domain,
            f"{label} {tags}",
            " ".join(recipe.description.split())[:210],
            how,
            benefit,
            source=origin,
            family=slug_id,
            parts_list=ids,
            studies=["worked-" + slug(n) for n in fixtures],
        )


def add_examples(book):
    for vehicle in (*EXAMPLES, BRACED_SIAN):
        donor = load_vehicle(vehicle)
        title = vehicle.title
        tags = " ".join((*vehicle.aliases, *vehicle.description_aliases, vehicle.description))
        original = instances(donor.rows)
        parts = list(stocked_excerpt(original))
        note = vehicle.description or title
        if any(not bench().palette.allows(p.part, p.color) for p in original):
            note += " Brickwith adaptation. Study the stocked portions only. Some details are omitted."
        book.assembly(
            "car-" + vehicle.set_id,
            "car",
            title,
            tags,
            note,
            parts,
            source_count=len(original),
            source=f"pip_agent/examples/vehicles/{vehicle.set_id}.mpd",
            author=donor.credit or "See the source MPD",
            license="CC BY 4.0" if donor.cc_by_4 else "See the source MPD and vehicles/README.md",
        )
        for number, option in workshop_options(donor, bench()).items():
            plan = option.apply(
                donor, {"remove_ids": [], "remove_sections": [], "colors": {}, "add": []}
            )
            added = [
                ldraw.Instance(p["part"], p["c"], np.array(p["xyz"]), np.reshape(p["mat"], (3, 3)))
                for p in plan["add"]
            ]
            anchor = getattr(option, "support", getattr(option, "anchor", None))
            support = [] if anchor in plan["remove_ids"] else instances([donor.rows[anchor]])
            parent = "car-" + vehicle.set_id
            book.add(
                f"{parent}-fitting-{number}",
                "section",
                "car",
                option.kind,
                title,
                getattr(
                    option,
                    "description",
                    "Fit the accessory in the support's local frame. Check the landing studs and trim clearance.",
                ),
                "Keeps the fitting aligned on inclined bodywork.",
                parts=support + added,
                parent=parent,
                section=option.kind,
                source="pip_agent/examples/vehicles/car-fittings.json",
                author=donor.credit or "BrickBuilder",
                license="See the source MPD and vehicles/README.md",
            )
    for model in vehicle_models.MODELS:
        book.assembly(
            "ship-" + model.id,
            "marine",
            model.title,
            " ".join(model.subjects),
            "Study the hull taper, deck stations and the profile of the superstructure.",
            instances(vehicle_models.parts(model.id)),
            source=f"pip_agent/data/vehicle_models/{model.id}.ldr",
        )
    for entry in examples.entries():
        e = examples.load(entry.id)
        book.assembly(
            "sample-" + slug(entry.id),
            "marine" if entry.set == "ships" else "car",
            entry.title,
            entry.keywords,
            "Match the radius across courses. Bridge plate seams before tapering the ends."
            if entry.set == "ships"
            else "Match the fender radius to the wheel and taper the rear fins.",
            from_public_script(e.script),
            source=f"pip_agent/examples/library/{entry.id}.py",
            author=e.author,
            license=e.licence,
        )
    book.assembly(
        "standard-lakehouse",
        "architecture",
        "Lakehouse with porch and garage",
        "siding porch stairs trees cabin windows roof",
        "Raise the entrance above the terrain and carry the trim across openings. Tie the porch back to the floor.",
        from_public_script((STANDARD / "examples/lakehouse.py").read_text()),
        source="pip_agent/examples/lakehouse.py",
    )


def standard_book():
    book = Book("standard")
    add_styles(book)
    add_recipes(book)
    add_examples(book)
    book.save()


if __name__ == "__main__":
    standard_book()
