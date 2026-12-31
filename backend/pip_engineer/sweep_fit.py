"""Search groups of swept fronds together, then replay and validate the source."""

import ast
import itertools
import random
import re
import shutil
from dataclasses import replace
from functools import lru_cache
from time import monotonic

import numpy as np

from pip_premium_chatgpt.engine.ldraw import geometry

from .fanfit import hits, make_pose
from .frames import frame, swivel_geometry
from .infill import bounds
from .spatial_plan import targets
from .surfaces import crossings
from .workshop import instances


def mounts(p):
    for i in range(1, len(p) - 3):
        if (
            p[i].part != "87087"
            or p[i + 1].part != "87087"
            or p[i - 1].part != "85861"
            or p[i + 2].part != "85861"
        ):
            continue
        j = i - 1
        while (
            j > 0
            and p[j - 1].part == "85861"
            and np.linalg.norm(p[j].xyz - p[j - 1].xyz - [0, 0, -8]) < 0.01
        ):
            j -= 1
        k = i + 2
        while k < len(p) and p[k].part == "85861":
            k += 1
        if (
            k == len(p)
            or not np.allclose(p[j].matrix, frame(pitch=90)[1])
            or p[k].part not in ("3710", "3023", "3666", "3020")
        ):
            continue
        stop = next(
            (m + 1 for m in range(k, min(len(p), k + 20)) if p[m].part == "3565"), None
        )
        if stop:
            yield j, i, k, stop


def options(p, m):
    j, i, k, stop = m
    base = p[j].xyz + [0, 0, 8]
    bar = p[k - 1]
    basis = bar.matrix
    a = np.degrees(np.arcsin(np.clip(basis[2, 0], -1, 1)))
    root = basis @ np.array(frame(roll=-a)[1])
    side = 1 if np.dot(root[:, 0], p[i].matrix[:, 0]) > 0 else -1
    for s in (side, -side):
        for reach in range(1, 5):
            local = swivel_geometry(a, s, reach)
            for lift in range(1, 11):
                shaft = [
                    replace(p[j], xyz=base - [0, 0, 8 * n]) for n in range(1, lift + 1)
                ]
                row = [
                    replace(
                        p[j],
                        part=pid,
                        xyz=shaft[-1].xyz + root @ pos,
                        matrix=root @ mat,
                    )
                    for pid, (pos, mat) in local
                ]
                offset = row[-1].xyz - bar.xyz
                blade = [replace(q, xyz=q.xyz + offset) for q in p[k:stop]]
                yield (
                    np.linalg.norm(offset) + lift + reach,
                    (lift, s, reach),
                    shaft + row + blade,
                )


def groups_for(p):
    groups = list(mounts(p))
    skip = {idx for j, i, k, t in groups for idx in range(j, t)}
    fixed = [q for i, q in enumerate(p) if i not in skip]
    return groups, fixed


def seats(parts):
    """All outward studs in the frontal plane, including side studs of upright bricks."""
    return {
        tuple(np.round(p.xyz + p.matrix @ stud[:3], 3))
        for p in parts
        for stud in geometry(p.part).studs
        if (p.matrix @ stud[3:])[2] < -0.999
    }


def poses(p, m, fixed, n, wide, deadline):
    j, _i, k, t = m
    root = p[j].xyz + [0, 0, 8]
    side = round(float(p[k - 1].matrix[:, 2] @ (p[t - 1].xyz - p[k - 1].xyz)) / 20)
    lo, hi = bounds(fixed)
    allowed = seats(fixed)
    poss = []
    for x in range(-4, 5) if wide else range(-2, 3):
        for z in range(-3, 7) if wide else range(-2, 3):
            site = root + [x * 20, -z * 20, 0]
            if tuple(site) in allowed and not hits(
                make_pose([replace(p[j], xyz=site - [0, 0, 8])]), fixed, lo, hi
            ):
                poss.append((x, z, site))
    if not poss:
        return
    choices = list(options(p, m))
    rng = random.Random(n + 200 * wide)
    tested = set()
    for it in range(4800 if wide else 850):
        if monotonic() > deadline:
            raise TimeoutError
        x, z, site = rng.choice(poss)
        a = rng.choice(
            [0, -6, 6, 12, -12, 18, -18, 24, -24, 30, -30]
            if wide
            else [0, 0, 0, -6, 6, 12, -12, 18, -18]
        )
        if it < 65:
            x, z, site = min(poss, key=lambda a: abs(a[0]) + abs(a[1]))
            a = 0
        _, key, row = rng.choice(choices)
        lift, s, reach = key
        ox, oz = rng.choice([0, 0, -1, -2]), rng.choice([0, 0, -side])
        params = x, z, a, lift, s, reach, ox, oz
        if params in tested:
            continue
        tested.add(params)
        orient = p[j].matrix @ np.array(frame(yaw=a)[1]) @ p[j].matrix.T
        off = p[k - 1].matrix @ [ox * 20, 0, oz * 20]
        r0 = lift + 2 + reach
        moved = [
            replace(
                q,
                xyz=site + orient @ (q.xyz - root + (off if index >= r0 else 0)),
                matrix=orient @ q.matrix,
            )
            for index, q in enumerate(row)
        ]
        if hits(make_pose(moved[:r0]), fixed, lo, hi):
            continue
        if hits(make_pose(moved[r0:]), fixed, lo, hi):
            continue
        if next(crossings(moved), None):
            continue
        yield params, moved


def choose(sols, deadline):
    @lru_cache(30000)
    def compatible(a, i, b, j):
        x = sols[a][i][1]
        y = sols[b][j][1]
        return not hits(make_pose(x), y, *bounds(y))

    def search(active, chosen):
        if monotonic() > deadline:
            raise TimeoutError
        if not active:
            return chosen
        a = min(active, key=lambda a: len(active[a]))
        for i in active[a]:
            rest = {}
            for b in sorted(set(active) - {a}, key=lambda b: abs(b - a)):
                rest[b] = [j for j in active[b] if compatible(a, i, b, j)]
                if not rest[b]:
                    break
            else:
                found = search(rest, {**chosen, a: i})
                if found:
                    return found
        return None

    return search({a: list(range(len(rows))) for a, rows in sols.items()}, {})


def solve(parts, seconds=150):
    groups, fixed = groups_for(parts)
    if (
        not fixed
        or not 2 <= len(groups) <= 16
        or any(a[3] > b[0] for a, b in itertools.pairwise(groups))
    ):
        return {}
    deadline = monotonic() + seconds
    side_sites = seats(p for p in fixed if p.part in {"87087", "11211"})
    result = {}
    # Each bank can change shoulders independently. Validate both together on replay.
    for right in (True, False):
        sols = {
            n: []
            for n, (_, _, k, _) in enumerate(groups)
            if (parts[k - 1].matrix[0, 0] > 0) == right
        }
        if not sols:
            continue
        for wide in (False, True):
            for n, rows in sols.items():
                # Side-stud columns may have no alternative mount at full stud pitch.
                origin = parts[groups[n][0]].xyz + [0, 0, 8]
                pinned = tuple(origin.round(3)) in side_sites
                limit = 32 if wide else (25 if pinned else 18)
                for key, row in poses(parts, groups[n], fixed, n, wide, deadline):
                    if wide or pinned or len(rows) < 5 or key[:3] != (0, 0, 0):
                        rows.append((key, row))
                    if len(rows) >= limit:
                        break
            found = choose(sols, deadline)
            if found:
                for n, index in found.items():
                    origin = parts[groups[n][0]].xyz + [0, 0, 8]
                    result[tuple(origin.round(3).tolist())] = sols[n][index][0]
                break
    return result


def adjusted(source, settings):
    return f"""def fitted_swivel(x,y,z,yaw,angle,color,f=world,lift=3,side=1,reach=1):
    origin=frame(x,y,z,parent=f)[0]
    key=tuple(round(v,3) for v in origin)
    shifts={settings}
    if key not in shifts:
        return swivel(x,y,z,yaw,angle,color,f,lift,side,reach)
    dx,dz,dy,h,s,r,ox,oz=shifts[key]
    joint=swivel(x+dx,y,z+dz,yaw+dy,angle,color,f,h,s,r)
    return frame(ox,0,oz,parent=joint)
""" + re.sub(r"\bswivel\(", "fitted_swivel(", source)


def retry(workshop, source, folder, review):
    # Fit against the proposed backing, since removing floating inner strips
    # can change clearance. Never keep a combined repair without a full replay.
    script = source
    if "connected building order" in review.feedback:
        from .variants import course_variants

        alternative = next(course_variants(source), None)
        if (
            alternative
            and "spine_width=" in alternative
            and "spine_width" not in source
        ):
            script = alternative
    replay = workshop.runner.run(script)
    if script != source and (replay.error or not replay.build):
        script = source
        replay = workshop.runner.run(script)
    if replay.error or not replay.build:
        return source, review
    try:
        settings = solve(instances(replay.build))
    except TimeoutError:
        return source, review
    if not settings:
        return source, review
    return trial(
        workshop, source, folder, review, adjusted(script, settings), "clearance"
    )


def shorten(source):
    """Replace a sole local 1x4 curved end with a raised, shorter 1x2 end."""
    tree = ast.parse(source)
    matches = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Expr):
            continue
        call = node.value
        if (
            not isinstance(call, ast.Call)
            or not isinstance(call.func, ast.Name)
            or call.func.id != "put"
        ):
            continue
        if (
            len(call.args) != 6
            or len(call.keywords) != 1
            or call.keywords[0].arg != "f"
        ):
            continue
        if not isinstance(call.keywords[0].value, ast.Name) or not isinstance(
            call.args[1], (ast.Name, ast.Constant)
        ):
            continue
        if ast.unparse(call.args[0]) == "'61678'" and [
            ast.unparse(v) for v in call.args[2:]
        ] == ["0", "0", "-0.5", "90"]:
            matches.append(node)
    if len(matches) != 1:
        return
    target = matches[0]
    color = ast.unparse(target.value.args[1])
    parent = target.value.keywords[0].value.id

    class ReplaceEnd(ast.NodeTransformer):
        def visit_Expr(self, node):
            if node is not target:
                return node
            return ast.parse(
                f'put("3024",{color},0,0,0,f={parent})\nput("11477",{color},0,1,.5,0,f={parent})'
            ).body

    return ast.unparse(ReplaceEnd().visit(tree)) + "\n"


def retry_end(workshop, source, folder, review):
    stock = getattr(workshop, "allowed_ids", None)
    if (
        review.guide
        or not stock
        or not {"3024", "11477"} <= stock
        or "/61678 origin" not in review.feedback
        or "/87087 origin" not in review.feedback
    ):
        return source, review
    code = shorten(source)
    if not code:
        return source, review
    return trial(workshop, source, folder, review, code, "short-end")


def trial(workshop, source, folder, review, code, label):
    attempt = folder / label
    new = workshop.review(code, attempt)
    if not new.guide and (not new.count or new.faults >= review.faults):
        return source, review
    (folder / f"before-{label}.py").write_text(source)
    for name in (
        "parts.json",
        "front.png",
        "angle.png",
        "draft.ldr",
        "build.py",
        "seated.py",
        "seam.json",
    ):
        if (attempt / name).exists():
            shutil.copyfile(attempt / name, folder / name)
        else:
            (folder / name).unlink(missing_ok=True)
    return code, new


def turn_fans(source, plan=""):
    """Give planar frond loops an outward sweep proportional to blade length."""
    planned = targets(plan)
    tree = ast.parse(source)
    changed = False
    for loop in ast.walk(tree):
        if not isinstance(loop, ast.For) or len(loop.body) != 2:
            continue
        a, b = loop.body
        if not isinstance(a, ast.Assign) or not isinstance(b, ast.Expr):
            continue
        pivot, frond = a.value, b.value
        if not isinstance(pivot, ast.Call) or not isinstance(frond, ast.Call):
            continue
        if ast.unparse(pivot.func) != "pivot" or ast.unparse(frond.func) != "frond":
            continue
        if (
            len(pivot.args) != 5
            or not frond.args
            or not isinstance(frond.args[0], (ast.Name, ast.Constant))
        ):
            continue
        parent = next((k.value for k in frond.keywords if k.arg == "f"), None)
        if (
            parent is None
            or len(a.targets) != 1
            or ast.unparse(parent) != ast.unparse(a.targets[0])
        ):
            continue
        if any(k.arg not in ("f", "lift", "pid") for k in pivot.keywords):
            continue
        side = [k for k in frond.keywords if k.arg == "side"]
        if side and not isinstance(
            side[0].value, (ast.Constant, ast.Name, ast.UnaryOp)
        ):
            continue
        pivot.func.id = "swivel"
        length = ast.unparse(frond.args[0])
        angle = f"min(28, 7+1.5*({length}))"
        # In the frontal frame a bearing of zero points to the viewer's
        # right. Choose the bank from the physical bearing, not a loop name.
        if all(
            abs(planned.get(k, 0)) >= 5 for k in ("left_fan", "right_fan")
        ) and isinstance(pivot.args[3], (ast.Name, ast.Constant)):
            yaw = ast.unparse(pivot.args[3])
            left, right = planned["left_fan"], planned["right_fan"]
            sweep = f"({right} if (({yaw})+90)%360<180 else {left})"
            angle = f"(1 if {sweep}>0 else -1)*max(5,min(32,abs({sweep})+({length})-9))"
        pivot.args.insert(4, ast.parse(angle, mode="eval").body)
        pivot.keywords = (
            [kw for kw in pivot.keywords if kw.arg != "pid"]
            + side
            + [ast.keyword(arg="reach", value=ast.Constant(2))]
        )
        changed = True
    if changed:
        return ast.unparse(tree)


def candidate(workshop, source, dest, plan=""):
    """Recover sweep when a passing revision has reverted to planar pivots."""
    from .multiview import angles, flat

    if not {"85861", "87087", "3565"} <= (
        getattr(workshop, "allowed_ids", None) or set()
    ):
        return
    path = source / "build.py"
    if not path.exists() or (source / "seated.py").exists():
        return
    script = path.read_text()
    if "fitted_swivel" in script or "frond(" not in script or "pivot(" not in script:
        return
    turned = turn_fans(script, plan)
    if not turned:
        return
    original = workshop.runner.run(script)
    if original.error or not original.build:
        return
    before = angles(instances(original.build))
    if not flat(before) or any(
        abs(a) > 1 for bank in ("left_fan", "right_fan") for a in before[bank]
    ):
        return
    run = workshop.runner.run(turned)
    if run.error or not run.build:
        return
    parts = instances(run.build)
    try:
        settings = solve(parts)
    except TimeoutError:
        return
    if len(settings) != len(before["left_fan"]) + len(before["right_fan"]):
        return
    review = workshop.review(adjusted(turned, settings), dest)
    (dest / "feedback.txt").write_text(review.feedback)
    if review.guide:
        (dest / "model.ldr").write_text(review.guide)
        return dest
