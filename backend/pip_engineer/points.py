"""Exchange paired stepped projections for tapered ends in their local frame."""

from dataclasses import replace

import numpy as np

from .frames import frame
from .surfaces import crossings


def points(parts):
    rails = [(i, p) for i, p in enumerate(parts) if p.part == "3666"]
    for i, upper in rails:
        if upper.color != 0:
            continue
        lower = next(
            (
                p
                for _, p in rails
                if p.color == upper.color
                and np.allclose(p.matrix, upper.matrix, atol=0.0001)
                and np.allclose(p.xyz, upper.xyz + upper.matrix @ [0, 40, 0], atol=0.01)
            ),
            None,
        )
        if lower is None:
            continue
        # Require a stepped upper edge and matching single lower stop.
        expected = {
            (50, 0): "54200",
            (30, 0): "54200",
            (-10, -8): "3623",
            (50, 40): "54200",
        }
        remove = {i}
        for j, p in enumerate(parts):
            if p.color != upper.color or p.part not in ("54200", "3623"):
                continue
            x, y, z = upper.matrix.T @ (p.xyz - upper.xyz)
            key = round(x), round(y)
            if (
                expected.get(key) == p.part
                and abs(z) + abs(x - key[0]) + abs(y - key[1]) < 0.02
            ):
                remove.add(j)
                del expected[key]
        if expected:
            continue
        rest = [p for j, p in enumerate(parts) if j not in remove]
        rotation = upper.matrix @ np.array(frame(yaw=-90)[1])
        change = [
            replace(upper, part="3623", xyz=upper.xyz + upper.matrix @ [-30, 0, 0]),
            replace(
                upper,
                part="61406p05",
                matrix=rotation,
                xyz=upper.xyz + upper.matrix @ [-10, -8, -10],
            ),
            replace(
                lower,
                part="49668",
                matrix=rotation,
                xyz=lower.xyz + lower.matrix @ [50, -8, 0],
            ),
        ]
        if next(crossings(change + rest, {0, 1, 2}), None) is None:
            return rest + change, upper.section
    return side_points(parts)


def side_points(parts):
    """Turn parallel plate tips sideways on three adjacent side-stud bricks."""
    for upper in parts:
        if upper.part != "3666" or upper.color != 0:
            continue
        basis = upper.matrix
        sites = {}
        for i, p in enumerate(parts):
            pt = basis.T @ (p.xyz - upper.xyz)
            if np.max(abs(pt)) <= 80 and np.max(abs(pt - pt.round())) < 0.01:
                sites[(p.part, *pt.round())] = i

        def find(pid, x, y, z=0, locations=sites):
            return locations.get((pid, x, y, z))

        # Two parallel six-stud beams, each with its two innermost studs
        # sandwiched between plates. The lower beam carries a small insert.
        rails = [find("3666", 0, y) for y in (0, 48)]
        caps = [find("54200", 50, y) for y in (0, 48)]
        seats = [find("3023", -40, y) for y in (-8, 8, 40, 56)]
        insert = [find("3023", 0, 40), find("3069b", 0, 32)]
        mounts = []
        for y in (-8, 16, 40):
            for width, pid in enumerate(("3005", "3004", "3622", "3010"), 1):
                j = find(pid, -30 - 10 * (width - 1), y, -20)
                if j is not None:
                    mounts.append((j, width, y))
                    break
        if len(mounts) != 3 or None in rails + caps + seats + insert:
            continue
        if any(parts[i].color != 0 for i in rails + caps) or any(
            not np.allclose(parts[i].matrix, basis, atol=0.0001)
            for i in rails + [j for j, _, _ in mounts]
        ):
            continue
        trial = list(parts)
        for j in rails:
            trial[j] = replace(
                parts[j], part="3023", xyz=parts[j].xyz - basis[:, 0] * 40
            )
        for j, width, y in mounts:
            brick = parts[j]
            trial[j] = replace(
                brick, part="87087", xyz=upper.xyz + basis @ [-30, y, -20]
            )
            if width > 1:
                trial.append(
                    replace(
                        brick,
                        part=("3005", "3004", "3622")[width - 2],
                        xyz=brick.xyz - basis[:, 0] * 10,
                    )
                )
        skip = set(caps + insert)
        trial = [q for j, q in enumerate(trial) if j not in skip]
        # Clock the two points independently. Stagger depth so each can
        # rotate without striking the insert on the middle post.
        for y, lift, angle, sign in [(2, 2, -4, 1), (26, 3, 0, 0), (50, 5, -10, -1)]:
            ref = parts[rails[0] if sign == 1 else rails[1]]
            color = ref.color if sign else parts[insert[0]].color
            root = frame(pitch=90)
            pose = frame(y=lift, yaw=angle, parent=root)
            items = [("4073", frame(y=h + 1, parent=root)) for h in range(lift)]
            if sign:
                items.append(
                    ("61406p05", frame(y=1, z=sign * 0.5, yaw=-90, parent=pose))
                )
            else:
                items.append(("3710", frame(x=1.5, y=1, parent=pose)))
                for x, yaw in [(2, 90), (3, -90)]:
                    items.append(("54200", frame(x=x, y=1, yaw=yaw, parent=pose)))
            for pid, (pt, rot) in items:
                trial.append(
                    replace(
                        ref,
                        part=pid,
                        color=color,
                        xyz=upper.xyz + basis @ (np.array([-30, y, -30]) + pt),
                        matrix=basis @ rot,
                    )
                )
        return trial, upper.section or "side mounts"
    return parts, None
