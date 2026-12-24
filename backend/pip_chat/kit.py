"""Optional, dependency-free helpers copied into the design workspace."""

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

    def save(self, path="model.mpd"):
        with open(path, "w", encoding="utf-8") as stream:
            for name, lines in self.groups.items():
                print(f"0 FILE {name}", *lines, sep="\n", file=stream)
            print("0 NOFILE", file=stream)
