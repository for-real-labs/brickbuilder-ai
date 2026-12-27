"""A model is a flat list of placed parts in LDraw world coordinates (x right, y down, z back; units LDU)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

from .ldraw import library, norm_name, colour_name


@dataclass
class Placement:
    part: str            # library file name, e.g. '3001.dat'
    color: int
    M: np.ndarray        # 4x4 world transform
    step: int = 0
    group: str = ""
    line: int = 0        # line in the construction script that made it
    note: str = ""

    @property
    def R(self):
        return self.M[:3, :3]

    @property
    def T(self):
        return self.M[:3, 3]


@dataclass
class Model:
    name: str = "model"
    placements: list = field(default_factory=list)
    meta: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)

    def __len__(self):
        return len(self.placements)

    # ------------------------------------------------------------ export
    def to_ldraw(self, steps: bool = True, title: str | None = None, author: str = "brickforge") -> str:
        out = [f"0 {title or self.name}", f"0 Name: {self.name}.ldr", f"0 Author: {author}",
               "0 !LDRAW_ORG Unofficial_Model", "0 !LICENSE Redistributable under CCAL version 2.0 : see CAreadme.txt",
               ""]
        last = None
        cur_group = None
        for p in sorted(self.placements, key=lambda q: q.step) if steps else self.placements:
            if steps and last is not None and p.step != last:
                out.append("0 STEP")
            last = p.step
            if p.group and p.group != cur_group:
                out.append(f"0 // group: {p.group}")
                cur_group = p.group
            R, T = p.R, p.T
            vals = [T[0], T[1], T[2]] + [R[i, j] for i in range(3) for j in range(3)]
            out.append("1 %d %s %s" % (p.color, " ".join(_fmt(v) for v in vals), p.part))
        if steps:
            out.append("0 STEP")
        return "\n".join(out) + "\n"

    # ------------------------------------------------------------ import
    @staticmethod
    def from_ldraw(text: str, name: str = "model") -> "Model":
        lib = library()
        sections: dict[str, list[str]] = {}
        order: list[str] = []
        cur = None
        for raw in text.splitlines():
            line = raw.strip()
            m = re.match(r"0\s+FILE\s+(.+)$", line, flags=re.I)
            if m:
                cur = norm_name(m.group(1))
                sections[cur] = []
                order.append(cur)
                continue
            if re.match(r"0\s+NOFILE", line, flags=re.I):
                cur = None
                continue
            if cur is None:
                if not order:
                    cur = "__main__"
                    sections[cur] = []
                    order.append(cur)
                else:
                    continue
            sections[cur].append(line)
        model = Model(name=name)
        if not order:
            return model
        # embedded custom parts that the library does not have
        for sec in order[1:]:
            if sec.endswith(".dat") and not lib.has(sec):
                lib._extra[sec] = "\n".join(sections[sec])
        step = [0]

        def walk(sec: str, M: np.ndarray, color: int, depth: int, group: str):
            if depth > 24:
                return
            for line in sections[sec]:
                if not line:
                    continue
                if line[0] == "0":
                    if re.match(r"0\s+STEP\b", line) and depth == 0:
                        step[0] += 1
                    continue
                if line[0] != "1":
                    continue
                parts = line.split(None, 14)
                if len(parts) < 15:
                    continue
                try:
                    c = int(parts[1])
                except ValueError:
                    c = 16
                v = [float(x) for x in parts[2:14]]
                L = np.eye(4)
                L[:3, 3] = v[0:3]
                L[:3, :3] = np.array(v[3:12]).reshape(3, 3)
                child = norm_name(parts[14])
                W = M @ L
                cc = color if c == 16 else c
                is_sub = child in sections and not (child.endswith(".dat") and lib.has(child))
                if is_sub and not child.endswith(".dat"):
                    walk(child, W, cc, depth + 1, group or child.rsplit(".", 1)[0])
                elif lib.has(child):
                    fn = lib.canonical(child) if child in lib.index else child
                    model.placements.append(Placement(fn, cc, W, step[0], group))
                elif is_sub:
                    walk(child, W, cc, depth + 1, group)
                else:
                    model.warnings.append(f"unknown part {child}")

        walk(order[0], np.eye(4), 16, 0, "")
        return model

    # ------------------------------------------------------------ info
    def bounds(self):
        """World AABB over all placements (lo, hi) in LDU."""
        lib = library()
        lo = np.full(3, np.inf)
        hi = np.full(3, -np.inf)
        for p in self.placements:
            a, b = part_world_aabb(p)
            lo = np.minimum(lo, a)
            hi = np.maximum(hi, b)
        if not self.placements:
            return np.zeros(3), np.zeros(3)
        return lo, hi

    def grounded(self) -> "Model":
        """Copy shifted so the lowest point sits on y=0 and the model is centred in x/z."""
        lo, hi = self.bounds()
        shift = np.array([-(lo[0] + hi[0]) / 2, -hi[1], -(lo[2] + hi[2]) / 2])
        shift[0] = round(shift[0] / 10) * 10
        shift[2] = round(shift[2] / 10) * 10
        m = Model(self.name, [], dict(self.meta), list(self.warnings))
        for p in self.placements:
            M = p.M.copy()
            M[:3, 3] += shift
            m.placements.append(Placement(p.part, p.color, M, p.step, p.group, p.line, p.note))
        return m

    def bom(self) -> list[dict]:
        lib = library()
        agg: dict[tuple, int] = {}
        for p in self.placements:
            agg[(p.part, p.color)] = agg.get((p.part, p.color), 0) + 1
        rows = []
        for (part, color), n in sorted(agg.items(), key=lambda kv: (-kv[1], kv[0])):
            rows.append({"part": lib.part_id(part), "color": color, "color_name": colour_name(color),
                         "description": lib.parse(part).desc, "quantity": n})
        return rows


def part_world_aabb(p: Placement):
    lib = library()
    lo, hi = lib.bbox(p.part)
    corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    w = corners @ p.R.T + p.T
    return w.min(axis=0), w.max(axis=0)


def _fmt(v: float) -> str:
    r = round(float(v), 4)
    if abs(r - round(r)) < 1e-9:
        return str(int(round(r)))
    return ("%.4f" % r).rstrip("0").rstrip(".")
