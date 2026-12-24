"""Optional, dependency-free helpers copied into the design workspace."""

import json
from math import cos, radians, sin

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

    def add(self, part, color, x, y, z, rot=I, group="main.ldr"):
        name = str(part)
        if "." not in name:
            name += ".dat"
        numbers = " ".join(f"{v:.6f}".rstrip("0").rstrip(".") for v in (x, y, z, *rot))
        self.groups.setdefault(group, []).append(f"1 {color} {numbers} {name}")
        return name, (x, y, z), rot, group

    def snap(self, part, color, onto, stud=0, socket=0, twist=0, foot=None):
        """Seat a part or a rigid submodel by a measured pair of anchors."""
        if not hasattr(self, "_joints"):
            with open("refs/joints.json") as stream:
                self._joints = json.load(stream)
        parent, base, frame, group = onto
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
        inverse = tuple(turn[col * 3 + row] for row in range(3) for col in range(3))
        rotation = mul(frame, facing, ry(twist), inverse)
        anchor = tuple(a + b for a, b in zip(origin, apply(turn, seat[:3])))
        shift = apply(rotation, anchor)
        xyz = tuple(a + b - c for a, b, c in zip(base, apply(frame, top[:3]), shift))
        return self.add(part, color, *xyz, rot=rotation, group=group)

    def save(self, path="model.mpd"):
        with open(path, "w", encoding="utf-8") as stream:
            for name, lines in self.groups.items():
                print(f"0 FILE {name}", *lines, sep="\n", file=stream)
            print("0 NOFILE", file=stream)
