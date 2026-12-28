"""Reinforce adjacent rectangular elements. Prefer concealed, same-color ties.

A stud connection graph can be connected and still have fragile single-stud
bridges. Replace a thin interior course across those cuts with a continuous
plate, re-evaluate and only keep measurable gains.
"""

from collections import Counter, defaultdict

from .build import pack, volume
from .parts import RECT, ROLLING, colors, profile, rectangles, standard
from .physical import UP, analyze, axial, components, ints

SOLID = set(RECT["plate"] + RECT["brick"])


def options(parts, groups, ordinal):
    index = {i: t for t, g in enumerate(groups) for i in g}
    owners = {}
    cells = defaultdict(list)
    for i, p in enumerate(parts):
        if p.part in ROLLING or ints(-p.matrix[:, 1]) != UP or not axial(p.matrix):
            continue
        spec = profile(p.part)
        a = ints(p.xyz + p.matrix @ spec.low)
        b = ints(p.xyz + p.matrix @ spec.high)
        x, z, y = (min(a[0], b[0]) + 10) // 20, (min(a[2], b[2]) + 10) // 20, -max(a[1], b[1]) // 8
        w, d = round(abs(b[0] - a[0]) / 20), round(abs(b[2] - a[2]) / 20)
        for point in volume(x, z, y, w, d, spec.height):
            owners[point] = i
            if p.part in SOLID:
                cells[i].append(point)

    def hidden(point):
        x, z, y = point
        return all(
            (x + a, z + b, y + t) in owners
            for a, b, t in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))
        )

    links = {}
    for i, pts in cells.items():
        pi = parts[i]
        h = profile(pi.part).height
        for p in pts:
            x, z, y = p
            for dx, dz in ((1, 0), (0, 1)):
                q = (x + dx, z + dz, y)
                j = owners.get(q)
                if j not in cells or index[i] == index[j]:
                    continue
                pj = parts[j]
                v = profile(pj.part).height
                left = hidden(p)
                right = hidden(q)
                if pi.color != pj.color and not (left or right):
                    continue
                c = pj.color if left else pi.color
                if c not in colors("3023b"):
                    continue
                # Prefer brick bonds. Replacing a 1x1 plate keeps its complete footprint too.
                strength = (h == 3 or len(pts) == 1) + (v == 3 or len(cells[j]) == 1)
                if ordinal == 0 and strength < 2:
                    continue
                cost = (
                    12 * (2 - strength)
                    + 0.1 * (len(pts) + len(cells[j]))
                    + (pi.color != pj.color) * 4
                    - left
                    - right
                )
                if ordinal % 2:
                    cost += 0.2 * (dx == 1)
                record = (cost, i, j, p, q, c)
                if (i, j) not in links or cost < links[i, j][0]:
                    links[i, j] = record
    used = set()
    covered = defaultdict(int)
    add = []
    for cost, i, j, p, q, c in sorted(links.values()):
        if i in used or j in used:
            continue
        edge = tuple(sorted([index[i], index[j]]))
        if covered[edge] >= 2:
            continue
        covered[edge] += 1
        used.update([i, j])
        x, z, y = p
        w, d = q[0] - x + 1, q[1] - z + 1
        number, dr = rectangles()["plate", w, d]
        add.append(standard(number, x, z, y, c, dr, "Interior bond"))
        for k in (i, j):
            # Keep complete footprint on the courses above and below the new bond.
            for level in sorted({pt[2] for pt in cells[k]}):
                row = {
                    pt: (parts[k].color, parts[k].section)
                    for pt in cells[k]
                    if pt[2] == level and pt not in (p, q)
                }
                if row:
                    add.extend(pack(row, owners, False, 0))
        if len(used) > 150:
            break
    if not used:
        return None
    return [p for i, p in enumerate(parts) if i not in used] + add, len(used) // 2


def reinforce(parts, changes, passes=3, prior=None):
    report, g, order, adj = prior or analyze(parts)

    def score(r):
        return (r["components"], sum(k[2] for k in r["weak_links"]), len(r["weak_links"]))

    for attempt in range(passes):
        if any(e[0] not in ("disconnected", "balance") for e in report["errors"]):
            break
        if not report["weak_links"] and len(g) == 1:
            break
        for i, j, _ in report["weak_links"]:
            adj[i].pop(j, None)
            adj[j].pop(i, None)
        groups = components(adj)
        trial = options(parts, groups, attempt)
        if not trial:
            continue
        new, number = trial
        if len(new) > min(8000, len(parts) * 1.6 + 20):
            continue
        check, gr, seq, graph = analyze(new)
        if score(check) >= score(report) or any(
            e[0] not in ("disconnected", "balance") for e in check["errors"]
        ):
            continue
        if report["valid"] and not check["valid"]:
            continue
        changes.append(
            dict(action="interior bonds", count=number, additional_parts=len(new) - len(parts))
        )
        parts, report, g, order, adj = new, check, gr, seq, graph
    return parts, report, g, order


def widen(parts, weak):
    """Extend the overlapping footprints at a one-stud cut, keeping all
    existing cells and the height of each course. Revalidate before use.
    """
    kinds = {n: kind for kind, numbers in RECT.items() for n in numbers}
    kinds.update({"3062b": "brick", "4073": "plate", "98138": "tile"})
    filled = set()
    blocks = {}
    for i, p in enumerate(parts):
        if not axial(p.matrix) or ints(-p.matrix[:, 1]) != UP:
            continue
        spec = profile(p.part)
        a = ints(p.xyz + p.matrix @ spec.low)
        b = ints(p.xyz + p.matrix @ spec.high)
        x, z, y = (min(a[0], b[0]) + 10) // 20, (min(a[2], b[2]) + 10) // 20, -max(a[1], b[1]) // 8
        w, d = round(abs(a[0] - b[0]) / 20), round(abs(a[2] - b[2]) / 20)
        h = spec.height
        filled.update(volume(x, z, y, w, d, h))
        if (
            p.part in kinds
            and (min(a[0], b[0]) + 10) % 20 == 0
            and (min(a[2], b[2]) + 10) % 20 == 0
            and max(a[1], b[1]) % 8 == 0
        ):
            blocks[i] = x, z, y, w, d, h

    def options_for(i):
        x, z, y, w, d, h = blocks[i]
        p = trial[i]
        yield 0, p, blocks[i], set()
        was = set(volume(*blocks[i]))
        for dx, dz in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            for extra in (1, 2):
                a, b = x + min(dx, 0) * extra, z + min(dz, 0) * extra
                m, n = w + abs(dx) * extra, d + abs(dz) * extra
                key = (kinds[p.part], m, n)
                if key not in rectangles():
                    continue
                number, dr = rectangles()[key]
                changed = set(volume(a, b, y, m, n, h)) - was
                if filled & changed or len(changed) > 10:
                    continue
                value = standard(number, a, b, y, p.color, dr, p.section)
                penalty = 1 + len(changed) + (6 if value.color != p.color else 0)
                yield penalty, value, (a, b, y, m, n, h), changed

    trial = parts.copy()
    for i, j, _ in weak:
        if i not in blocks or j not in blocks:
            continue
        best = None
        for u in options_for(i):
            for v in options_for(j):
                score = u[0] + v[0]
                if best is not None and score >= best[0]:
                    continue
                x, z, _, w, d, _ = u[2]
                a, b, _, m, n, _ = v[2]
                if (
                    max(0, min(x + w, a + m) - max(x, a)) * max(0, min(z + d, b + n) - max(z, b))
                    < 2
                ):
                    continue
                best = score, u, v
        if best:
            for k, (_, piece, dims, extra) in zip((i, j), best[1:], strict=True):
                trial[k] = piece
                blocks[k] = dims
                filled.update(extra)
    return trial


def _separated_courses(p, v, adj, rounds):
    """Map upright stock to occupied cells and sections on opposite sides of weak joins."""
    graph = [set(i) for i in adj]
    for i, j, _ in v["weak_links"]:
        graph[i].remove(j)
        graph[j].remove(i)
    regions = components(graph)
    labels = {i: k for k, g in enumerate(regions) for i in g}
    blocks = {}
    at = {}
    kinds = {n: k for k, nums in RECT.items() for n in nums}
    if rounds:
        kinds.update({"4073": "plate", "98138": "tile", "3062b": "brick"})
    for i, part in enumerate(p):
        if part.part not in kinds or not axial(part.matrix) or ints(-part.matrix[:, 1]) != UP:
            continue
        spec = profile(part.part)
        a = ints(part.xyz + part.matrix @ spec.low)
        b = ints(part.xyz + part.matrix @ spec.high)
        x, z, y = min(a[0], b[0]) + 10, min(a[2], b[2]) + 10, -max(a[1], b[1])
        if x % 20 or z % 20 or y % 8:
            continue
        w, d = round(abs(a[0] - b[0]) / 20), round(abs(a[2] - b[2]) / 20)
        cells = set(volume(x // 20, z // 20, y // 8, w, d, spec.height))
        blocks[i] = cells
        for pt in cells:
            at[pt] = i
    return labels, blocks, at, kinds


def merge_sets(p, v, adj):
    """Propose larger, uninterrupted pieces joining two sections at one height."""
    labels, blocks, at, kinds = _separated_courses(p, v, adj, True)
    tried = set()
    choices = []
    for i, cells in blocks.items():
        if not labels[i]:
            continue
        for x, z, y in cells:
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                b = at.get((x + dx, z + dz, y))
                if b is None or labels[i] == labels[b] or (b, i) in tried or (i, b) in tried:
                    continue
                tried.add((i, b))
                sites = cells | blocks[b]
                low = [min(u) for u in zip(*sites, strict=True)]
                high = [max(u) + 1 for u in zip(*sites, strict=True)]
                x0, z0, y0 = low
                w, d, h = [a - bb for a, bb in zip(high, low, strict=True)]
                if w * d * h > 40 or h not in (1, 3):
                    continue
                # Fill small holes, keeping every original socket / stud connection.
                for offx, offz, m, n in [
                    (0, 0, w, d),
                    (0, 0, w + 1, d),
                    (0, 0, w, d + 1),
                    (-1, 0, w + 1, d),
                    (0, -1, w, d + 1),
                ]:
                    area = set(volume(x0 + offx, z0 + offz, y0, m, n, h))
                    group = {at[k] for k in area if k in at}
                    pts = set().union(*(blocks[j] for j in group))
                    if not pts <= area or len(area - pts) > 5:
                        continue
                    kind = (
                        "brick"
                        if h == 3
                        else "tile"
                        if all(kinds[p[j].part] == "tile" for j in group)
                        else "plate"
                    )
                    key = (kind, m, n)
                    if key not in rectangles():
                        continue
                    colors = Counter(p[at[k]].color for k in sorted(pts))
                    color = colors.most_common(1)[0][0]
                    number, dr = rectangles()[key]
                    new = standard(number, x0 + offx, z0 + offz, y0, color, dr, p[i].section)
                    lost = len(pts) - colors[new.color]
                    if lost > 4:
                        continue
                    cost = (
                        lost * 3
                        + len(area - pts) * 3
                        + len(pts) / 10
                        + 2 * sum(kinds[p[j].part] == "tile" and kind != "tile" for j in group)
                    )
                    choices.append((cost, group, new, area))
    return sorted(choices, key=lambda v: v[0])


def bind_courses(p, changes):
    v, _, _, a = analyze(p, planning=False)
    for _ in range(10):
        if not v["weak_links"] or v["errors"]:
            break
        choices = merge_sets(p, v, a)
        if not choices:
            break
        options = []
        seen = set()
        for _, group, new, area in choices:
            if seen & area:
                continue
            options.append((group, new))
            seen.update(area)
        for _ in range(5):
            if not options:
                break
            used = set().union(*(g for g, n in options))
            base = [b for j, b in enumerate(p) if j not in used]
            q = base + [n for g, n in options]
            check, _, _, aa = analyze(q, planning=False)
            if check["valid"]:
                break
            bad = {i - len(base) for e in check["errors"] for i in e[1:]}
            options = [item for j, item in enumerate(options) if j not in bad]
        if not options or not check["valid"] or len(check["weak_links"]) >= len(v["weak_links"]):
            break
        changes.append(
            dict(
                action="tie adjacent courses with continuous stock",
                removed=len(used),
                fitted=len(options),
            )
        )
        p, v, a = q, check, aa
    return p, v


def seam(p, r, adj):
    """Retie upright 1x1 columns with staggered plate seams at the same height."""
    labels, cells, owners, kinds = _separated_courses(p, r, adj, False)
    candidates = []
    for i in cells:
        if not labels[i] or p[i].part not in ("3024", "3005"):
            continue
        for x, z, y in sorted(cells[i]):
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                j = owners.get((x + dx, z + dz, y))
                if j is None or labels[j] == labels[i]:
                    continue
                # Staggered vertical seams can be retied with horizontal plates.
                if p[j].part == "3005":
                    if p[i].color != p[j].color:
                        continue
                    both = cells[i] | cells[j]
                    layer = {}
                    for xx, zz, h in both:
                        layer.setdefault(h, []).append((xx, zz))
                    repl = []
                    for h, sites in sorted(layer.items()):
                        u, v = min(sites)
                        repl.append(
                            standard(
                                "3023b" if len(sites) == 2 else "3024",
                                u,
                                v,
                                h,
                                p[i].color,
                                "R" if dz else "B",
                                p[i].section,
                            )
                        )
                    candidates.append((len(repl), {i, j}, repl))
                elif (
                    p[i].part == "3024" and kinds[p[j].part] == "tile" and p[i].color == p[j].color
                ):
                    if not all(
                        (x + dx * k, z + dz * k, y) in cells[j] for k in range(1, len(cells[j]) + 1)
                    ):
                        continue
                    # Preserve the end of a strip of tiles with a shorter tile.
                    for m in range(2, len(cells[j]) + 1):
                        n = 1 + len(cells[j]) - m
                        if ("plate", m, 1) not in rectangles() or (
                            "tile",
                            n,
                            1,
                        ) not in rectangles():
                            continue
                        repl = []
                        for a, b, kind in [(0, m, "plate"), (m, n, "tile")]:
                            u, v = min((x + k * dx, z + k * dz) for k in range(a, a + b))
                            number, dr = rectangles()[kind, b if dx else 1, b if dz else 1]
                            repl.append(standard(number, u, v, y, p[i].color, dr, p[i].section))
                        candidates.append((m, {i, j}, repl))
                        break
    used = set()
    new = []
    for _, ids, repl in sorted(candidates, key=lambda g: g[0]):
        if ids & used:
            continue
        used.update(ids)
        new += repl
    return [t for i, t in enumerate(p) if i not in used] + new
