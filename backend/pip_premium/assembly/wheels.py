"""Reproducible wheel fits from the installed LDraw parts and measured set assemblies.

All offsets are expressed in the first part's frame. The guest cannot register
mates. Both part numbers and the full relative pose must match. A tyre can
stretch over its rim and a retaining pin can compress on the way into a bore.
Only that pair gets a compliant insertion path, never clearance through a third part.
"""

import re
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from ..geometry import Piece, placement

IDENTITY = (1, 0, 0, 0, 1, 0, 0, 0, 1)
QUARTER = (0, 0, 1, 0, 1, 0, -1, 0, 0)


@dataclass(frozen=True)
class Mate:
    offset: tuple
    rotation: tuple = IDENTITY
    # Direction to withdraw the second piece, in the first piece's frame.
    outward: tuple = (0, 0, -1)
    flexible: bool = False


# 75892-1 wheel.ldr uses a 18976c01 tyre/rim shortcut, 18978a face
# and 6562 (= 3749). The pin brick offsets are also recorded in docs/pip-helpers.md.
MATES = {
    ("18976.dat", "18978a.dat"): Mate((0, 0, -17)),
    ("18976.dat", "3749.dat"): Mate((0, 0, 10), QUARTER, (0, 0, 1)),
    ("18976.dat", "6562.dat"): Mate((0, 0, 10), QUARTER, (0, 0, 1)),
    ("2458.dat", "66727.dat"): Mate((0, 10, -20)),
    ("2458.dat", "13971.dat"): Mate((0, 10, -20)),
    ("2458.dat", "55981.dat"): Mate((0, 10, -30), (-1, 0, 0, 0, 1, 0, 0, 0, -1)),
}

# 40378 has a connect2 Technic pin along local -Z. At its opposite end
# the LDraw !HELP gives the complete seat and X rotation of 40379.
_DIAGONAL = 0.5**0.5
CURVED_MATES = {
    ("3700.dat", "40378.dat"): Mate((0, 10, -10), (-1, 0, 0, 0, 1, 0, 0, 0, -1)),
    ("40378.dat", "40379.dat"): Mate(
        (0, -36, 120), (1, 0, 0, 0, _DIAGONAL, -_DIAGONAL, 0, _DIAGONAL, _DIAGONAL),
        (0, -_DIAGONAL, _DIAGONAL),
    ),
}

# In the installed parts, 18975's outer pegholes open on local X at ±40
# and 3700's on Z at ±10. Both are centered at Y=10. These accept the
# compressible end of the axle pin. The wheel's cross bore takes its other end.
PIN_SEATS = {"18975.dat": (0, 40), "3700.dat": (2, 10)}
AXLE_PINS = {"3749.dat", "6562.dat"}

# Plain, straight X-axis shafts. Shouldered axles and stop pins are different.
AXLES = {f"{part}.dat": half for part, half in (
    (4519, 30), (3705, 40), (32073, 50), (3706, 60), (44294, 70), (3707, 80),
    (60485, 90), (3737, 100), (3708, 120),
)}
# Bore center, local Z, in the installed LDraw files. 56145's hub uses
# s/54087s09.dat with axl3hole.dat from Z=0 through Z=-20.
BORES = {"3700.dat": (0, 10, 0), "32064a.dat": (0, 10, 0), "3713.dat": (0, 0, 0),
         "56145.dat": (0, 0, -10), "18976.dat": (0, 0, 0)}


@dataclass(frozen=True)
class Fit:
    outward: np.ndarray
    reversible: bool
    interference_fit: bool
    kind: str = "mate"


# Central, keyed Z bores only. The four eccentric holes on 3649 are distinct.
# Each entry is the half depth that must be fully engaged on a shaft.
# The common 85489s01 insert uses axlehol4 from local Z -10 to +10.
# The offset round pin seats remain separate measured ports.
KEYED_SEATS = {
    "3648.dat": 10, "3649.dat": 10, "32123.dat": 5, "32123a.dat": 5,
    "85489a.dat": 10, "85489b.dat": 10,
    # 41530 uses axl2hole along Z. 6041 models its cross and rim
    # explicitly. Cover the full hub including its recessed collars.
    "6041.dat": 12, "41530.dat": 10,
}
SHORT_AXLES = {"3704.dat": 20, "32062.dat": 20}


def axle_fit(shaft, receiver, *, gears=False):
    bore = BORES.get(receiver.name)
    depth = KEYED_SEATS.get(receiver.name, 0) if gears else 0
    length = AXLES.get(shaft.name)
    if depth:
        bore = (0, 0, 0)
        length = length or SHORT_AXLES.get(shaft.name)
    if length is None or bore is None:
        return None
    axes = receiver.rotation.T @ shaft.rotation
    if abs(axes[2, 0]) < .999999:
        return None
    if receiver.name != "3700.dat" and np.max(abs(axes[:2, 1])) < .999999:
        return None  # cross-shaped key must line up, unlike the round 3700 bore
    delta = receiver.rotation.T @ (shaft.xyz - receiver.xyz) - bore
    if np.linalg.norm(delta[:2]) > .01:
        return None
    # Existing fits require the centreline. Cover the whole new gear or half bush.
    if abs(delta[2]) + depth > length + .01:
        return None
    return Fit(shaft.rotation[:, 0], True, receiver.name == "56145.dat", "axle")


def pin_fit(receiver, pin, sign):
    if receiver.name not in PIN_SEATS:
        return None
    axis, distance = PIN_SEATS[receiver.name]
    delta = receiver.rotation.T @ (pin.xyz - receiver.xyz) - (0, 10, 0)
    outward = receiver.rotation[:, axis] * np.sign(delta[axis])
    # Pin points along local -X. Its collar must sit at the bore mouth.
    if outward @ pin.rotation[:, 0] < .999999:
        return None
    delta[axis] = abs(delta[axis]) - distance
    if np.linalg.norm(delta) > .01:
        return None
    return Fit(sign * outward, False, False, "pin")


# The 3673 has a central stop and two compressible connect.dat ends.
# Only the exact mouth of the crank hole or a full depth beam hole can
# release axially. The static plastic tests still run at both resolutions.
BEAM_SPANS = {"32524.dat": 60, "32525.dat": 100, "41239.dat": 120, "32278.dat": 140}


CRANK_PINS = {"3673.dat", "32556.dat", "4274.dat"}


def crank_pin_fit(receiver, pin, sign):
    if pin.name not in CRANK_PINS:
        return None
    offset = receiver.rotation.T @ (pin.xyz - receiver.xyz)
    if receiver.name == "85489a.dat":
        axis = 2
        center = np.array([0., -20., 0.])
    elif receiver.name == "3700.dat":
        axis = 2
        center = np.array([0., 10., 0.])
    elif receiver.name in BEAM_SPANS and pin.name != "4274.dat":
        axis = 1
        z = 20 * round(offset[2] / 20)
        if abs(z) > BEAM_SPANS[receiver.name]:
            return None
        center = np.array([0., 0., z])
    else:
        return None
    if pin.name == "32556.dat":
        # The asymmetric 3L pin has a stop at local X -10. Full-depth
        # 20-LDU seats are centered at -20, 0 and +20 only. Withdrawal
        # must move the stop away from the entire engaged bore.
        along = pin.rotation[:, 0]
        if abs(receiver.rotation[:, axis] @ along) < .999999:
            return None
        delta = receiver.rotation @ (center - offset)
        for seat in (-20, 0, 20):
            if np.linalg.norm(delta - seat * along) <= .01:
                return Fit(sign * (1 if seat < 0 else -1) * along, False, False, "pin")
        return None
    direction = np.sign(offset[axis])
    outward = receiver.rotation[:, axis] * direction
    center[axis] = direction * 10
    # 4274 has the same compressible connect.dat shaft as one end of
    # 3673, but only at local -X. Its +X stud must face out of the bore.
    alignment = outward @ pin.rotation[:, 0]
    if pin.name == "4274.dat" and alignment < .999999:
        return None
    if abs(alignment) < .999999 or np.linalg.norm(center - offset) > .01:
        return None
    return Fit(sign * outward, False, False, "pin")


class WheelFits:
    def __init__(self, library, *, gears=False):
        self.gears = gears
        self.library = library
        self.mates = dict(MATES)
        if gears:
            self.mates.update(CURVED_MATES)
        self.shortcuts = {}
        # Only official two-part rim + tyre shortcuts in the trusted library.
        for name, title in library.titles.items():
            if not (title.startswith("Wheel Rim") and "Tyre" in title and name in library.files):
                continue
            lines = library.files[name].read_text(errors="replace").splitlines()
            if not any(line.startswith("0 !LDRAW_ORG Shortcut ") for line in lines):
                continue
            children = [placement(line) for line in lines if line.startswith("1 ")]
            if len(children) != 2:
                continue
            rim, tyre = children
            if library.titles.get(rim.name, "").startswith("Tyre "):
                rim, tyre = tyre, rim
            if not (library.titles.get(rim.name, "").startswith("Wheel Rim")
                    and library.titles.get(tyre.name, "").startswith("Tyre ")):
                continue
            self.shortcuts[name] = children
            delta = rim.rotation.T @ (tyre.xyz - rim.xyz)
            rotation = rim.rotation.T @ tyre.rotation
            # Only axially mounted round pairs in the same local Z frame.
            if np.linalg.norm(delta[:2]) < .01 and np.allclose(rotation, np.eye(3)):
                self.mates[rim.name, tyre.name] = Mate(tuple(delta), flexible=True)
        self.names = {name for pair in self.mates for name in pair} | AXLES.keys() | BORES.keys() | PIN_SEATS.keys()
        if gears:
            self.names.update(KEYED_SEATS, SHORT_AXLES, BEAM_SPANS, CRANK_PINS)
        mount_radius = max(np.linalg.norm(spec.offset) for spec in self.mates.values())
        # The outside holes on a 15L beam are farther from its center
        # than the longest shaft. Include the full offset of a 3L pin.
        pin_radius = np.hypot(max(BEAM_SPANS.values()), 20) if gears else 0
        self.radius = max(max(AXLES.values()) + 10, mount_radius, pin_radius) + .1
        self.alias = lru_cache(maxsize=512)(self._alias)

    def _alias(self, name):
        if name not in self.library.titles:
            match = re.fullmatch(r"\d+(?:-\d+)? - (\d[a-z0-9_]+\.dat)", name)
            if not match or match[1] not in self.library.titles:
                return name
            name = match[1]
        if self.library.titles[name].startswith("="):
            lines = self.library.files[name].read_text(errors="replace").splitlines()
            rows = [placement(line) for line in lines if line.startswith("1 ")]
            if (len(rows) == 1 and rows[0].name in self.library.titles and rows[0].color == 16
                    and not rows[0].xyz.any() and np.array_equal(rows[0].rotation, np.eye(3))):
                return rows[0].name
        return name

    def resolve(self, parts):
        """Expand reference shortcuts only. Never follow a source-supplied file path."""
        for p in parts:
            name = self.alias(p.name)
            if name in self.shortcuts:
                for child in self.shortcuts[name]:
                    color = p.color if child.color == 16 else child.color
                    yield Piece(child.name, color, p.xyz + p.rotation @ child.xyz,
                                p.rotation @ child.rotation, p.section)
            else:
                yield Piece(name, p.color, p.xyz, p.rotation, p.section)

    def match(self, a, b):
        """Return an allowed withdrawal vector of b away from a, or None."""
        if a.name not in self.names or b.name not in self.names:
            return None
        if a.name in AXLES or b.name in AXLES or (self.gears and (a.name in SHORT_AXLES or b.name in SHORT_AXLES)):
            return axle_fit(a, b, gears=self.gears) or axle_fit(b, a, gears=self.gears)
        if self.gears and (a.name in CRANK_PINS or b.name in CRANK_PINS):
            return crank_pin_fit(a, b, 1) or crank_pin_fit(b, a, -1)
        if b.name in AXLE_PINS and a.name in PIN_SEATS:
            return pin_fit(a, b, 1)
        if a.name in AXLE_PINS and b.name in PIN_SEATS:
            return pin_fit(b, a, -1)
        spec = self.mates.get((a.name, b.name))
        sign = 1
        if not spec:
            a, b = b, a
            spec = self.mates.get((a.name, b.name))
            sign = -1
        if not spec:
            return None
        if np.linalg.norm(a.xyz + a.rotation @ spec.offset - b.xyz) > 0.01:
            return None
        if not np.allclose(a.rotation.T @ b.rotation, np.reshape(spec.rotation, (3, 3)), atol=1e-5, rtol=0):
            return None
        kind = "rim-tyre" if spec.flexible else "mate"
        return Fit(sign * (a.rotation @ spec.outward), spec.flexible, spec.flexible, kind)
