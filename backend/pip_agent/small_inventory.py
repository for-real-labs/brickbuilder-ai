"""Complete, measured catalog for building from a small bin of bricks."""

from .catalog import PartFinder
from .ldraw import LDrawLibrary
from .palette import Palette
from .prompts import ASSEMBLY, REPAIR, lean_system_prompt, part_facts
from .shape import ShapeLibrary

MAX_LOTS = 80
MAX_SPEND = 0.30
MAX_ROUNDS = 8

BRIEF = (
    "Treat this as a miniature sculpture challenge. Silently compare two different profiles you can make with "
    "this stock. Pick the one people can name instantly in silhouette. If the request is open, invent a "
    "playful subject around two unexpected part uses. Avoid defaulting to a house, shop or shrine just "
    "because door parts have fitting notes.\n\nReserve the requested parts and their actual mounts first. "
    "Sketch the proportions around them. Build one compact connected core, then add visibly separate features "
    "in pairs. Use a dominant body color, one accent, and a deliberate contour using slopes, curves, "
    "overhangs and negative space. Keep display plates off animals, people and vehicles unless requested. "
    "Hide structural plates inside the body. Give a creature visible feet, an expressive forward-facing head, "
    "a distinctive profile like ears or a beak, and a smaller tail. For insects, show a distinct head, "
    "abdomen and legs clear of the wings. Buildings need side walls and roof depth. Make requested stairs "
    "lead directly to a landing you can enter, visible from the same angle as the entrance.\n\nInspect the "
    "rendered silhouette and fix the biggest visual problem first. Keep working features through repairs. "
    "Trade away optional detail to keep the defining parts in their requested roles. Describe substitutions "
    "honestly. Finish once the report is clean and the design reads clearly."
)

NOTES = {
    ("42205", "80683"): (
        "Double doors: f=place('42205',frame_color,x,y,z,rot=180) spans 6x1 studs and 18 plates. Call "
        "inset('80683',leaf_color,f) once per leaf. The two hinges are assigned automatically. To open a leaf "
        "outward 90 degrees use inset('80683',leaf_color,f,opened=True)."
    ),
    ("22885", "42205", "80683"): (
        "For hinged wings or a horizontal lid, use the actual doors. Mount a horizontal frame behind a "
        "support brick with place('22885',color,x,y,z,rot=180), then "
        "f=place_ldu('42205',frame_color,(20*x+20,-8*y-30,20*z+164),(-1,0,0,0,0,-1,0,-1,0)). It spans x-2 to "
        "x+4 from z+1 to z+8.2. Keep the area underneath below y+2. Hang the two panels with inset as above, "
        "opened=True for raised wings."
    ),
    ("87580",): (
        "A 2x2 jumper 87580 fits on a normal 2x2 stud grid. Its one top stud is at the center between cells."
    ),
    ("28466",): (
        "28466 needs 6x6 clear studs and rises 12 plates. At rot=0 its first step runs along +X at the low-Z "
        "edge and the landing runs along +Z at the low-X edge. Meet a raised floor beside it."
    ),
    ("32952", "34172"): (
        "Forward-facing bowls: place('32952',brick_color,x,y,z) then "
        "place_ldu('34172',bowl_color,(20*x+10,-8*y-30,20*z),(1,0,0,0,0,-1,0,1,0)) on the upper front stud. "
        "Keep centers at least two studs apart. Leave bowls empty."
    ),
    ("2423",): (
        "Mount a leaf on stud cell x,z at surface height y with "
        "place_ldu('2423',color,(20*x+10,-8*y-8,20*z)). Allow three studs toward -Z and one either side."
    ),
    ("4286",): (
        "4286 facing front spans 1x3 with one high stud at the back. Facing left spans 3x1 with the stud at "
        "right."
    ),
}


def fits(palette: Palette) -> bool:
    """Count each available color of a part as a separate inventory entry."""
    parts = palette.part_ids()
    return 0 < len(parts) <= MAX_LOTS and sum(len(palette.colors_for(p)) for p in parts) <= MAX_LOTS


def inventory_system(finder: PartFinder, shapes: ShapeLibrary, library: LDrawLibrary, palette: Palette) -> str:
    describe = part_facts(shapes)
    colors = library.colors()
    lines = ["# Available inventory", "Each row gives ID, color code and name, quantity | shape "
             "{width x depth in studs x height in plates at rot=0, low edge direction, smooth if no top studs}. "
             "Use only these part/color quantities. parts_left(part,color) returns the remaining count."]
    for entry in finder.entries():
        facts = describe(entry)
        for color in palette.colors_for(entry.part_id):
            name = colors[color].name if color in colors else "unknown"
            count = palette.quantity_limit(entry.part_id, color)
            lines.append(f"{entry.part_id} {color} {name} x{count} | {entry.title}{facts}")
    stock = set(palette.part_ids())
    notes = [note for parts, note in NOTES.items() if stock.issuperset(parts)]
    if notes:
        lines.extend(["", "Fitting notes for parts you may choose to use:", *notes])
    return lean_system_prompt(finder, shapes, palette.name, catalog="\n".join(lines),
                              assistance=f"{REPAIR}\n\n{ASSEMBLY}")
