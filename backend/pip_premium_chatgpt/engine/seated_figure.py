"""Joint frames and interchangeable equipment for the reviewed seated figure.

Indices refer to the ordered portfolio drawing, never to user-supplied files.
Local offsets are LDraw units. Rotate whole subassemblies around their mates.
"""

import numpy as np

from . import ldraw, parts, portfolio

SOURCE = "reviewed-waters-edge-seated-figure"
ORDER = "9f4debba9882abc89bc5eddb555a1fbe127363fbbd73f65a7a6f94e33b29e1a0"
NECK = 142
SOCKET = 137
BACK = 55


def rotation(degrees, axis=2):
    a = np.radians(degrees)
    c, s = np.cos(a), np.sin(a)
    matrix = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])
    return np.roll(matrix, (axis - 2, axis - 2), axis=(0, 1))


def pivot(model, indices, center, turn):
    for i in indices:
        piece = model[i]
        piece.xyz = turn @ (piece.xyz - center) + center
        piece.matrix = turn @ piece.matrix


def pose(model, stance):
    # Shoulder angles in world space, torso pitch, elbow turns and head orientation.
    left, right, lean, bends, pitch, yaw = {
        "guard": (62, 46, 10, (-20, 10), 1, 8),
        "wave": (61, 8, 8, (-20, 18), 0, 0),
        "rest": (2, 4, 4, (0, 0), 6, 10),
    }[stance]
    for arm, angle, mount in [
        (range(95, 109), right, 101),
        (range(109, 124), left, 118),
    ]:
        joint = model[mount]
        pivot(model, arm, joint.xyz + joint.matrix @ [0, 2, 0], rotation(angle - lean))
    pivot(model, [12, *range(53, 148)], np.array([656, -206, 140]), rotation(lean))
    for i, arm, angle, offset in [
        (109, [110, 115, 116, 122, 123], bends[0], [0, 0, 0]),
        (97, range(105, 109), bends[1], [0, 4, -20]),
    ]:
        if not angle:
            continue
        joint = model[i]
        pivot(
            model,
            arm,
            joint.xyz + joint.matrix @ offset,
            joint.matrix @ rotation(angle, 1) @ joint.matrix.T,
        )
    neck = model[NECK]
    pivot(
        model,
        [i for i in range(124, 148) if i != NECK],
        neck.xyz + neck.matrix @ [0, 0, -10],
        rotation(yaw, 1) @ rotation(pitch),
    )


def add(model, anchor, number, color, offset, turn=None):
    base = model[anchor]
    matrix = base.matrix if turn is None else base.matrix @ turn
    model.append(ldraw.Instance(number, color, base.xyz + base.matrix @ offset, matrix))


def gloves(model, color):
    # Replace smooth forearm tiles with studded rails and bridge the cuff.
    model[107].part = model[116].part = "3710"
    model[116].xyz += model[116].matrix @ [10, 0, 0]
    for arm, x, z in [(107, -20, -10), (116, 20, 10)]:
        add(model, arm, "3023b", color, [x, 0, 2 * z])
        add(model, arm, "3022", color, [x, -8, z])
        add(model, arm, "30367c", color, [x, -32, z])
        add(model, arm, "3003", color, [x, 8, z])
        add(model, arm, "11203", color, [x, 32, z])
    return {106, 108, 115, 122, 123}


def helmet(model, shell, visor):
    neck = model[NECK]
    center = neck.xyz + neck.matrix @ [0, 0, -10]
    frame = rotation(-7) @ np.array([[0, 1, 0], [0, 0, -1], [-1, 0, 0.0]])
    model[SOCKET] = ldraw.Instance("14704", shell, center - frame @ [0, 4, -20], frame)
    for y in [-8, 8]:
        add(model, SOCKET, "3031", shell, [0, y, 30])
    for x in [-30, 30]:
        add(model, SOCKET, "3024", shell, [x, 0, 0])
    for z in [20, 40, 60]:
        add(model, SOCKET, "3710", shell, [0, 0, z])
    for z in [10, 50]:
        add(model, SOCKET, "3001", shell, [0, -32, z])
    for x in [-20, 20]:
        turn = rotation(-90 * np.sign(x), 1)
        for z in [0, 30, 60]:
            add(
                model,
                SOCKET,
                "15068" if z == 30 else "5404",
                visor if z == 30 else shell,
                [x, -32, z],
                turn,
            )
            add(
                model,
                SOCKET,
                "32803" if z == 30 else "24201",
                shell,
                [x * 1.5, 16, z],
                turn,
            )
    add(model, SOCKET, "3020", shell, [0, 16, 30], rotation(90, 1))
    return set(range(124, 148)) - {SOCKET, NECK}


def backpack(model, shell, stripe):
    model[63].part = "3623"
    add(model, BACK, "3023b", shell, [-20, 16, 0])
    for x in [-40, 0]:
        add(model, BACK, "3021", shell, [x, 24, 0], rotation(90, 1))
        add(model, BACK, "3002", 71, [x, 32, 0], rotation(90, 1))
        for z in [-20, 0, 20]:
            add(
                model,
                BACK,
                "24201",
                stripe if z == 0 else shell,
                [x + (-10 if x else 10), 56, z],
                rotation(-90 if x == 0 else 90, 1),
            )
    add(model, BACK, "3021", shell, [-20, 56, 0], rotation(90, 1))


def paint(model, style):
    def tint(indices, color):
        for i in indices:
            piece = model[i]
            if color in parts.colors(piece.part):
                piece.color = color

    if style.suit is not None:
        tint(range(148), style.suit)
        tint([0, 12, 94, 114, 99, 50, 52, 89, 47, 48], style.stripe)
    else:
        tint([0, 12], 28)
        tint([94], 25)
    if style.skin is not None:
        tint(range(95, 148), style.skin)
        tint([133, 134, 138, 139, 143, 144, 145, 146], style.hair)
    if style.skin is not None and style.suit is None:
        tint(range(39), 0)
        tint(range(39, 47), 0)
        tint([47, 48, 94], 15)
        tint(range(53, 94), style.skin)
        tint([53, 104, 121], 70)
    if style.shorts is not None:
        tint(
            [
                i
                for i in range(1, 39)
                if model[i].part not in {"14704", "3023b", "2736", "47905"}
                or i in {6, 29, 32}
            ],
            style.shorts,
        )
    if style.vest is not None:
        tint([i for i in range(61, 90) if i != 67] + [94], style.vest)


def assemble(model, style):
    if portfolio.fingerprint(model, ordered=True) != ORDER:
        raise ValueError("Reviewed figure placement order changed")
    paint(model, style)
    pose(model, style.pose)
    omit = set()
    if style.gloves is not None:
        omit.update(gloves(model, style.gloves))
    if style.helmet:
        omit.update(
            helmet(model, style.suit if style.suit is not None else 15, style.visor)
        )
    if style.pack:
        backpack(model, style.suit if style.suit is not None else 15, style.stripe)
    return {i: p for i, p in enumerate(model) if i not in omit}


def supported(indexed):
    """Seat the four sockets under the hip on a pedestal clear of both boots."""
    model = list(indexed.values())
    for i, piece in indexed.items():
        if i in (97, 105, 109, 110):
            piece.section = "Arm elbow"
        elif i < 39:
            piece.section = "Hips and thighs"
        elif i < 53:
            piece.section = "Legs and boots"
        elif i < 95:
            piece.section = "Torso"
        elif i < 124:
            piece.section = "Arms"
        elif i < 148:
            piece.section = "Head"
        elif not piece.section:
            piece.section = "Equipment"
    for y in (-160, -136, -112):
        model.append(
            ldraw.Instance("3003", 72, np.array([648.0, y, 140]), np.eye(3), "Seat")
        )
    model.append(
        ldraw.Instance("3032", 72, np.array([628.0, -88, 140]), np.eye(3), "Seat")
    )
    # Map the donor's forward direction (-X) to the workshop's +Z view.
    frame = np.array([[0, 0, 1], [0, 1, 0], [-1, 0, 0]])
    for piece in model:
        piece.xyz = frame @ (piece.xyz - [628, -80, 140])
        piece.matrix = frame @ piece.matrix
    return model
