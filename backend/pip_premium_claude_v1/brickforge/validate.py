"""Physical checks on a model: part collisions (real geometry), connections, connectivity and stability."""
from __future__ import annotations

import numpy as np

from . import STUD, PLATE
from .ldraw import library, colour_name
from .model import Model, Placement, part_world_aabb
from .shapes import shape
from .snaps import snap_library

KINDS = ["stud", "astud", "pin", "pinhole", "axle", "axlehole", "bar", "barhole", "clip", "finger", "ball", "socket",
         "gen"]
KID = {k: i for i, k in enumerate(KINDS)}
MALE = {"stud": ("astud", "pinhole"), "pin": ("pinhole",), "axle": ("axlehole", "pinhole"), "bar": ("barhole", "clip")}
NEED = {"stud": 2.0, "pin": 3.0, "axle": 3.0, "bar": 3.0}
# compat[male_kind_id, female_kind_id]
_COMPAT = np.zeros((len(KINDS), len(KINDS)), dtype=bool)
for _m, _fs in MALE.items():
    for _f in _fs:
        _COMPAT[KID[_m], KID[_f]] = True
_IS_MALE = np.array([k in MALE for k in KINDS])
_IS_FEMALE = np.array([k in ("astud", "pinhole", "axlehole", "barhole", "clip") for k in KINDS])
_NEED = np.array([NEED.get(k, 3.0) for k in KINDS])
_POINT = np.array([k in ("finger", "ball", "socket", "gen") for k in KINDS])

_PC: dict[str, dict] = {}


def part_connectors(name: str) -> dict:
    """Connector arrays of a part in part coordinates."""
    lib = library()
    n = lib.fname(name)
    if n in _PC:
        return _PC[n]
    cs = [c for c in snap_library().connectors(n) if c.kind in KID]
    d = {
        "kind": np.array([KID[c.kind] for c in cs], dtype=np.int64),
        "pos": np.array([c.pos for c in cs], dtype=np.float64).reshape(-1, 3),
        "axis": np.array([c.axis for c in cs], dtype=np.float64).reshape(-1, 3),
        "t0": np.array([c.t0 for c in cs], dtype=np.float64),
        "t1": np.array([c.t1 for c in cs], dtype=np.float64),
        "gender": np.array([1 if c.gender == "M" else (-1 if c.gender == "F" else 0) for c in cs], dtype=np.int64),
    }
    _PC[n] = d
    return d


def world_connectors(p: Placement) -> dict:
    d = part_connectors(p.part)
    R, T = p.R, p.T
    ax = d["axis"] @ R.T
    nrm = np.linalg.norm(ax, axis=1, keepdims=True)
    nrm[nrm == 0] = 1
    return {"kind": d["kind"], "pos": d["pos"] @ R.T + T, "axis": ax / nrm, "t0": d["t0"], "t1": d["t1"],
            "gender": d["gender"]}


def _match(A: dict, B: dict):
    """Connections where a male connector of A sits in a female connector of B, plus point-type joints.
    Returns list of (kindA, kindB, position)."""
    out = []
    if len(A["kind"]) == 0 or len(B["kind"]) == 0:
        return out
    am = _IS_MALE[A["kind"]]
    bf = _IS_FEMALE[B["kind"]]
    if am.any() and bf.any():
        mk, mp, ma, mt0, mt1 = A["kind"][am], A["pos"][am], A["axis"][am], A["t0"][am], A["t1"][am]
        fk, fp, fa, ft0, ft1 = B["kind"][bf], B["pos"][bf], B["axis"][bf], B["t0"][bf], B["t1"][bf]
        K = _COMPAT[mk[:, None], fk[None, :]]
        if K.any():
            dots = ma @ fa.T
            par = np.abs(dots) >= 0.98
            d = mp[:, None, :] - fp[None, :, :]                 # male pos relative to female pos
            s = np.einsum("mfk,fk->mf", d, fa)                  # along female axis
            perp = np.linalg.norm(d - s[..., None] * fa[None, :, :], axis=-1) <= 1.25
            sgn = np.sign(dots)
            lo = s + np.where(sgn >= 0, mt0[:, None], -mt1[:, None])
            hi = s + np.where(sgn >= 0, mt1[:, None], -mt0[:, None])
            ov = np.minimum(hi, ft1[None, :]) - np.maximum(lo, ft0[None, :])
            need = _NEED[mk][:, None]
            ok = K & par & perp & (ov >= need - 1e-6)
            for i, j in zip(*np.nonzero(ok)):
                out.append((KINDS[mk[i]], KINDS[fk[j]], mp[i]))
    ap = _POINT[A["kind"]]
    bp = _POINT[B["kind"]]
    if ap.any() and bp.any():
        pk, pp, pa, pg = A["kind"][ap], A["pos"][ap], A["axis"][ap], A["gender"][ap]
        qk, qp, qa, qg = B["kind"][bp], B["pos"][bp], B["axis"][bp], B["gender"][bp]
        dist = np.linalg.norm(pp[:, None, :] - qp[None, :, :], axis=-1)
        fin = (pk[:, None] == KID["finger"]) & (qk[None, :] == KID["finger"]) & (np.abs(pa @ qa.T) >= 0.98)
        bs = ((pk[:, None] == KID["ball"]) & (qk[None, :] == KID["socket"]))
        gen = (pk[:, None] == KID["gen"]) & (qk[None, :] == KID["gen"]) & ((pg[:, None] * qg[None, :]) <= 0)
        ok = (dist <= 2.5) & (fin | bs | gen)
        for i, j in zip(*np.nonzero(ok)):
            out.append((KINDS[pk[i]], KINDS[qk[j]], pp[i]))
    return out


def _collide(pa: Placement, pb: Placement, sa, sb, thr: float):
    """Returns (deep_points, max_depth, touching_points) for surface points of a inside solid of b."""
    Minv = np.linalg.inv(pb.M) @ pa.M
    P = sa.pts @ Minv[:3, :3].T + Minv[:3, 3]
    inside = np.all((P >= sb.lo - 1) & (P <= sb.hi + 1), axis=1)
    if not inside.any():
        return 0, 0.0, 0
    dep = sb.depth_at(P[inside].astype(np.float32))
    deep = int((dep >= thr).sum())
    return deep, float(dep.max()) if len(dep) else 0.0, int((dep > 0).sum())


def analyze(model: Model, collisions: bool = True, near_miss: bool = True) -> dict:
    lib = library()
    P = model.placements
    n = len(P)
    rep = {"parts": n, "collisions": [], "edges": [], "components": [], "floating": [], "unverified": [],
           "issues": [], "near_miss": {}, "weak": []}
    if n == 0:
        rep.update({"buildable": False, "stability": {"stable": False, "margin_studs": 0.0}})
        rep["issues"].append("model is empty")
        return rep
    aabb = [part_world_aabb(p) for p in P]
    lo = np.array([a[0] for a in aabb])
    hi = np.array([a[1] for a in aabb])
    conns = [world_connectors(p) for p in P]
    shapes = [shape(p.part) for p in P] if collisions else None

    # ---- broad phase
    order = np.argsort(lo[:, 0])
    slo = lo[order, 0]
    m = 1.5
    pairs = []
    for a_idx, i in enumerate(order):
        end = np.searchsorted(slo, hi[i, 0] + m, side="right")
        cand = order[a_idx + 1:end]
        if len(cand) == 0:
            continue
        ok = np.all((lo[cand, 1:] <= hi[i, 1:] + m) & (hi[cand, 1:] >= lo[i, 1:] - m), axis=1)
        for j in cand[ok]:
            pairs.append((int(min(i, j)), int(max(i, j))))

    adj = [set() for _ in range(n)]
    nconn = np.zeros(n, dtype=np.int64)
    contact = [set() for _ in range(n)]
    for i, j in pairs:
        c = _match(conns[i], conns[j]) + _match(conns[j], conns[i])
        if c:
            adj[i].add(j)
            adj[j].add(i)
            nconn[i] += len(c)
            nconn[j] += len(c)
            rep["edges"].append((i, j, len(c)))
        if collisions:
            sa, sb = shapes[i], shapes[j]
            thr = 0.75 + 1.0 * max(sa.voxel, sb.voxel)
            d1, m1, t1 = _collide(P[i], P[j], sa, sb, thr)
            d2, m2, t2 = _collide(P[j], P[i], sb, sa, thr)
            deep = d1 + d2
            # the knuckles of a hinge pair interleave: a shallow overlap at the joint is how the real parts fit
            hinged = any(ka == "finger" and kb == "finger" for (ka, kb, _p) in c) and max(m1, m2) <= 6.0
            if deep >= 4 and not hinged and not _exempt(lib, P[i], P[j]):
                rep["collisions"].append({"a": i, "b": j, "points": deep, "depth": round(max(m1, m2), 1)})
            if t1 + t2 >= 6:
                contact[i].add(j)
                contact[j].add(i)

    # parts without usable connection data: accept physical contact as an (unverified) attachment
    for i in range(n):
        if not adj[i] and len(conns[i]["kind"]) == 0 and contact[i]:
            for j in contact[i]:
                adj[i].add(j)
                adj[j].add(i)
            rep["unverified"].append(i)

    # ---- connectivity
    seen = np.zeros(n, dtype=bool)
    comps = []
    for s in range(n):
        if seen[s]:
            continue
        stack, comp = [s], []
        seen[s] = True
        while stack:
            u = stack.pop()
            comp.append(u)
            for v in adj[u]:
                if not seen[v]:
                    seen[v] = True
                    stack.append(v)
        comps.append(sorted(comp))
    comps.sort(key=lambda c: -len(c))
    rep["components"] = comps
    rep["floating"] = sorted(i for c in comps[1:] for i in c)

    # ---- near misses for parts outside the main body
    if near_miss and rep["floating"]:
        main = set(comps[0])
        for i in rep["floating"][:40]:
            best = None
            ci = conns[i]
            for a, b in pairs:
                if i not in (a, b):
                    continue
                j = b if a == i else a
                if j not in main:
                    continue
                cj = conns[j]
                for X, Y, sign in ((ci, cj, 1.0), (cj, ci, -1.0)):
                    xm = X["kind"] == KID["stud"]
                    yf = Y["kind"] == KID["astud"]
                    if not xm.any() or not yf.any():
                        continue
                    base = X["pos"][xm] + X["axis"][xm] * X["t0"][xm][:, None]
                    yi = j if sign > 0 else i               # the part that owns the anti-studs
                    cen = (lo[yi] + hi[yi]) / 2
                    e0 = Y["pos"][yf] + Y["axis"][yf] * Y["t0"][yf][:, None]
                    e1 = Y["pos"][yf] + Y["axis"][yf] * Y["t1"][yf][:, None]
                    far0 = np.abs(np.einsum("nk,nk->n", e0 - cen, Y["axis"][yf]))
                    far1 = np.abs(np.einsum("nk,nk->n", e1 - cen, Y["axis"][yf]))
                    mouth = np.where((far0 >= far1)[:, None], e0, e1)     # the open end lies on the part's surface
                    d = mouth[None, :, :] - base[:, None, :]
                    dist = np.linalg.norm(d, axis=-1)
                    k = np.unravel_index(np.argmin(dist), dist.shape)
                    if best is None or dist[k] < best[0]:
                        # how far part i must move to make the connection
                        best = (float(dist[k]), (d[k] * (1.0 if sign > 0 else -1.0)).tolist(), j)
            if best and 0.5 < best[0] < 30:
                rep["near_miss"][i] = {"dist": round(best[0], 1), "move_ldu": [round(v, 1) for v in best[1]],
                                       "other": best[2]}

    # ---- stability
    vol = np.array([shape(p.part).volume if collisions else 1.0 for p in P])
    vol[vol <= 0] = 1.0
    coms = np.array([(shape(p.part).com if collisions else (lib.bbox(p.part)[0] + lib.bbox(p.part)[1]) / 2) @ p.R.T
                     + p.T for p in P])
    main_idx = np.array(comps[0])
    com = (coms[main_idx] * vol[main_idx, None]).sum(axis=0) / vol[main_idx].sum()
    ground_y = hi[main_idx, 1].max()
    g = main_idx[hi[main_idx, 1] >= ground_y - 4.0]
    pts = []
    for i in g:
        if collisions:
            w = shapes[i].pts @ P[i].R.T + P[i].T
            w = w[w[:, 1] >= ground_y - 3.0]
            if len(w):
                pts.append(w[:, [0, 2]])
        else:
            pts.append(np.array([(lo[i, 0], lo[i, 2]), (lo[i, 0], hi[i, 2]), (hi[i, 0], lo[i, 2]),
                                 (hi[i, 0], hi[i, 2])]))
    pts = np.concatenate(pts, axis=0) if pts else np.zeros((0, 2))
    margin = _hull_margin(pts, np.array([com[0], com[2]]))
    rep["stability"] = {"com": [round(float(v), 1) for v in com], "margin_studs": round(margin / STUD, 2),
                        "stable": bool(margin > 2.0), "ground_parts": len(g)}

    # ---- weak attachments: a part held by one stud that reaches far from it
    for i in range(n):
        if nconn[i] == 1 and (hi[i] - lo[i]).max() >= 3.5 * STUD:
            if lib.parse(P[i].part).desc.lower().startswith(("wheel", "tyre", "tire")):
                continue                                    # a rim on its axle is held along the whole hub
            rep["weak"].append(i)

    glo, ghi = lo.min(axis=0), hi.max(axis=0)
    rep["size_studs"] = [round(float((ghi[0] - glo[0]) / STUD), 1), round(float((ghi[2] - glo[2]) / STUD), 1)]
    rep["height_plates"] = round(float((ghi[1] - glo[1]) / PLATE), 1)
    rep["unique_parts"] = len({(p.part) for p in P})
    rep["colors"] = sorted({colour_name(p.color) for p in P})
    rep["connections"] = int(sum(e[2] for e in rep["edges"]))

    if rep["collisions"]:
        rep["issues"].append(f"{len(rep['collisions'])} colliding part pair(s)")
    if rep["floating"]:
        rep["issues"].append(f"{len(rep['floating'])} part(s) not attached to the main body "
                             f"({len(comps) - 1} loose group(s))")
    if not rep["stability"]["stable"]:
        rep["issues"].append("model would tip over: centre of mass is outside the footprint")
    rep["buildable"] = not rep["collisions"] and not rep["floating"] and rep["stability"]["stable"]
    return rep


def _exempt(lib, a: Placement, b: Placement) -> bool:
    """Rubber tyres are modelled overlapping their rims."""
    ca = lib.parse(a.part).desc.lower()
    cb = lib.parse(b.part).desc.lower()
    tyre = lambda s: s.startswith("tyre") or s.startswith("tire")
    rim = lambda s: "wheel" in s or "rim" in s
    return (tyre(ca) and rim(cb)) or (tyre(cb) and rim(ca))


def _hull_margin(pts: np.ndarray, q: np.ndarray) -> float:
    """Signed distance from q to the boundary of the convex hull of pts (positive inside)."""
    if len(pts) < 3:
        return -1.0
    pts = np.unique(np.round(pts, 3), axis=0)
    if len(pts) < 3:
        return -1.0
    pts = pts[np.lexsort((pts[:, 1], pts[:, 0]))]

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in pts[::-1]:
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    hull = lower[:-1] + upper[:-1]
    if len(hull) < 3:
        return -1.0
    best = np.inf
    for k in range(len(hull)):
        a, b = hull[k], hull[(k + 1) % len(hull)]
        e = b - a
        nrm = np.array([-e[1], e[0]])
        ln = np.linalg.norm(nrm)
        if ln == 0:
            continue
        best = min(best, float(np.dot(q - a, nrm / ln)))
    return best


# ------------------------------------------------------------------ text
def describe(model: Model, i: int) -> str:
    lib = library()
    p = model.placements[i]
    lo, hi = part_world_aabb(p)
    x, y, z = lo[0] / STUD, lo[2] / STUD, -hi[1] / PLATE
    g = f" [{p.group}]" if p.group else ""
    ln = f" line {p.line}" if p.line else ""
    return (f"#{i} {lib.part_id(p.part)} {lib.parse(p.part).desc.strip()[:34]} {colour_name(p.color)} "
            f"at x={_n(x)} y={_n(y)} z={_n(z)}{g}{ln}")


def _n(v: float) -> str:
    r = round(float(v), 2)
    return str(int(r)) if abs(r - round(r)) < 1e-9 else f"{r:g}"


def format_report(model: Model, rep: dict, limit: int = 14) -> str:
    out = []
    w, d = rep.get("size_studs", [0, 0])
    out.append(f"{rep['parts']} parts, {rep.get('unique_parts', 0)} different elements, "
               f"{w:g} x {d:g} studs footprint, {rep.get('height_plates', 0):g} plates "
               f"({rep.get('height_plates', 0) / 3:.1f} bricks) tall, {rep.get('connections', 0)} connections.")
    out.append("BUILDABLE: " + ("YES" if rep["buildable"] else "NO"))
    if rep["collisions"]:
        out.append(f"COLLISIONS ({len(rep['collisions'])} pairs) - parts overlap in space:")
        for c in sorted(rep["collisions"], key=lambda c: -c["depth"])[:limit]:
            out.append(f"  {describe(model, c['a'])}  <->  {describe(model, c['b'])}  (overlap ~{c['depth']} LDU)")
        if len(rep["collisions"]) > limit:
            out.append(f"  ... and {len(rep['collisions']) - limit} more")
    if rep["floating"]:
        out.append(f"NOT ATTACHED ({len(rep['floating'])} parts in {len(rep['components']) - 1} loose group(s)) - "
                   f"no stud/pin/clip connection links them to the main body:")
        shown = 0
        for comp in rep["components"][1:]:
            if shown >= limit:
                out.append("  ...")
                break
            groups = sorted({model.placements[i].group for i in comp if model.placements[i].group})
            head = f"  loose group of {len(comp)}" + (f" (groups: {', '.join(groups)})" if groups else "") + ":"
            out.append(head)
            for i in comp[:4]:
                s = "    " + describe(model, i)
                nm = rep["near_miss"].get(i)
                if nm:
                    mv = nm["move_ldu"]
                    s += (f"  -> moving it by dx={_n(mv[0] / STUD)}, dy={_n(mv[2] / STUD)} studs, "
                          f"dz={_n(-mv[1] / PLATE)} plates would put it on a stud of #{nm['other']}")
                out.append(s)
                shown += 1
            if len(comp) > 4:
                out.append(f"    ... {len(comp) - 4} more in this group")
    st = rep["stability"]
    if not st["stable"]:
        out.append(f"UNSTABLE: centre of mass is {abs(st['margin_studs']):g} studs "
                   f"{'outside' if st['margin_studs'] < 0 else 'from the edge of'} the support footprint "
                   f"({st['ground_parts']} parts touch the ground). Widen the base or shift weight.")
    if rep["weak"]:
        out.append("WEAK (held by a single stud): " + "; ".join(describe(model, i) for i in rep["weak"][:6]))
    if rep["unverified"]:
        out.append("UNVERIFIED (no connection data, judged by contact): "
                   + "; ".join(describe(model, i) for i in rep["unverified"][:6]))
    return "\n".join(out)
