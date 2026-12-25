"""Optional, dependency-free helpers copied into the design workspace."""

import json
from math import atan2, cos, degrees, dist, hypot, radians, sin

I = (1, 0, 0, 0, 1, 0, 0, 0, 1)


def rx(degrees):
    c, s = cos(radians(degrees)), sin(radians(degrees))
    return (1, 0, 0, 0, c, -s, 0, s, c)


def ry(degrees):
    c, s = cos(radians(degrees)), sin(radians(degrees))
    return (c, 0, s, 0, 1, 0, -s, 0, c)


def rz(degrees):
    c, s = cos(radians(degrees)), sin(radians(degrees))
    return (c, -s, 0, s, c, 0, 0, 0, 1)


def apply(matrix, xyz):
    return tuple(sum(matrix[3 * i + j] * xyz[j] for j in range(3)) for i in range(3))


def mul(a, b, *rest):
    ab = tuple(sum(a[3 * i + k] * b[3 * k + j] for k in range(3)) for i in range(3) for j in range(3))
    return mul(ab, *rest) if rest else ab


def _inverse(matrix):
    return tuple(matrix[col * 3 + row] for row in range(3) for col in range(3))


def _point(placement, site):
    return tuple(a + b for a, b in zip(placement[1], apply(placement[2], site[:3])))


def _delta(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _align_brace(joints, brace, group, section, frame, inverse, origin, anchor):
    """Find the twist about the first joint that seats the second one."""
    support, foot, stud, socket = brace
    if support[3] != group or foot[3] != section:
        raise ValueError("Both supports and both feet must be in their respective sections.")
    try:
        top = joints[support[0]]["stud"][stud]
        seat = joints[foot[0]]["socket"][socket]
    except (KeyError, IndexError) as exc:
        raise ValueError("Measure both brace parts and choose listed sites.") from exc
    # The first stud's frame points along -Y. Work in its XZ plane so
    # the construction also works on a wall or a rotated parent.
    if (dist(apply(support[2], top[3:]), apply(frame, (0, -1, 0))) > 0.001 or
            dist(apply(inverse, apply(foot[2], seat[3:])), (0, 1, 0)) > 0.001):
        raise ValueError("Choose parallel studs and parallel sockets for the brace.")
    x, y, z = apply(inverse, _delta(_point(foot, seat), anchor))
    u, v, w = apply(_inverse(frame), _delta(_point(support, top), origin))
    if hypot(x, z) < 0.1 or abs(y - v) > 0.05 or abs(hypot(x, z) - hypot(u, w)) > 0.05:
        raise ValueError("Choose two distinct anchors with equal spacing and matching height offsets.")
    return degrees(atan2(z*u - x*w, x*u + z*w))


def read(path):
    with open(path, encoding="utf-8") as stream:
        for line in stream:
            data = line.split(maxsplit=14)
            if data and data[0] == "1":
                yield (
                    data[14].strip().removesuffix(".dat"),
                    int(data[1], 0),
                    *map(float, data[2:5]),
                    tuple(map(float, data[5:14])),
                )


class Model:
    def __init__(self):
        self.groups = {"main.ldr": []}
        self.name = "main.ldr"

    def child(self, name):
        """Define one reusable local assembly. All placements belong to its own frame."""
        group = name.lower().removesuffix(".ldr") + ".ldr"
        if group in self.groups:
            raise ValueError("Use a fresh name or place the existing child again")
        child = Model()
        child.name, child.groups = group, self.groups
        self.groups[group] = []
        return child

    def put(self, child, x=0, z=0, h=0, a=0, rot=None):
        """Transform child origin in stud/plate coordinates, rotating around its local origin."""
        if child.groups is not self.groups or (rot is not None and a):
            raise ValueError("Use a local child and either yaw or rot")
        return self.add(child.name, 16, 20*x, -8*h, 20*z, rot if rot is not None else ry(a))

    def add(self, part, color, x, y, z, rot=I, group=None):
        group = group or self.name
        name = str(part)
        if "." not in name:
            name += ".dat"
        numbers = " ".join(f"{v:.6f}".rstrip("0").rstrip(".") for v in (x, y, z, *rot))
        self.groups.setdefault(group, []).append(f"1 {color} {numbers} {name}")
        return name, (x, y, z), rot, group

    def recipe(self, key, colors, x, y, z, rot=I, group="main.ldr"):
        """Place a measured assembly with its first part centered at the supplied origin."""
        with open("refs/recipes.json") as stream:
            parts = json.load(stream)[str(key)]["parts"]
        if len(colors) != len(parts) or any(type(color) is not int for color in colors):
            raise ValueError("Choose one integer color per recipe part in listed order.")
        placements = []
        for (part, _, offset, matrix), color in zip(parts, colors):
            dx, dy, dz = apply(rot, offset)
            placements.append(self.add(part, color, x + dx, y + dy, z + dz, mul(rot, matrix), group))
        return placements

    def component(self, key, x, y, z, rot=I, group="main.ldr"):
        """Place a verified assembly by its exposed mount, preserving designed colors."""
        with open("refs/recipes.json") as stream:
            recipe = json.load(stream)[str(key)]
        dx, dy, dz = apply(rot, recipe["mount"]["xyz"])
        colors = [p[1] for p in recipe["parts"]]
        return self.recipe(key, colors, x - dx, y - dy, z - dz, rot, group)

    def snap(self, part, color, onto, stud=0, socket=0, twist=0, foot=None, brace=None):
        """Seat a part or a rigid submodel by a measured pair of anchors."""
        if not hasattr(self, "_joints"):
            with open("refs/joints.json") as stream:
                self._joints = json.load(stream)
        parent, _, frame, group = onto
        name = str(part)
        if "." not in name:
            name += ".dat"
        child, origin, turn, section = foot or (name, (0, 0, 0), I, name)
        if section != name:
            raise ValueError("The foot placement must belong to the requested section.")
        try:
            top = self._joints[parent]["stud"][stud]
            seat = self._joints[child]["socket"][socket]
        except (KeyError, IndexError) as exc:
            raise ValueError("Use measure_joints on both parts and choose a listed stud and socket.") from exc
        # The measured sockets open towards local +Y. Map -Y to the
        # parent's stud normal, then twist around that same line.
        facing = {
            (0, -1, 0): I, (0, 1, 0): rx(180),
            (1, 0, 0): rz(90), (-1, 0, 0): rz(-90),
            (0, 0, -1): rx(90), (0, 0, 1): rx(-90),
        }.get(tuple(top[3:]))
        if facing is None:
            raise ValueError("Use add for a stud angled within its own part.")
        inverse = _inverse(turn)
        anchor = _point((child, origin, turn, section), seat)
        target = _point(onto, top)
        normal_frame = mul(frame, facing)
        if brace is not None:
            if twist:
                raise ValueError("The brace determines the twist.")
            twist = _align_brace(self._joints, brace, group, name, normal_frame, inverse, target, anchor)
        rotation = mul(normal_frame, ry(twist), inverse)
        xyz = _delta(target, apply(rotation, anchor))
        return self.add(part, color, *xyz, rot=rotation, group=group)

    def save(self, path="model.mpd"):
        with open(path, "w", encoding="utf-8") as stream:
            for name, lines in self.groups.items():
                print(f"0 FILE {name}", *lines, sep="\n", file=stream)
            print("0 NOFILE", file=stream)
