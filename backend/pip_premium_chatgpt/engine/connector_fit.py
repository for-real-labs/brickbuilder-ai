"""Mate real stud frames, including offset and rotated ones, then verify the full load."""

from dataclasses import replace
from itertools import islice

import numpy as np

from . import handle_clip, ldraw, parts


def rolling(number):
    """Choose an existing matched axle, bearing, retainers and tyre as one load."""
    from . import assemblies, stock_assemblies

    if number not in ("3700", "15413", "41897"):
        return None
    name = "Wheel on Technic bearing"
    group = stock_assemblies.build(number, np.zeros(3), 0, "L", name, 1)
    group.sort(key=lambda p: p.part != "3700")
    return assemblies.normalize("rolling-" + number, name, group, 1, 0)


def move(group, source, destination, rotation):
    return [
        replace(
            p, xyz=destination + rotation @ (p.xyz - source), matrix=rotation @ p.matrix
        )
        for p in group
    ]


def frames(direction):
    # A socket's local minus-Y axis has to face along the host's actual stud.
    y = -np.array(direction)
    seed = np.eye(3)[np.argmin(abs(y))]
    z = np.cross(seed, y)
    z = z / np.linalg.norm(z)
    frame = np.column_stack((np.cross(y, z), y, z))
    for d in ("B", "R", "F", "L"):
        yield frame @ parts.rotation(d)


def sites(model):
    studs = {}
    covered = set()
    for p in model:
        try:
            spec = parts.profile(p.part)
        except (KeyError, ValueError):
            continue
        for stud in spec.studs:
            point = tuple((p.xyz + p.matrix @ stud[:3]).round(5))
            studs[point] = tuple((p.matrix @ stud[3:]).round(7))
        for hole in spec.sockets:
            covered.add(tuple((p.xyz + p.matrix @ hole).round(5)))
    return {point: normal for point, normal in studs.items() if point not in covered}


def alternatives(model, module, point, color):
    """Fallback after direct seats. Test side mounts before spending an adapter."""
    free = sites(model)
    nearby = sorted(
        (site for site in free if np.max(abs(np.subtract(site, point))) <= 40),
        key=lambda site: (np.linalg.norm(np.subtract(site, point)), site),
    )
    sockets = list(module.sockets())
    if not sockets:
        return

    def at(surface, origin, frame, extra):
        if all(
            surface.get(tuple((origin + frame @ s).round(5))) == surface[tuple(origin)]
            for s in sockets
        ):
            from .assemblies import place

            group = move(
                place(module, np.zeros(3), "B", color), np.zeros(3), origin, frame
            )
            yield group, extra, origin

    for site in nearby[:16]:
        if free[site] != (0, -1, 0):
            for frame in frames(free[site]):
                yield from at(free, np.array(site), frame, [])
    for site in nearby[:6]:
        if free[site] != (0, -1, 0):
            continue
        for number in ("44728", "87087", "4070", "36841", "73825"):
            profile = parts.profile(number)
            for yaw in ("B", "R", "F", "L"):
                turn = parts.rotation(yaw)
                pos = site - turn @ profile.sockets[0]
                if not all(
                    free.get(tuple(pos + turn @ h)) == (0, -1, 0)
                    for h in profile.sockets
                ):
                    continue
                adapter = ldraw.Instance(
                    number,
                    parts.match(
                        number, color if color != 16 else module.pieces[0].color
                    ),
                    pos,
                    turn,
                    "Offset carrier",
                )
                face = sites([adapter])
                for start, axis in face.items():
                    if axis == (0, -1, 0):
                        continue
                    for frame in frames(axis):
                        yield from at(face, np.array(start), frame, [adapter])


def placements(model, module, point, turn, color):
    from . import assemblies

    for candidate, origin, heading in islice(
        assemblies.fits(model, module, point, turn), 10
    ):
        yield (
            candidate,
            origin,
            heading,
            assemblies.place(candidate, origin, heading, color),
            [],
        )
    for group, extra, origin in islice(alternatives(model, module, point, color), 8):
        yield module, origin, "face", group, extra


def rotations(host, leaf, preferred=None, *, near_preferred=False):
    """Output the measured mate at another supported pose, not an arbitrary mesh rotation."""
    if leaf.part in ("14418", "3679"):
        if leaf.part == "14418" and host.part not in parts.BALLS:
            return
        pivot = (
            host.xyz + host.matrix @ parts.BALLS[host.part]
            if leaf.part == "14418"
            else host.xyz
        )
        for angle, d in [(-90, "R"), (90, "L")]:
            transform = leaf.matrix @ parts.rotation(d) @ leaf.matrix.T
            yield [0, angle], move([leaf], pivot, pivot, transform)[0]
        if leaf.part in ("3679", "14418"):
            from .seated_figure import rotation

            for angle in (-30, 30):
                transform = leaf.matrix @ rotation(angle, 1) @ leaf.matrix.T
                yield [0, angle], move([leaf], pivot, pivot, transform)[0]
        return
    if (host.part, leaf.part) == ("15712", "26047"):
        make = lambda h, a: handle_clip.mounted(h, a, leaf.color)
        angles = handle_clip.ANGLES
    elif (host.part, leaf.part) == ("60471", "44567b"):
        make, angles = parts.locking_leaf, parts.HINGE_PITCHES
    elif (host.part, leaf.part) == ("48336", "60470a"):
        make, angles = parts.clipped_leaf, parts.CLIP_ROTATIONS
    elif (host.part, leaf.part) == ("3937", "3938"):
        hand = next(
            (d for d in ("L", "R") if np.allclose(host.matrix, parts.rotation(d))), None
        )
        if hand:
            make = lambda h, a: parts.roof_lid(h, hand, a)
            angles = parts.ROOF_ANGLES
        else:
            make, angles = parts.pivot_lid, parts.TILT_ROTATIONS
    else:
        yield from fixture_rotations(host, leaf)
        return
    start = next(
        (a for a in angles if np.allclose(make(host, a).matrix, leaf.matrix)), None
    )
    if start is None:
        return
    targets = (
        a for a in angles if a != start and (leaf.part != "3938" or start * a > 0)
    )
    # A blocked end stop often has a usable neighbor. Keep the original
    # four-candidate budget and retain two nearby poses for tight assemblies.
    choices = sorted(targets, key=lambda a: (a != preferred, abs(a - start)))
    if near_preferred and preferred in choices and len(choices) > 1:
        neighbor = min(choices[1:], key=lambda a: abs(a - preferred))
        choices.remove(neighbor)
        choices.insert(1, neighbor)
    for a in choices[:4]:
        yield [start, a], make(host, a)


def fixture_rotations(host, leaf):
    """Solve an alternate relative pose from measured connector fixtures."""
    from . import articulated

    current = host.matrix.T @ leaf.matrix
    offset = host.matrix.T @ (leaf.xyz - host.xyz)
    mates = []
    for seated in (True, False):
        for f in articulated.fixtures(seated=seated).get(host.part, ()):
            if f["part"] == leaf.part and f["kind"] in {"ball", "clip", "hinge"}:
                mates.append((np.reshape(f["rotation"], (3, 3)), np.array(f["offset"])))
    if not any(
        np.allclose(current, m) and np.allclose(offset, pos) for m, pos in mates
    ):
        return
    for m, pos in mates:
        a = np.degrees(np.arccos(np.clip((np.trace(m @ current.T) - 1) / 2, -1, 1)))
        if 1 < a < 150:
            yield (
                [0, round(float(a), 4)],
                replace(leaf, xyz=host.xyz + host.matrix @ pos, matrix=host.matrix @ m),
            )
