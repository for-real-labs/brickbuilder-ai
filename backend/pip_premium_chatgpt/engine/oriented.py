"""Separating-axis test for plate panels turned around a registered bearing."""

from dataclasses import dataclass

import numpy as np

from .parts import RECESSES, profile


@dataclass
class Body:
    center: np.ndarray
    axes: np.ndarray
    half: np.ndarray

    @classmethod
    def from_bounds(cls, lo, hi):
        a = np.array(lo)
        b = np.array(hi)
        return cls((a + b) * 0.5, np.eye(3), (b - a) * 0.5)

    @classmethod
    def from_profile(cls, p, g):
        return cls(p.xyz + p.matrix @ ((g.high + g.low) * 0.5), p.matrix, (g.high - g.low) * 0.5)

    def box(self):
        ext = np.abs(self.axes) @ self.half
        return self.center - ext, self.center + ext

    @staticmethod
    def regions(p):
        """Conservative volumes around tapered overhangs, excluding top studs.

        A drooping leaf extends well below the mounting plate. Subdivide along
        its length so the lower blades miss the supporting brick. The small
        three-leaf plate also has tips above the stud plane.
        """
        if p.part in ("48092", "5152", "27507", "80015"):
            # Bound the annulus in transverse strips. The innermost arc
            # uses chords of 7.5 degrees, so bound it by its apothem.
            outer = 60 if p.part == "5152" else 80
            height = 8 if p.part in ("27507", "80015") else 24
            inner = (outer - 20) * np.cos(np.pi / 24)
            tabs = []
            if p.part == "80015":
                tabs = [((-20, 0, -80), (0, 8, -60)), ((60, 0, 0), (80, 8, 20))]
            return tabs + [
                (
                    (x, 0, -np.sqrt(outer**2 - x**2)),
                    (x + 2, height, -np.sqrt(max(0, inner**2 - (x + 2) ** 2))),
                )
                for x in range(0, outer, 2)
            ]
        if p.part in ("14417", "22890", "14418"):
            body = ((-20, 0, -10), (20, 8, 10))
            tip = {
                "14417": ((-8, -4, -28), (8, 12, -10)),
                "22890": ((20, -4, -8), (38, 12, 8)),
                "14418": ((20, -3.75, -10), (35, 11.75, 10)),
            }
            return [body, tip[p.part]]
        if p.part in ("47397", "47398"):
            # Width grows from 20 to 60 LDU along the 12-stud edge.
            # Bound each half-stud slice at its wider end.
            rows = []
            for k in range(24):
                z = -120 + 10 * k
                edge = -10 + 40 * (k + 1) / 24 + 0.06
                a, b = (-30, edge) if p.part == "47397" else (-edge, 30)
                rows.append(((a, 0, z), (b, 8, z + 10)))
            return rows
        if p.part == "35789":
            # Rear mounting brick and the rolled wheel opening. In the
            # center 40 LDU the apron ends above the axle (max y=17.01).
            return [
                ((-40, 0, 0), (40, 32, 20)),
                ((-40, 0, -30), (-20, 48, 0)),
                ((-20, 0, -30), (20, 18, 0)),
                ((20, 0, -30), (40, 48, 0)),
            ]
        if p.part == "85984":
            # The top rises from 4 to 15.6 LDU. Bound the high side of
            # each slab so a sloped pane can meet the edge of a roof.
            return [
                ((-20, -min(15.6, 4 + 0.6 * (z + 11)), z), (20, 0, z + 1))
                for z in range(-10, 10)
            ]
        if p.part in RECESSES:
            spec = profile(p.part)
            sections = []
            for row, rise in enumerate(RECESSES[p.part]):
                lo, hi = spec.low.copy(), spec.high.copy()
                lo[2] += 20 * row
                hi[2] = lo[2] + 20
                hi[1] -= 8 * rise
                sections.append((lo, hi))
            return sections
        return {
            # The handle projects above the stud plane only beyond the plate.
            "26047": [((-10, 0, -10), (10, 8, 10)), ((-10, -4, -26), (10, 8, -10))],
            "41749": [((-50, 0, -140), (10, 48, -20)), ((-50, 0, -20), (10, 24, 20))],
            "41750": [((-10, 0, -140), (50, 48, -20)), ((-10, 0, -20), (50, 24, 20))],
            "13547": [((-10, 0, -70), (10, 24, -30)), ((-10, 8, -30), (10, 24, 10))],
            "24201": [((-10, 0, -10), (10, 16, 10)), ((-10, 8, 10), (10, 16, 30))],
            "32803": [((-20, 0, -10), (20, 16, 10)), ((-20, 8, 10), (20, 16, 30))],
            # Only the top flange spans the full stud depth. The side
            # fingers are 12 LDU deep around the transverse pivot.
            "3938": [((-20, 0, -10), (20, 2, 10)), ((-20, 2, -6), (20, 16, 6))],
            "3937": [
                ((-20, 10, -10), (20, 24, -8)),
                ((-20, 6.9, -8), (20, 24, -7.3)),
                ((-20, 4, -7.3), (20, 24, -4)),
                ((-20, 2, -4), (20, 24, 10)),
            ],
            # The pane slopes from z=0 at the top to -20 at y=92.
            "6267": [
                ((-120, y, -min(20, (y + 8) * 20 / 92)), (120, y + 8, 20)) for y in range(0, 96, 8)
            ],
            "4070": [((-10, 0, -6), (10, 20, 10)), ((-10, 20, -10), (10, 24, 10))],
            "27261": [((-20, 0, -10), (20, 8, 10)), ((-20, 0, -41.08), (20, 16, -10))],
            "87747": [((-7.5, -19, -10), (7.5, 4, 10)), ((-7.5, -40, -10), (7.5, -19, 20))],
            "73825": [((-10, 0, -10), (10, 8, 10)), ((-10, -32, -14), (10, 8, -10))],
            "36840": [((-10, 0, -10), (10, 8, 10)), ((-10, -12, -14), (10, 8, -10))],
            "36841": [((-10, 0, -10), (10, 8, 10)), ((-10, 0, -14), (10, 20, -10))],
            "99207": [((-20, 0, -10), (20, 8, 10)), ((-20, -32, -14), (20, 8, -10))],
            "99781": [((-20, 0, -10), (20, 8, 10)), ((-20, 0, -14), (20, 20, -10))],
            "44728": [((-20, 0, -10), (20, 8, 10)), ((-20, 0, -14), (20, 40, -10))],
            # Stud row is recessed one plate behind the round lip.
            "6081": [((-40, 0, -30), (40, 32, -10)), ((-40, 8, -10), (40, 32, 10))],
            "48336": [((-20, 0, -10), (20, 8, 10)), ((-20, -4, -26), (20, 8, -10))],
            "60470a": [((-20, 0, -10), (20, 8, 10)), ((-14, -5.45, -24.03), (14, 9.45, -10))],
            "60471": [((-20, 0, -10), (20, 8, 10)), ((-9, -4, -26), (9, 8, -10))],
            "44567b": [((-20, 0, -10), (20, 8, 10)), ((-9, -5.38, -25.35), (9, 8, -10))],
            "6148": [((-20, 0, -16), (20, 8, 16)), ((20, 0, -35), (140, 33, 35))],
            "3565": [((-20, 0, -90), (20, 21, -30)), ((-20, 0, -30), (20, 8, 30))],
            "30176": [((-10, 0, -10), (10, 24, 10)), ((6, 0, -39), (49, 19, 39))],
            "32607": [
                ((-10, 0, -10), (10, 8, 10)),
                ((-10, -4, -26), (28, 4, -10)),
                ((10, -4, -10), (28, 4, 10)),
                ((4, -1, -10), (10, 0, -4)),
            ],
            "6255": [((-11, 0, -9), (11, 16, 12)), ((-47, -28, -34), (47, 0, 55))],
        }[p.part]

    def segments(self, p):
        if p.part == "35787":
            # The mesh lies entirely inside x + z <= 0, x,z >= -20.
            # Use a box along that diagonal after the ordinary bounds test.
            # Its outer face is the separating plane of two opposed tiles.
            q = np.sqrt(0.5)
            axes = np.array([[q, 0, -q], [0, 1, 0], [q, 0, q]])
            center = p.xyz + self.axes @ [-10, 4, -10]
            return [Body(center, self.axes @ axes, np.array([20 * q, 4, 40 * q]))]
        result = []
        for lo, hi in self.regions(p):
            box = Body.from_bounds(lo, hi)
            result.append(Body(p.xyz + self.axes @ box.center, self.axes, box.half))
        return result

    def intersects(self, other, epsilon=0.05):
        # Face normals first. For parallel frames this is sufficient.
        delta = self.center - other.center
        a, b = self.axes, other.axes
        c = np.abs(a.T @ b)
        if np.any(np.abs(delta @ a) >= self.half + c @ other.half - epsilon):
            return False
        if np.any(np.abs(delta @ b) >= other.half + c.T @ self.half - epsilon):
            return False
        if np.max(c) > 1 - 1e-8:
            return True
        axes = np.cross(a.T[:, None, :], b.T[None, :, :]).reshape(-1, 3)
        size = np.linalg.norm(axes, axis=1)
        keep = size > 1e-8
        directions = axes[keep] / size[keep, None]
        return bool(
            np.all(
                np.abs(directions @ delta)
                < np.abs(directions @ a) @ self.half + np.abs(directions @ b) @ other.half - epsilon
            )
        )
