"""Part catalogue: measured dimensions, stud grid anchors, facing, real-world colour availability, search."""
from __future__ import annotations

import csv
import gzip
import json
import os
import re
import threading

import numpy as np

from . import CACHE_DIR, DATA, STUD, PLATE
from .ldraw import library, colours, colour_name, _norm_colour_name
from .snaps import snap_library

RB_DIR = os.path.join(DATA, "rebrickable")
DIRS = {"front": (0, 0, -1), "back": (0, 0, 1), "left": (-1, 0, 0), "right": (1, 0, 0)}   # in LDraw x,y,z

_RB: dict | None = None
_INFO: dict[str, dict] = {}


# ------------------------------------------------------------------ rebrickable
def _rb_rows(name):
    path = os.path.join(RB_DIR, name + ".csv.gz")
    with gzip.open(path, "rt", encoding="utf-8") as f:
        yield from csv.DictReader(f)


def rebrickable() -> dict:
    """{'parts': {part_num: {'n': total qty in sets, 'sets': rows, 'colors': {ldraw_code: qty}, 'name':..}}}"""
    global _RB
    if _RB is not None:
        return _RB
    path = os.path.join(CACHE_DIR, "rebrickable_index.json")
    if os.path.exists(path):
        _RB = json.load(open(path))
        return _RB
    cols = colours()
    by_name = {_norm_colour_name(c.name): c.code for c in cols.values()}
    cmap = {}
    for r in _rb_rows("colors"):
        key = _norm_colour_name(r["name"])
        key = {"transblack": "transblack", "mediumdarkflesh": "mediumnougat", "lightflesh": "lightnougat",
               "flesh": "nougat", "darkflesh": "darknougat"}.get(key, key)
        if key in by_name:
            cmap[r["id"]] = by_name[key]
        elif r["id"].lstrip("-").isdigit() and int(r["id"]) in cols:
            cmap[r["id"]] = int(r["id"])
    parts: dict[str, dict] = {}
    for r in _rb_rows("parts"):
        parts[r["part_num"]] = {"n": 0, "sets": 0, "colors": {}, "name": r["name"], "cat": r["part_cat_id"]}
    for r in _rb_rows("inventory_parts"):
        p = parts.get(r["part_num"])
        if p is None or r["is_spare"] == "True":
            continue
        q = int(r["quantity"] or 0)
        p["n"] += q
        p["sets"] += 1
        c = cmap.get(r["color_id"])
        if c is not None:
            p["colors"][str(c)] = p["colors"].get(str(c), 0) + q
    cats = {r["id"]: r["name"] for r in _rb_rows("part_categories")}
    parts = {k: v for k, v in parts.items() if v["sets"] > 0}
    _RB = {"parts": parts, "cats": cats}
    _store(path, _RB)
    return _RB


def rb_lookup(pid: str) -> dict | None:
    """Rebrickable record for an LDraw part id, trying common suffix variants (3023b -> 3023)."""
    parts = rebrickable()["parts"]
    cands = [pid, re.sub(r"[a-z]$", "", pid), pid + "a", pid + "b", pid + "c"]
    best = None
    for c in cands:
        r = parts.get(c)
        if r and (best is None or r["n"] > best["n"]):
            best = r
    return best


def colour_available(pid: str, code: int) -> bool | None:
    r = rb_lookup(pid)
    if r is None:
        return None
    return str(code) in r["colors"]


# metal finishes are produced for few elements: what to build a part in when the finish asked for does not exist
FINISHES = {"chrome silver": ("metallic silver", "flat silver", "light bluish grey"),
            "metallic silver": ("flat silver", "light bluish grey"),
            "flat silver": ("metallic silver", "light bluish grey"),
            "chrome gold": ("metallic gold", "pearl gold"),
            "metallic gold": ("pearl gold",),
            "pearl gold": ("metallic gold",)}
_FINISH_CODES = None


def real_finish(pid: str, code: int) -> int:
    """The colour code to build this part in: `code` itself unless it is a metal finish that the part is not
    produced in while a neighbouring finish is."""
    global _FINISH_CODES
    if _FINISH_CODES is None:
        from .ldraw import colour_code
        _FINISH_CODES = {colour_code(k): [colour_code(v) for v in vs] for k, vs in FINISHES.items()}
    alts = _FINISH_CODES.get(int(code))
    if not alts or colour_available(pid, int(code)) is not False:
        return int(code)
    for alt in alts:
        if colour_available(pid, alt):
            return alt
    return int(code)


def available_colours(pid: str, limit: int = 12) -> list[str]:
    r = rb_lookup(pid)
    if r is None:
        return []
    return [colour_name(int(c)) for c, _ in sorted(r["colors"].items(), key=lambda kv: -kv[1])[:limit]]


# ------------------------------------------------------------------ measured part info
_INFO_PATH = os.path.join(CACHE_DIR, "part_info.json")
INFO_VERSION = 5
_INFO_LOADED = False


def _load_info():
    global _INFO_LOADED
    if _INFO_LOADED:
        return
    _INFO_LOADED = True
    if os.path.exists(_INFO_PATH):
        try:
            for k, v in json.load(open(_INFO_PATH)).items():
                if v.get("v") == INFO_VERSION:
                    _INFO.setdefault(k, v)
        except (OSError, ValueError):
            pass


def _store(path: str, data) -> bool:
    """Write a cache file in one step. A cache this process may not write to (the sandboxed child on a server)
    is simply left as it is."""
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(tmp, "w") as f:
            json.dump(data, f)
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def save_info():
    _store(_INFO_PATH, dict(_INFO))       # a copy: another thread may be measuring parts meanwhile


def has_info(fn: str) -> bool:
    """True when this library file's measurements are already known (fn as part_info stores it)."""
    _load_info()
    return fn in _INFO


def add_info(fn: str, info: dict):
    """Take in measurements made by another process of this host."""
    _load_info()
    if isinstance(info, dict) and info.get("v") == INFO_VERSION:
        _INFO.setdefault(fn, info)


def part_info(pid: str) -> dict:
    lib = library()
    _load_info()
    try:
        fn = lib.canonical(pid)
    except Exception:
        raise KeyError(pid)
    if fn in _INFO:
        return _INFO[fn]
    if not lib.has(fn):
        raise KeyError(pid)
    p = lib.parse(fn)
    lo, hi = lib.bbox(fn)
    conns = snap_library().connectors(fn)
    up = np.array([0.0, -1.0, 0.0])
    vert_astuds = [c for c in conns if c.kind == "astud" and abs(c.axis[1]) > 0.9]
    astuds = []
    for c in vert_astuds:
        ends = (c.pos[1] + c.axis[1] * c.t0, c.pos[1] + c.axis[1] * c.t1)
        if max(ends) >= hi[1] - 4.5:
            astuds.append(c)
    studs_up = [c for c in conns if c.kind == "stud" and c.axis @ up > 0.9]
    side_studs = [c for c in conns if c.kind == "stud" and abs(c.axis[1]) < 0.3]
    bottom_y = float(hi[1])
    if astuds:      # the underside is the plane where the anti-studs open (clips etc. may hang lower)
        bottom_y = float(max(max(c.pos[1] + c.axis[1] * c.t0, c.pos[1] + c.axis[1] * c.t1) for c in astuds))
    body_top = float(min(c.pos[1] for c in studs_up)) if studs_up else float(lo[1])
    # the stud lattice phase comes from vertical studs / anti-studs; cells are what the body fully spans
    ref = (astuds or studs_up or vert_astuds)
    f0 = np.zeros(2)
    f1 = np.zeros(2)
    for k, ax in enumerate((0, 2)):
        size = hi[ax] - lo[ax]
        if abs(size / 20 - round(size / 20)) < 0.06 and round(size / 20) >= 1:
            f0[k], f1[k] = lo[ax], hi[ax]          # a whole number of studs wide: the body is the footprint
            anchor = "body"
            continue
        if ref:
            phase = (ref[0].pos[ax] - 10.0) % 20.0
            anchor = "lattice"
        else:
            size = hi[ax] - lo[ax]
            phase = (lo[ax] % 20.0) if abs(size / 20 - round(size / 20)) < 0.06 else (((lo[ax] + hi[ax]) / 2 - 10) % 20)
            anchor = "bbox"
        a = phase + 20.0 * np.ceil((lo[ax] - phase - 1.0) / 20.0)
        b = phase + 20.0 * np.floor((hi[ax] - phase + 1.0) / 20.0)
        if b <= a:
            a = phase + 20.0 * np.floor(((lo[ax] + hi[ax]) / 2 - phase) / 20.0)
            b = a + 20.0
        f0[k], f1[k] = a, b
    # the body itself can be wider than the stud grid (e.g. round or overhanging parts): keep bbox too
    centre = (f0 + f1) / 2
    facing = None
    why = ""
    if side_studs:
        v = np.mean([c.axis for c in side_studs], axis=0)
        facing, why = _dominant(v[0], v[2]), "side studs"
    desc_l = p.desc.lower()
    if facing is None and "inverted" in desc_l and astuds and "slope" in desc_l:
        v = np.mean([c.pos for c in astuds], axis=0)
        dx, dz = centre[0] - v[0], centre[1] - v[2]
        if max(abs(dx), abs(dz)) > 2:
            facing, why = _dominant(dx, dz), "overhang"
    if facing is None and any(k in desc_l for k in ("slope", "curved", "wedge", "windscreen", "roof", "nose")):
        try:
            facing, why = _low_edge(fn, f0, f1), "low edge"
            if facing is None:
                why = ""
        except Exception:
            pass
    if facing is None:
        feats = [c for c in conns if c.kind in ("clip", "bar", "ball", "socket", "finger", "gen", "pin", "axle")]
        if feats:
            v = np.mean([c.pos for c in feats], axis=0)
            dx, dz = v[0] - centre[0], v[2] - centre[1]
            if max(abs(dx), abs(dz)) > 6:
                facing, why = _dominant(dx, dz), feats[0].kind
    if facing is None:
        try:
            from .shapes import shape
            com = shape(fn).com
            dx, dz = centre[0] - com[0], centre[1] - com[2]
            if max(abs(dx), abs(dz)) > 0.9:
                facing, why = _dominant(dx, dz), "thin side"
        except Exception:
            pass
    kinds: dict[str, int] = {}
    for c in conns:
        kinds[c.kind] = kinds.get(c.kind, 0) + 1
    rb = rb_lookup(lib.part_id(fn))
    info = {
        "id": lib.part_id(fn), "file": fn, "desc": re.sub(r"\s+", " ", p.desc).strip(), "category": p.category,
        "w": round(float((f1[0] - f0[0]) / STUD), 2), "d": round(float((f1[1] - f0[1]) / STUD), 2),
        "h": _snap(float((bottom_y - body_top) / PLATE)),
        "f0": f0.tolist(), "f1": f1.tolist(), "bottom_y": bottom_y, "body_top": body_top,
        "bbox_lo": [float(v) for v in lo], "bbox_hi": [float(v) for v in hi], "anchor": anchor,
        "facing": facing, "facing_why": why,
        "top_studs": [list(t) for t in sorted({(_half((c.pos[0] - f0[0] - 10) / 20),
                                                 _half((c.pos[2] - f0[1] - 10) / 20)) for c in studs_up})],
        "bottom_cells": [list(t) for t in sorted({(_half((c.pos[0] - f0[0] - 10) / 20),
                                                    _half((c.pos[2] - f0[1] - 10) / 20)) for c in astuds})],
        "body": [round(float((hi[0] - lo[0]) / STUD), 2), round(float((hi[2] - lo[2]) / STUD), 2)],
        "side_studs": len(side_studs), "connectors": kinds,
        "popularity": int(rb["n"]) if rb else 0, "n_colors": len(rb["colors"]) if rb else 0, "v": INFO_VERSION,
    }
    _INFO[fn] = info
    return info


def _low_edge(fn: str, f0, f1) -> str | None:
    """Direction in which a sloped part gets lower, from its measured top surface."""
    from .shapes import shape
    pts = shape(fn).pts
    cell = 4.0
    ix = np.floor((pts[:, 0] - f0[0]) / cell).astype(int)
    iz = np.floor((pts[:, 2] - f0[1]) / cell).astype(int)
    nx = max(1, int(round((f1[0] - f0[0]) / cell)))
    nz = max(1, int(round((f1[1] - f0[1]) / cell)))
    ok = (ix >= 0) & (ix < nx) & (iz >= 0) & (iz < nz)
    top = np.full((nx, nz), np.nan)
    order = np.argsort(-pts[ok, 1])
    top[ix[ok][order], iz[ok][order]] = pts[ok, 1][order]          # smallest y (highest) wins
    def strip(a):
        a = a[~np.isnan(a)]
        return float(a.mean()) if len(a) else np.nan
    kx, kz = max(1, nx // 4), max(1, nz // 4)
    left, right = strip(top[:kx, :]), strip(top[-kx:, :])
    front, back = strip(top[:, :kz]), strip(top[:, -kz:])
    best = None
    for name, lowv, highv in (("front", front, back), ("back", back, front), ("left", left, right),
                              ("right", right, left)):
        if np.isnan(lowv) or np.isnan(highv):
            continue
        diff = lowv - highv            # y grows downward: positive = this side is lower
        if diff > 5.0 and (best is None or diff > best[0]):
            best = (diff, name)
    return best[1] if best else None


def _half(v: float):
    r = round(v * 2) / 2
    return int(r) if r == int(r) else r


def _snap(v: float) -> float:
    r = round(v * 4) / 4
    return r if abs(r - v) < 0.07 else round(v, 2)


def _dominant(dx: float, dz: float) -> str | None:
    if max(abs(dx), abs(dz)) < 1e-6:
        return None
    if abs(dx) >= abs(dz):
        return "right" if dx > 0 else "left"
    return "back" if dz > 0 else "front"


def describe_part(pid: str, colours_too: bool = False) -> str:
    """One compact line for prompts and tool results."""
    i = part_info(pid)
    s = f"{i['id']}  {i['desc']}  cells {_g(i['w'])}x{_g(i['d'])}, {_g(i['h'])} plates tall"
    if abs(i["body"][0] - i["w"]) > 0.3 or abs(i["body"][1] - i["d"]) > 0.3:
        s += f" (body {_g(i['body'][0])}x{_g(i['body'][1])} studs)"
    ncell = int(round(i["w"] * i["d"]))
    ts = [tuple(t) for t in i["top_studs"]]
    whole = lambda cells: all(isinstance(a, int) and isinstance(b, int) for a, b in cells)
    if not ts:
        s += "; no top studs"
    elif len(ts) != ncell or not whole(ts):
        s += f"; top studs only at cells {ts[:10]}" + (" (.5 = centred between cells)" if not whole(ts) else "")
    bc = [tuple(t) for t in i["bottom_cells"] if isinstance(t[0], int) and isinstance(t[1], int)]
    if bc and len(bc) != ncell:
        s += f"; attaches below only at cells {bc[:10]}"
    elif not bc and i["connectors"].get("astud", 0) == 0:
        s += "; no anti-studs underneath"
    if i["facing"]:
        s += f"; at rot=0 its {i['facing_why']} face{'s' if i['facing_why'] != 'side studs' else ''} {i['facing']}"
    if i["side_studs"]:
        s += f" ({i['side_studs']} side stud{'s' if i['side_studs'] > 1 else ''})"
    extra = {k: v for k, v in i["connectors"].items() if k not in ("stud", "astud")}
    if extra:
        s += "; also " + ", ".join(f"{v} {k}" for k, v in extra.items())
    if colours_too:
        av = available_colours(i["id"], 10)
        if av:
            s += "; made in " + ", ".join(av)
    return s


def _g(v):
    return f"{v:g}"


# ------------------------------------------------------------------ search
_SEARCH: list | None = None


def _search_index():
    global _SEARCH
    if _SEARCH is not None:
        return _SEARCH
    path = os.path.join(CACHE_DIR, "search_index.json")
    if os.path.exists(path):
        _SEARCH = json.load(open(path))
        return _SEARCH
    lib = library()
    rb = rebrickable()["parts"]
    rows = []
    pat = re.compile(r"^(parts/)?[0-9a-z]+\.dat$")
    for key in lib.index:
        if "/" in key or not pat.match(key):
            continue
        pid = key[:-4]
        r = rb_lookup(pid)
        mpat = re.match(r"^(98138|3070b|3069b|3068b|14769|4150|2431|25269|3626c|6141|4073)p[0-9a-z]+$", pid)
        if mpat and not mpat.group(1).startswith("3626"):
            r = {"n": 300, "colors": (rb_lookup(mpat.group(1)) or {"colors": {}})["colors"]}
        if r is None or r["n"] < 40:
            continue
        try:
            head = open(lib.index[key], "r", encoding="utf-8", errors="replace").read(600)
        except OSError:
            continue
        first = head.split("\n", 1)[0][2:].strip()
        if first.startswith(("~", "_", "=")) or "Sticker" in first or "Duplo" in first or "Minifig " in first[:8] \
                and "Minifig" == first.split()[0] and False:
            continue
        if "!LDRAW_ORG Part" not in head and "!LDRAW_ORG Shortcut" in head:
            continue
        rows.append([pid, re.sub(r"\s+", " ", first), r["n"], len(r["colors"])])
    rows.sort(key=lambda t: -t[2])
    _SEARCH = rows
    _store(path, rows)
    return rows


def search(query: str, limit: int = 12, colour: str | None = None) -> list[dict]:
    """Keyword search over real elements, most common first."""
    toks = [t for t in re.split(r"[^a-z0-9.]+", query.lower()) if t]
    syn = {"grey": "", "gray": "", "sloped": "slope", "curve": "curved", "round": "round", "wheel": "wheel",
           "tyre": "tyre", "tire": "tyre", "window": "window", "snot": "stud", "eyes": "eye", "eyeball": "eye"}
    toks = [syn.get(t, t) for t in toks]
    toks = [t for t in toks if t]
    q = " ".join(toks)
    for a, b in (("wedge plate", "wing"), ("wedge", "wing"), ("cheese", "slope 31 1x1"), ("jumper", "centre stud"),
                 ("curved slope", "slope curved"), ("bow", "curved"), ("leaf", "leaves"), ("pupil", "eye"),
                 ("macaroni", "round corner"), ("cylinder", "round brick"), ("headlamp", "headlight"),
                 ("antennae", "antenna"), ("feathers", "feather"), ("teeth", "tooth"), ("claws", "claw"),
                 ("windshield", "windscreen"), ("propellor", "propeller"), ("tires", "tyre"), ("wheels", "wheel")):
        q = re.sub(rf"\b{a}\b", b, q)
    toks = q.split()
    code = None
    if colour:
        from .ldraw import colour_code
        try:
            code = str(colour_code(colour))
        except ValueError:
            code = None
    if code is None and len(toks) > 1:
        # colour words inside the query ("curved slope 2x2 white") are a colour filter, not part of the name
        from .ldraw import colour_code
        for width in (3, 2, 1):
            for k in range(len(toks) - width + 1):
                phrase = " ".join(toks[k:k + width])
                if phrase in ("round", "flat", "bar", "plate", "brick", "tile", "wing", "panel", "tan") and width == 1 \
                        and phrase != "tan":
                    continue
                try:
                    c = colour_code(phrase)
                except ValueError:
                    continue
                if phrase.isdigit():
                    continue
                code = str(c)
                toks = toks[:k] + toks[k + width:]
                break
            if code is not None:
                break
    filler = {"a", "an", "the", "for", "with", "and", "of", "to", "small", "big", "large", "lego", "piece", "part",
              "element", "wide", "long"}
    core = [t for t in toks if t not in filler] or toks
    strict, loose = [], []
    for pid, desc, n, nc in _search_index():
        d = desc.lower()
        dn = re.sub(r"\s+x\s+", "x", d)
        if pid in toks:
            score, full = 100, True
        else:
            hits = sum(1 for t in core if t in d or t in dn)
            if hits == 0:
                continue
            score = hits
            full = hits >= len(core) or (len(core) > 2 and hits >= len(core) - 1)
        if code is not None:
            r = rb_lookup(pid)
            if not r or code not in r["colors"]:
                continue
        (strict if full else loose).append((score, n, pid))
    strict.sort(key=lambda t: (-t[0], -t[1]))
    out = [(t, False) for t in strict[:limit]]
    if len(out) < limit and loose:
        # nothing (or too little) has all the words: fall back to the parts sharing the most words
        need = max(1, (len(core) + 1) // 2) if out else 1
        loose = [t for t in loose if t[0] >= need]
        loose.sort(key=lambda t: (-t[0], -t[1]))
        out += [(t, True) for t in loose[:limit - len(out)]]
    res = []
    for (_s, n, pid), partial in out:
        try:
            res.append({"id": pid, "line": describe_part(pid), "popularity": n, "partial": partial})
        except Exception:
            continue
    return res


# ------------------------------------------------------------------ symmetry / mirroring
_SYM: dict[str, tuple] = {}


def symmetry(pid: str) -> tuple:
    """(mirror-symmetric across local x, across local z, across the x=z diagonal, across the x=-z diagonal)"""
    lib = library()
    fn = lib.canonical(pid)
    if fn in _SYM:
        return _SYM[fn]
    t, _ = lib.mesh(fn)
    v = np.unique(np.round(t.reshape(-1, 3), 1), axis=0)
    a = {tuple(r) for r in np.round(v, 0)}

    def sym(fn_):
        b = {tuple(r) for r in np.round(fn_(v.copy()), 0)}
        return len(a ^ b) <= 0.04 * len(a)

    def fx(m):
        m[:, 0] *= -1
        return m

    def fz(m):
        m[:, 2] *= -1
        return m

    def d1(m):
        return m[:, [2, 1, 0]]

    def d2(m):
        m = m[:, [2, 1, 0]]
        m[:, 0] *= -1
        m[:, 2] *= -1
        return m
    _SYM[fn] = (sym(fx), sym(fz), sym(d1), sym(d2))
    return _SYM[fn]


_PAIRS: dict[str, str] | None = None


def mirror_partner(pid: str) -> str | None:
    """Left/right counterpart of an asymmetric part, found by its LDraw description."""
    global _PAIRS
    lib = library()
    if _PAIRS is None:
        _PAIRS = {}
        by_desc = {}
        for row in _search_index():
            by_desc[row[1].lower()] = row[0]
        for d, pid_ in by_desc.items():
            for a, b in (("left", "right"), ("right", "left")):
                if re.search(rf"\b{a}\b", d):
                    other = by_desc.get(re.sub(rf"\b{a}\b", b, d))
                    if other:
                        _PAIRS[pid_] = other
    return _PAIRS.get(lib.part_id(lib.canonical(pid)))
