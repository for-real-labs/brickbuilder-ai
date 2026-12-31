"""Close a thin double-sided spine with load-bearing ribs and a curved skin."""

from collections import Counter
from dataclasses import dataclass

from .fit import verify
from .sheet import PLATES
from .workshop import instances

REQUIRED = {"3020", "3004", "11477", "11211", "3024", "3023", "3623", "3710", "3666"}


@dataclass(frozen=True)
class Chest:
    support: int
    rows: int
    panel: str
    outer: int
    center: int
    collar: bool


def detect(parts):
    # A four-stud-wide foundation directly below paired banks of side studs.
    studs = {tuple(p.xyz): p.matrix[2, 2] for p in parts if p.part == "11211"}
    if len(studs) < 16:
        return
    necks = {tuple(p.xyz) for p in parts if p.part == "3941"}
    for i, q in enumerate(parts):
        if q.part != "3001" or abs(q.matrix[0, 0]) < 0.999 or q.matrix[1, 1] < 0.999:
            continue
        n = 0
        while all(
            studs.get(tuple(q.xyz + [x, -24 - 40 * n, z])) == sign
            for x in (-20, 20)
            for z, sign in ((-10, 1), (10, -1))
        ):
            n += 1
        if not 4 <= n <= 10:
            continue
        layers = {}
        for p in parts:
            x, y, z = p.xyz - q.xyz
            if (
                p.part in PLATES.values()
                and p.matrix[2, 1] < -0.999
                and abs(x) <= 70
                and -14 - 40 * (n - 1) <= y <= -14
                and z in (28, 36, 44, 52)
            ):
                layers.setdefault(p.section, []).append(p)
        for section, panel in layers.items():
            if len(panel) < n * 4 or len(panel) != sum(
                p.section == section for p in parts
            ):
                continue
            if {p.xyz[2] - q.xyz[2] for p in panel} != {28, 36, 44, 52}:
                continue
            colors = [
                Counter(p.color for p in panel if p.xyz[2] - q.xyz[2] in pair)
                for pair in ((28, 36), (44, 52))
            ]
            if any(len(c) != 1 for c in colors):
                continue
            outer, center = (next(iter(c)) for c in colors)
            if outer == center:
                continue
            collar = tuple(q.xyz + [0, -40 * n - 24, 0]) in necks
            return Chest(i, n, section, outer, center, collar)


def shell(spec, support):
    x, y, z = support.xyz.tolist()
    trim = support.color
    top = spec.rows * 5
    code = [
        f"D=frame({x / 20},{-y / 8},{z / 20})",
        'module("ribs")',
        "for h in (-3,-2,-1):",
        "    for x in (-2,2):",
        f'        put("3020",{trim},x,h,0,f=D)',
        "for x in (-2.5,2.5):",
        f"    for h in range(0,{top - 2},3):",
        f'        put("3004",{trim},x,h,0,90,f=D)',
        'module("breast")',
        "B=frame(pitch=90,parent=frame(1.5,1.75,1,yaw=180,parent=D))",
    ]
    height = 2 * spec.rows - 1
    for layer in range(3):
        radii = [
            min(4, 2 + min(j, height - 1 - j))
            if layer < 2
            else (1 if j in (0, height - 1) else 2)
            for j in range(height)
        ]
        cells = [(u, v) for v, r in enumerate(radii) for u in range(2 - r, 2 + r)]
        code.append(
            f"sheet({cells},{spec.outer if layer < 2 else spec.center},{2 * layer},f=B,vertical=True,short=True)"
        )
        if layer == 0:
            continue
        for v, r in enumerate(radii):
            if r < 2 or (layer == 1 and r < 4):
                continue
            color = (
                spec.outer if layer == 1 or v < 3 or v >= height - 2 else spec.center
            )
            for sign in (-1, 1):
                code.append(
                    f'put("11477",{color},{1.5 + sign * (r - 1)},{2 * layer + 2},{v},{-sign * 90},f=B)'
                )
    if spec.collar:
        code.extend(['module("collar")', f"T=frame(-1.5,{top},-.5,parent=D)"])
        for h, r in enumerate((3, 3, 2)):
            cells = [
                (u, v)
                for u in range(2 - r, 2 + r)
                for v in range(-1, 3)
                if not (1 <= u <= 2 and 0 <= v <= 1)
                and abs(u - 1.5) + abs(v - 0.5) <= r
            ]
            code.append(
                f"sheet({cells},{trim},{h},f=T,vertical={h % 2 == 1},layers=1,short=True)"
            )
    return "\n".join(code)


def candidate(workshop, source, dest):
    if not REQUIRED <= (getattr(workshop, "allowed_ids", None) or set()):
        return
    path = source / ("seated.py" if (source / "seated.py").exists() else "build.py")
    if not path.is_file():
        return
    run = workshop.runner.run(path.read_text())
    if run.error or not run.build:
        return
    parts = instances(run.build)
    spec = detect(parts)
    if not spec:
        return
    result = workshop.runner.run(shell(spec, parts[spec.support]))
    if result.error or not result.build:
        return
    new = instances(result.build)
    if any(p.part not in workshop.allowed_ids for p in new):
        return
    fitted = (
        parts[: spec.support]
        + new
        + [p for p in parts[spec.support + 1 :] if p.section != spec.panel]
    )
    if verify(
        workshop,
        dest,
        fitted,
        {"rows": spec.rows, "collar": spec.collar, "skin_plates": 8},
    ):
        return dest
