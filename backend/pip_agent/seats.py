"""Local LDU offsets for the frames used by Pip's window and door helpers."""

# Offsets use the origins of the individual LDraw parts. In particular, doors
# pivot about the hinge while window panes are centred horizontally.
# 42205s01 and 42205s02 locate the two hinge sockets at x=±52, z=5.
# The origin of 80683 is on its hinge. The free edges meet at x=0.
DOUBLE_DOOR = ("42205", "80683")
DOOR_LEAVES = (
    ((-52, 0, 5), (1, 0, 0, 0, 1, 0, 0, 0, 1)),
    ((52, 0, 5), (-1, 0, 0, 0, 1, 0, 0, 0, -1)),
)

# Both leaves can pivot outward by a quarter turn. The hinge line stays fixed.
OPEN_LEAVES = (
    (DOOR_LEAVES[0][0], (0, 0, -1, 0, 1, 0, 1, 0, 0)),
    (DOOR_LEAVES[1][0], (0, 0, -1, 0, 1, 0, 1, 0, 0)),
)

FRAMES = {
    "42205": {"80683": DOOR_LEAVES[0][0]},
    "57894": {"57895": (0, 4.5, -3)},
    "60596": {"57895": (0, 4.5, 5), "60623": (-32, 0, 5), "60616a": (-32, 0, 5), "60621": (-32, 0, 5),
              "92589": (-32, 0, 5)},
    "60598": {"60603": (0, 8, -15)},
    "60592": {"60601": (0, 2.5, 0), "38320": (0, 2.5, 0)},
    "60032": {"60601": (0, 2.5, 0)},
    "60594": {"60603": (0, 8, -5), "6016": (0, 36, -5), "62113": (0, 36, -5)},
    "51239": {"51266": (0, 4.25, 5)},
    "2493b": {"2494": (0, 2, 0)},
}


def seat(host: str, nested: str) -> tuple[float, float, float] | None:
    return FRAMES.get(host.casefold(), {}).get(nested.casefold())
