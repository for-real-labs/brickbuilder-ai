"""Road wheels on real axles: a Technic brick with an axle hole, an axle, the rim and the tyre, placed exactly.

The author gives the place of the mounting brick and the side the wheel points to; this module does the arithmetic of
axle, spacer, rim and tyre so that every wheel is concentric, clear of its mounting and identical to its neighbours."""
from __future__ import annotations

import math

import numpy as np

from . import STUD, PLATE
from .api import BuildError

MOUNT = "32064a"          # Technic brick 1 x 2 with axle hole
AXLE2 = "32062"           # Technic axle 2 notched (40 LDU)
AXLE3 = "4519"            # Technic axle 3 (60 LDU)
HALF_BUSH = "4265c"       # Technic bush 1/2 smooth (10 LDU)
HOLE_UP = 14.0            # LDU from the underside of the mounting brick to the axle line

# name: rim, tyre, outward = sign of the rim's own z axis that faces away from the car, hub = LDU from the inner end
# of the axle hole to the rim origin, tyre_off = LDU the tyre sits outward of the rim origin, spacer = half bush
# between brick and rim (rims whose barrel reaches inward past the hub need it), r = tyre radius and w = tyre width
# in LDU, reach = how far the tyre's outer face stands out from the outer face of the mounting brick (LDU)
SIZES = {
    "3.0": dict(rim="18976", tyre="18977", outward=-1, hub=10, tyre_off=6, spacer=False, r=30.0, w=28.0),
    "3.8": dict(rim="55982", tyre="58090", outward=-1, hub=20, tyre_off=0, spacer=False, r=38.0, w=34.0),
    "4.6": dict(rim="56145", tyre="55978", outward=1, hub=20, tyre_off=0, spacer=True, r=46.2, w=56.0),
    "5.4": dict(rim="56904", tyre="30699", outward=1, hub=20, tyre_off=0, spacer=False, r=54.5, w=36.0),
    "5.4w": dict(rim="56145", tyre="44309", outward=1, hub=20, tyre_off=0, spacer=True, r=54.0, w=54.0),
}
for _k, _v in SIZES.items():
    _v["reach"] = (10.0 if _v["spacer"] else 0.0) + _v["hub"] + _v["tyre_off"] + _v["w"] / 2.0

CLEAR = 0.15              # studs of air between the tyre and the nearest body cell of its wheel well

WHEEL_DOC = """wheel(x, y, z, side, size="3.8", rim="light bluish grey", mount="black") -> Wheel
  One road wheel on a real axle: a Technic brick 1 x 2 with axle hole (the mount), an axle, the rim and the tyre.
  (x, y, z) is the minimum corner of the mount, which lies along y: it fills x..x+1, y..y+2, z..z+3. side = "left"
  or "right" is the way the wheel points. The axle line is at y + 1, height z + 1.75. Inside `with symmetric(x=...)`
  the opposite wheel is added too. In a hand-built chassis the mount must stand on studs or be held from above.
  Sizes (tyre diameter; tyre width; reach = how far the tyre's outer face stands out from the mount's outer face;
  arch = how far the top of the wheel well is above z):
%s
  w = wheel(...) gives w.axle_y, w.axle_z, w.radius (plates), w.bottom and w.top (z of the tyre's lowest and highest
  point), w.x0 and w.x1 (the tyre's extent across the car). All wheels of a car use the same z and size.
well(x, y, z, side, size, arch=True) -> shapes for the shapes list of shell(): everything the wheel(x, y, z, side,
  size) call with the same arguments needs from the body - the wheel well (cut from the mount's outer face outward,
  hugging the tyre, no lining walls), a pocket for the mount, a pad of floor around and over it that holds the mount
  (if the body's underside is higher than z there, the pad shows as an axle block under the floor), and a real
  wheel-arch brick in the body side over the tyre, in the body's own colour (a round arch 8 studs long for the
  larger tyres, 6 for the smaller). arch="black" (any colour) sets a thin flared arch strip in that colour instead:
  a wheel-arch trim 6 studs long that stands half a stud proud of the body side, with the body's own colour above
  it - the way to show arch extensions or flares. arch="round" builds a round wing instead: a half ring in the
  body's own colour (arch="round black": any colour) that stands 1.2 studs proud of the body side and curves over
  the tyre - the separate bulged wing of small and classic cars, the wide arch of a sports car. It exists for the
  4.6 and 5.4 tyres, is 8 studs long and reaches 11 to 12 plates above z; the body side behind it must be flat,
  upright and full (axle at least 5 studs from each end of the body, side at least 13 plates above z, nothing else
  standing proud there), and the wheel then goes one stud further out than the rule below says (x = body side + reach
  rounded up - 1: with the body side at x = 0 and reach 2.90, well(2, ...) and wheel(2, ...)), so that the tyre
  sits under the ring. arch=False leaves a plain cut-out. The body side must run flat
  past the wheel and reach down beside it for any of these pieces; otherwise a note says it was left out. The pad fills x..x+2 inboard, y-1..y+3, z..z+4: keep that space free of your own parts. With
  shell(mirror_x=...) list the left wells only.
  Stance, the way real cars sit: z is the level of the body's underside at the wheels (the mount is let into the
  floor), and the tyre reaches down to z + 1.75 - radius. With the ground at 0 choose z = round(radius - 1.75): the
  sills then sit z plates above the road.
  Across: the mount goes in the first column inboard of the well, x = body side + reach rounded up (left side at
  x = 0, reach 1.90 -> x = 2: the tyre sits 0.1 studs inside the body side). Leave at least 3 plates of body above
  the top of the well (z + arch)."""


def doc() -> str:
    rows = []
    for k, v in SIZES.items():
        rows.append(f"    \"{k}\": diameter {v['r'] / 10:.2f} studs = {2 * v['r'] / PLATE:.1f} plates, tyre "
                    f"{v['w'] / STUD:.1f} studs wide, reach {v['reach'] / STUD:.2f} studs, arch "
                    f"{math.ceil(HOLE_UP / PLATE + 2.5 * (v['r'] / STUD + CLEAR)):d} (rim {v['rim']}, tyre "
                    f"{v['tyre']})")
    return WHEEL_DOC % "\n".join(rows)


class Wheel:
    def __init__(self, **kw):
        self.__dict__.update(kw)

    def __repr__(self):
        return (f"Wheel({self.size} {self.side}: axle y={self.axle_y:g} z={self.axle_z:g}, tyre z "
                f"{self.bottom:.2f}..{self.top:.2f}, x {self.x0:.2f}..{self.x1:.2f})")


def _turn(a: float) -> np.ndarray:
    """Rotation taking a part's own z axis to the frame's x axis times a (a = +1 or -1), keeping it upright."""
    return np.array([[0.0, 0.0, a], [0.0, 1.0, 0.0], [-a, 0.0, 0.0]])


def wheel(frame, x, y, z, side, size="3.8", rim="light bluish grey", mount="black", _mirrored=False):
    b = frame.b
    key = str(size)
    if key not in SIZES:
        try:
            want = float(str(size).rstrip("w"))
            key = min(SIZES, key=lambda k: (abs(SIZES[k]["r"] / 10 - want), k.endswith("w") != str(size).endswith("w")))
        except ValueError:
            raise BuildError(f"wheel size must be one of {list(SIZES)}, got {size!r}")
    if side not in ("left", "right"):
        raise BuildError(f"wheel side must be 'left' or 'right', got {side!r}")
    for name, v in (("x", x), ("y", y), ("z", z)):
        if abs(v - round(v)) > 1e-6:
            raise BuildError(f"wheel {name} must be a whole number (the mount is a brick on the stud grid), got {v!r}")
    x, y, z = int(round(x)), int(round(y)), int(round(z))
    S = SIZES[key]
    mir = b._mirror
    busy = None
    if mir is not None:
        busy, mir["busy"] = mir["busy"], True
    try:
        u = -1.0 if side == "left" else 1.0
        brick = frame.add(MOUNT, x, y, z, mount, rot=90)
        xf = STUD * (x if side == "left" else x + 1)
        ya = -PLATE * z - HOLE_UP
        za = STUD * (y + 1)

        def put(part, colour, xc, R):
            info = b.info(part)
            L = np.eye(4)
            L[:3, :3] = R
            L[:3, 3] = (xc, ya, za)
            return b.place(info, b.colour(colour), frame.M @ L, frame, xc / STUD, y, z, 0, info["w"], info["d"])

        parts = [brick]
        gap = 10.0 if S["spacer"] else 0.0
        if S["spacer"]:
            parts.append(put(AXLE3, "black", xf + u * 10.0, np.eye(3)))        # 20 in the brick, bush, rim, 10 spare
            parts.append(put(HALF_BUSH, "light bluish grey", xf + u * 5.0, _turn(1.0)))
        else:
            parts.append(put(AXLE2, "black", xf, np.eye(3)))
        xr = xf + u * (gap + S["hub"])
        R = _turn(u * S["outward"])
        parts.append(put(S["rim"], rim, xr, R))
        xt = xr + u * S["tyre_off"]
        parts.append(put(S["tyre"], "black", xt, R))
    finally:
        if mir is not None:
            mir["busy"] = busy
    lo, hi = sorted((xt - S["w"] / 2, xt + S["w"] / 2))
    out = Wheel(size=key, side=side, parts=parts, brick=brick, axle_y=y + 1.0, axle_z=z + HOLE_UP / PLATE,
                radius=S["r"] / PLATE, bottom=z + (HOLE_UP - S["r"]) / PLATE, top=z + (HOLE_UP + S["r"]) / PLATE,
                x0=lo / STUD, x1=hi / STUD)
    if mir is not None and not busy and not _mirrored and frame.root:
        m = float(mir["x"])
        out.twin = wheel(frame, int(round(2 * m - x - 1)), y, z, "right" if side == "left" else "left", size=key,
                         rim=rim, mount=mount, _mirrored=True)
    return out


def well(x, y, z, side, size="3.8", arch=True):
    from .shell import cut
    from .sculpt import box
    from . import fittings as _fit
    key = str(size)
    if key not in SIZES:
        raise BuildError(f"well size must be one of {list(SIZES)}, got {size!r}")
    if side not in ("left", "right"):
        raise BuildError(f"well side must be 'left' or 'right', got {side!r}")
    for name, v in (("x", x), ("y", y), ("z", z)):
        if abs(v - round(v)) > 1e-6:
            raise BuildError(f"well {name} must be a whole number, like the wheel() it belongs to; got {v!r}")
    x, y, z = int(round(x)), int(round(y)), int(round(z))
    S = SIZES[key]
    r = S["r"] / STUD + CLEAR
    x0, x1 = (x - 40.0, float(x)) if side == "left" else (x + 1.0, x + 41.0)
    # three plates of floor around the mount and a fourth layer across its top: the body's own plate holds it
    pad = dict(box(x if side == "left" else x - 1, y - 1, z, 2, 4, 4, None), pad=True)
    pocket = cut(box(x, y, z, 1, 2, 3, None), walls=False)
    tyre = {"t": "tyre", "c": (y + 1.0, z + HOLE_UP / PLATE), "r": r, "a": (x0, x1), "color": None, "paint": False,
            "open": True}
    out = [pad, pocket, tyre]
    style = "" if isinstance(arch, bool) else str(arch).strip()
    if style == "round" or style.startswith("round "):
        # a round wing in the body colour (or the colour named after "round"); smaller tyres get the arch brick
        reach = int(math.ceil(S["reach"] / STUD - 1e-6))
        if key in _fit.RINGS:
            out.append(_fit.wing(x - reach if side == "left" else x + reach, y, z, side, key,
                                 color=style[5:].strip() or None))
            return out
        arch = True
    if arch:
        # an arch brick in the body side over the wheel; its opening ends just above the tyre
        flare = None if arch is True else arch                 # a colour: a thin flared strip in that colour
        pid, n, h, rise = _fit.ARCH_FLARE if flare else _fit.ARCHES[key]
        top = math.ceil(HOLE_UP / PLATE + 2.5 * (S["r"] / STUD + CLEAR))       # top of the well above z
        reach = int(math.ceil(S["reach"] / STUD - 1e-6))
        xs = x - reach if side == "left" else x + reach
        out.append(_fit.arch(xs, y + 1 - n // 2, z + top - rise, side, key, flare=flare))
    return out
