"""Compact vehicle fittings. Each base sits on the caller's exposed studs. Components above
the base always sit on a studded brick or plate. Wall louvers replace a course of bodywork.
"""

from dataclasses import dataclass
from math import isfinite

from ..kit import Kit, KitError
from .common import Frame, Helper, SIDES, choice, need, whole


@dataclass(frozen=True)
class Piece:
    part: str
    x: int = 0
    y: int = 0
    z: int = 0
    color: str | None = None  # fixed lens or trim color; otherwise use the housing color


@dataclass(frozen=True)
class Fitting:
    width: int
    depth: int
    height: int
    pieces: tuple[Piece, ...]


GRILLE, LOUVER, PIPE, ROUND, CAP = "2412b", "2877", "3062b", "4073", "98138"
STYLES = {
    "roof_grille": Fitting(2, 1, 1, (Piece(GRILLE),)),
    "slatted_skylight": Fitting(2, 2, 2, (Piece("3022", color="Light_Bluish_Grey"),
                                         Piece(GRILLE, y=1), Piece(GRILLE, y=1, z=1))),
    "vent_bank": Fitting(2, 3, 1, tuple(Piece(GRILLE, z=z) for z in range(3))),
    "wall_louver": Fitting(2, 1, 3, (Piece(LOUVER),)),
    "radiator": Fitting(4, 1, 6, tuple(Piece(LOUVER, x, y) for y in (0, 3) for x in (0, 2))),
    "vented_housing": Fitting(2, 2, 4, (Piece(LOUVER), Piece(LOUVER, z=1),
                                         Piece(GRILLE, y=3), Piece(GRILLE, y=3, z=1))),
    "access_handle": Fitting(2, 1, 4, (Piece("2432"),)),
    "service_hatch": Fitting(2, 2, 2, (Piece("3022"), Piece("3069b", y=1), Piece(GRILLE, y=1, z=1))),
    "round_cover": Fitting(2, 2, 1, (Piece("15535"),)),
    "exhaust": Fitting(1, 1, 4, (Piece(ROUND), Piece(PIPE, y=1))),
    "twin_stacks": Fitting(2, 1, 6, tuple(Piece(PIPE, x, y) for y in (0, 3) for x in (0, 1))),
    "filler_cap": Fitting(1, 1, 2, (Piece(ROUND), Piece(CAP, y=1, color="Light_Bluish_Grey"))),
    "beacon": Fitting(1, 1, 3, (Piece(ROUND), Piece(ROUND, y=1, color="Trans_Orange"),
                                Piece(CAP, y=2, color="Trans_Orange"))),
    "light_bar": Fitting(4, 1, 2, (Piece("3710"), Piece(ROUND, y=1, color="Trans_Orange"),
                                    Piece("3069b", x=1, y=1), Piece(ROUND, x=3, y=1, color="Trans_Orange"))),
    "bollard": Fitting(2, 2, 4, (Piece("3941"), Piece("15535", y=3))),
    "grab_rails": Fitting(2, 3, 4, (Piece("2432"), Piece("2432", z=2))),
}


def build_vehicle_fitting(kit: Kit, x, y, z, style="roof_grille", color="Dark_Bluish_Grey", facing="front"):
    name = "vehicle_fitting"
    whole(x, "x", name)
    whole(z, "z", name)
    if isinstance(y, bool) or not isinstance(y, (int, float)) or not isfinite(y):
        raise KitError(f"{name}() needs a number of plates for y")
    look = STYLES[choice(style, STYLES, "style", name)]
    frame = Frame(kit, x, y, z, look.width, look.depth, choice(facing, SIDES, "facing", name))
    parts = [need(kit, p.part, p.color or color, name, p.part) for p in look.pieces]
    return [frame.place(part, code, p.x, p.y, p.z) for (part, code), p in zip(parts, look.pieces)]


HELPER = Helper("vehicle_fitting", build_vehicle_fitting,
                'vehicle_fitting(x, y, z, style="roof_grille", color="Dark_Bluish_Grey", facing="front")',
                "Place on exposed studs. Dimensions are width x depth in studs x height in plates before turning. "
                "Wall louvers and radiators occupy the wall course.", tuple(STYLES),
                {style: f"{look.width}x{look.depth}x{look.height}" for style, look in STYLES.items()})
