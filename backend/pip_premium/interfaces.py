"""Rigid instances and the mounting contract shared by the layout, author and validator."""

from dataclasses import replace

import numpy as np
from pydantic import ConfigDict, Field, model_validator

from . import grid, kit
from .assembly import modules
from .assembly.fit import TOL, contacts
from .focus_plan import Data, Module, Plan

MAX_QUESTIONS = 6
OPTIONS_PER_QUESTION = 5
MAX_STUDIES = MAX_QUESTIONS * OPTIONS_PER_QUESTION

# A mirror in world X needs a corresponding reflection in the part's local
# frame. Only centered symmetric shapes and known LDraw counterpart pairs qualify.
PAIRS = (("43722", "43723"), ("41769", "41770"), ("24299", "24307"))
OPPOSITE = {name: other for a, b in PAIRS for name, other in ((a, b), (b, a))}
SYMMETRIC = {str(pid) for table in (grid.P, grid.B, grid.T) for pid in table.values()} | {
    "87087",
    "3023",
    "36840",
    "36841",
    "4073",
    "6141",
    "98138",
    "3062b",
    "2412b",
    "15068",
    "50950",
    "24309",
    "93273",
    "3039",
    "3040b",
    "3298",
    "3659",
    "92950",
    "18973",
    "18897",
}
MIRROR_X = np.diag([-1, 1, 1])
Point = tuple[float, float, float]


def ldu(point):
    x, z, h = point
    return np.array([x * 20, -h * 8, z * 20])


class Copy(Data):
    model_config = ConfigDict(extra="forbid")
    shift: Point
    pivot: Point = (0, 0, 0)
    yaw: float = Field(default=0, ge=-360, le=360)
    pitch: float = Field(default=0, ge=-360, le=360)
    roll: float = Field(default=0, ge=-360, le=360)
    mirror: bool = False

    @model_validator(mode="after")
    def bounded(self):
        if max(map(abs, self.shift + self.pivot)) > 2048:
            raise ValueError("Instance lies outside the design space")
        return self

    def axes(self):
        rigid = np.array(kit.mul(kit.ry(self.yaw), kit.rx(self.pitch), kit.rz(self.roll))).reshape(3, 3).round(12)
        return rigid @ MIRROR_X if self.mirror else rigid

    def point(self, xyz):
        pivot = ldu(self.pivot)
        return pivot + self.axes() @ (xyz - pivot) + ldu(self.shift)

    def place(self, parts):
        result = []
        axes = self.axes()
        for piece in parts:
            name = piece.name
            rotation = axes @ piece.rotation
            if self.mirror:
                part = name[:-4]
                if part not in SYMMETRIC and part not in OPPOSITE:
                    raise ValueError(
                        f"No verified handed mate for {part}. Use a symmetric shape or a separate design."
                    )
                name = OPPOSITE.get(part, part) + ".dat"
                rotation = rotation @ MIRROR_X
            result.append(replace(piece, name=name, xyz=self.point(piece.xyz), rotation=rotation))
        return result


class Mount(Data):
    model_config = ConfigDict(extra="forbid")
    parent: int = Field(ge=1, le=8)
    # A nominal stud center in absolute grid cells and plates. Non-stud joints
    # use the requested parent and approach plus a measured pin, bar or axle.
    stud: Point | None = None
    outward: Point | None = None
    clearance: str = Field(max_length=240)

    @model_validator(mode="after")
    def interface(self):
        if self.stud is None and self.outward is None:
            raise ValueError("Specify a mounting stud or withdrawal vector")
        if self.outward is not None and abs(np.linalg.norm(self.outward) - 1) > 1e-4:
            raise ValueError("Use a unit vector for withdrawal")
        return self


class Design(Module):
    model_config = ConfigDict(extra="forbid")
    studies: list[int] = Field(default_factory=list, max_length=2)
    mount: Mount | None = None
    copies: list[Copy] = Field(default_factory=list, max_length=15)

    @property
    def count(self):
        return 1 + len(self.copies)


class Layout(Plan):
    model_config = ConfigDict(extra="forbid")
    modules: list[Design] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def dependencies(self):
        if self.modules[0].mount or self.modules[0].copies:
            raise ValueError("Use one connected foundation without a mount or copies")
        for index, module in enumerate(self.modules):
            if module.dx or index and (not module.mount or module.mount.parent > index):
                raise ValueError("Use copies, no dx. Each mount needs an earlier parent numbered from 1.")
            if len(set(module.studies)) != len(module.studies) or any(
                i < 1 or i > MAX_STUDIES for i in module.studies
            ):
                raise ValueError(f"Choose up to two distinct study numbers from 1 to {MAX_STUDIES}")
        if sum(m.count for m in self.modules) > 40:
            raise ValueError("Group repeated details into larger connected modules")
        return self

    def start(self, index):
        return sum(m.count for m in self.modules[:index])


def check_instances(studio, plan, index, accepted, parts):
    """Validate all placements before committing any. A copied mount must hit the same parent design."""
    design = plan.modules[index]
    candidate = list(accepted)
    for transform in [Copy(shift=(0, 0, 0)), *design.copies]:
        instance = transform.place(parts)
        axis = design.mount.outward if design.mount else None
        outward = transform.axes() @ axis if axis else None
        unit = modules.check(studio, candidate, instance, outward=outward, explain=len(candidate) == len(accepted))
        if design.mount:
            mount = design.mount
            start = plan.start(mount.parent - 1)
            parents = candidate[start : plan.start(mount.parent)]
            fixed = [p for u in parents for p in u.parts]
            sites = {}
            links = contacts(fixed + instance, studio.profiles, sites)
            split = len(fixed)
            if not any(j < split for row in links[split:] for j in row):
                raise ValueError(f"{design.name} misses planned parent {mount.parent}")
            if mount.stud is not None:
                anchor = transform.point(ldu(mount.stud) + [10, 0, 10])
                if not any(
                    np.linalg.norm(anchor - point) < TOL
                    for (a, b), points in sites.items()
                    if a < split <= b
                    for point in points
                ):
                    raise ValueError(f"Connect the planned stud at world LDU {anchor.round(3).tolist()}")
        candidate.append(unit)
    return candidate
