"""Worked examples: complete official models (LDraw OMR, CC BY 4.0) rewritten in the construction-script language.

The generator learns real construction - chassis, wheel mounts, glazing, sideways (SNOT) panels, shaping - from
whole models written in the same notation it writes itself. Every example is converted placement by placement,
run through the sandbox and compared with the source, so what the model reads is exact.
"""
from __future__ import annotations

import io
import json
import math
import os
import re
from collections import Counter

import numpy as np

from . import STUD, PLATE, DATA
from . import catalog, reflib
from .api import UPS, _ry, _rx, _orient
from .ldraw import library, colour_name, colour_code

EX_DIR = os.path.join(DATA, "refs", "exemplars")
MODELS = os.path.join(DATA, "refs", "models.json")
SEGMENT = re.compile(r"^\d+-\d+[a-z]+\d*\.dat$", re.I)        # LSynth hose/string segments, not pieces

ORIENT: dict[tuple, tuple] = {}
for _up, (_r0, _p0) in UPS.items():
    for _rot in (0, 90, 180, 270):
        _R = _ry(_r0) @ _rx(_p0) @ _ry(_rot)
        ORIENT.setdefault(tuple(int(v) for v in np.round(_R).flatten()), (_up, _rot))


# ------------------------------------------------------------------ reading a set file
def _resolve(lib, child: str):
    """Official library file for a part reference; set files embed then-unofficial parts as '<set> - <part>.dat'."""
    for cand in (child, child.split(" - ", 1)[1] if " - " in child else None):
        if not cand:
            continue
        try:
            fn = lib.canonical(cand)
        except Exception:
            continue
        if lib.has(fn):
            return fn
    return None


def _group_name(section: str) -> str:
    s = re.sub(r"\.(ldr|mpd)$", "", section, flags=re.I)
    s = re.sub(r"^\s*\d{3,6}(-\d+)?\s*-\s*", "", s)
    s = re.sub(r"-\d+$", "", s).strip().lower()
    return re.sub(r"[^a-z0-9 ]+", " ", s).strip() or "part"


def flatten_groups(name: str, secs: dict, depth=0, colour=16, group="", M0=None) -> list:
    """[(part file, colour, 4x4, group)] for one section; group = the first-level sub-model a part came from."""
    lib = library()
    out = []
    if depth > 8:
        return out
    for col, v, child in secs.get(name.lower(), []):
        M = np.eye(4)
        M[:3, 3] = v[0:3]
        M[:3, :3] = np.array(v[3:12]).reshape(3, 3)
        if M0 is not None:
            M = M0 @ M
        c = colour if col == 16 else col
        key = child.lower()
        if key in secs and not key.endswith(".dat"):
            out += flatten_groups(child, secs, depth + 1, c, group or _group_name(child), M)
        else:
            fn = _resolve(lib, child)
            if fn:
                out.append((fn, c, M, group))
    return out


def _skip(fn: str) -> str | None:
    """Reason a placement is left out of an example (not a building element), else None."""
    if SEGMENT.match(os.path.basename(fn)):
        return "segment"
    try:
        d = library().parse(fn).desc.strip()
    except Exception:
        return "unknown"
    low = d.lower().lstrip("~=_")
    if low.startswith("sticker"):
        return "sticker"
    if low.startswith("minifig"):
        return "minifig"
    return None


def load_section(model_id: int, section: str | None = None, yaw: int = 0):
    """(parts [(fn, colour, M, group)], section name, all section names) for an OMR model on disk.
    yaw turns the whole model counter-clockwise seen from above (so that its front faces -y, the viewer)."""
    txt = open(os.path.join(reflib.OMR_DIR, f"{model_id}.mpd"), encoding="utf-8", errors="replace").read()
    order, secs, _ = reflib.parse_mpd(txt)
    name = order[0]
    if section:
        hits = [o for o in order if o.lower() == section.lower()] or [o for o in order if section.lower() in o.lower()]
        if not hits:
            raise KeyError(f"no section matching {section!r} in OMR model {model_id}")
        name = hits[0]
    parts = [p for p in flatten_groups(name, secs) if _skip(p[0]) is None]
    if yaw:
        Y = np.eye(4)
        Y[:3, :3] = _ry(yaw)
        parts = [(fn, c, Y @ M, g) for fn, c, M, g in parts]
    return parts, name, order


def main_component(parts: list) -> list:
    """The largest connected group of parts (drops cones, stands and other loose extras packed with a set)."""
    from .model import Model, Placement
    from .validate import analyze
    if len(parts) < 2:
        return parts
    m = Model(name="x", placements=[Placement(part=fn, color=c, M=M) for fn, c, M, g in parts])
    rep = analyze(m, collisions=True, near_miss=False)
    keep = set(rep["components"][0])
    return [p for i, p in enumerate(parts) if i in keep]


# ------------------------------------------------------------------ placement -> script line
def _n(v: float) -> str:
    r = round(float(v), 3)
    if abs(r - round(r)) < 1e-9:
        return str(int(round(r)))
    return f"{r:g}"


def _tl(info: dict, rot: int) -> np.ndarray:
    """Translation Frame.add gives a part placed at (0, 0, 0) with this rot."""
    R = _ry(rot)
    f0, f1 = info["f0"], info["f1"]
    xs, zs = [], []
    for cx in (f0[0], f1[0]):
        for cz in (f0[1], f1[1]):
            p = R @ np.array([cx, 0.0, cz])
            xs.append(p[0])
            zs.append(p[2])
    return np.array([-min(xs), -info["bottom_y"], -min(zs)])


def _euler(R: np.ndarray):
    """(rot, pitch, roll) in degrees with R = Ry(rot) Rx(pitch) Rz(roll), or None."""
    sb = -float(R[1, 2])
    if abs(sb) > 0.9999:
        return None
    b = math.asin(sb)
    c = math.atan2(float(R[1, 0]), float(R[1, 1]))
    a = math.atan2(-float(R[0, 2]), float(R[2, 2]))
    ang = tuple(round(math.degrees(v), 2) for v in (a, b, c))
    if not np.allclose(_orient(*ang), R, atol=2e-3):
        return None
    return ang


def script_line(fn: str, c: int, M: np.ndarray, seen: set | None = None) -> str | None:
    lib = library()
    pid = lib.part_id(fn)
    try:
        info = catalog.part_info(pid)
    except KeyError:
        return None
    R, T = M[:3, :3], M[:3, 3]
    col = colour_name(c).replace("_", " ").lower()
    try:
        if colour_code(col) != int(c):
            col = None
    except ValueError:
        col = None
    cq = f'"{col}"' if col else str(int(c))            # a name only when it reads back as the same colour
    note = ""
    if seen is not None and pid not in seen:
        seen.add(pid)
        note = "   # " + re.sub(r"\s+", " ", info["desc"])[:40]
    Rr = np.round(R)
    if np.allclose(R, Rr, atol=1e-4) and abs(np.linalg.det(Rr) - 1) < 1e-6:
        up, rot = ORIENT[tuple(int(v) for v in Rr.flatten())]
        tl = _tl(info, rot)
        tail = f', {cq}' + (f", rot={rot})" if rot else ")") + note
        if up == "up":
            x, y, z = (T[0] - tl[0]) / STUD, (T[2] - tl[2]) / STUD, -(T[1] - tl[1]) / PLATE
            return f'add("{pid}", {_n(x)}, {_n(y)}, {_n(z)}' + tail
        r0, p0 = UPS[up]
        tf = T - (_ry(r0) @ _rx(p0)) @ tl
        return (f'sub({_n(tf[0] / STUD)}, {_n(tf[2] / STUD)}, {_n(-tf[1] / PLATE)}, up="{up}")'
                f'.add("{pid}", 0, 0, 0' + tail)
    if abs(np.linalg.det(R) - 1) > 1e-3:
        return None                                   # mirrored placement: not a real orientation of the part
    ang = _euler(R)
    if ang is None:
        return None
    tf = T - _orient(*ang) @ _tl(info, 0)
    return (f'sub({_n(tf[0] / STUD)}, {_n(tf[2] / STUD)}, {_n(-tf[1] / PLATE)}, rot={_n(ang[0])}, pitch={_n(ang[1])}, '
            f'roll={_n(ang[2])}).add("{pid}", 0, 0, 0, {cq})' + note)


def to_script(parts: list) -> tuple[str, dict]:
    """Construction script for [(fn, colour, M, group)]; returns (script, stats). Placements keep the set's own
    building order; the model is moved so its min corner sits at the origin and its lowest point on the ground."""
    local, size = reflib.local_frame([(fn, c, M) for fn, c, M, g in parts])
    lines, seen, left_out = [], set(), Counter()
    cur = object()
    kept = []
    for (fn, c, M), src in zip(local, parts):
        line = script_line(fn, c, M, seen)
        if line is None:
            left_out[library().part_id(fn)] += 1
            continue
        g = src[3] or "body"
        if g != cur:
            lines.append(f'with group("{g}"):')
            cur = g
        lines.append("    " + line)
        kept.append((fn, c, M))
    sideways = sum(1 for ln in lines if ".add(" in ln and "sub(" in ln)
    stats = {"parts": len(kept), "left_out": dict(left_out), "sideways": sideways,
             "size_studs": [round(float(size[0]), 1), round(float(size[1]), 1)],
             "height_plates": round(float(size[2]), 1)}
    return "\n".join(lines) + "\n", stats, kept


def verify(script: str, kept: list, tol: float = 0.06) -> dict:
    """Run the script and compare every placement with the source. Returns counts and the physical check."""
    from .sandbox import run_script
    from .validate import analyze
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        model, info = run_script(script, td, timeout=180.0)
    if model is None or info.get("error"):
        return {"ok": False, "error": (info.get("error") or {}).get("message", "no model")}
    left = list(model.placements)
    missing = 0
    for fn, c, M in kept:
        hit = None
        for k, p in enumerate(left):
            if p.part == fn and p.color == c and np.allclose(p.M, M, atol=tol):
                hit = k
                break
        if hit is None:
            missing += 1
        else:
            left.pop(hit)
    rep = analyze(model)
    return {"ok": missing == 0 and not left, "missing": missing, "extra": len(left), "parts": len(model),
            "buildable": bool(rep["buildable"]), "collisions": len(rep["collisions"]),
            "floating": len(rep["floating"]), "unverified": len(rep["unverified"]),
            "stable": bool(rep["stability"]["stable"])}


# ------------------------------------------------------------------ verified examples on disk
# Candidates checked by eye for orientation (front toward the viewer) and by the physical check.
# title = what the model shows; tags drive the choice of examples for a request.
CANDIDATES = [
    {"model_id": 1603, "section": "75893-1", "yaw": 0, "category": "vehicle: car",
     "title": "2018 Dodge Challenger SRT Demon", "tags": "car muscle coupe modern sports road"},
    {"model_id": 1603, "section": "75893-3", "yaw": 0, "category": "vehicle: car",
     "title": "1970 Dodge Charger R/T", "tags": "car muscle coupe classic vintage 1970s road"},
    {"model_id": 1602, "section": None, "yaw": 0, "category": "vehicle: car",
     "title": "Bugatti Chiron", "tags": "car supercar hypercar coupe modern sports curved"},
    {"model_id": 1601, "section": None, "yaw": 0, "category": "vehicle: car",
     "title": "Chevrolet Corvette Z06", "tags": "car sports coupe modern curved low"},
    {"model_id": 1327, "section": "Car.ldr", "yaw": 90, "category": "vehicle: car",
     "title": "1985 Audi Sport quattro S1", "tags": "car rally hatchback classic vintage 1980s spoiler wing"},
    {"model_id": 1604, "section": None, "yaw": 0, "category": "vehicle: car",
     "title": "1974 Porsche 911 Turbo 3.0", "tags": "car sports coupe classic vintage 1970s porsche 911 spoiler"},
]


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:48]


_SETS = None


def _set_meta(model_id: int) -> dict:
    global _SETS
    if _SETS is None:
        p = os.path.join(DATA, "refs", "omr_index.json")
        _SETS = {s.get("model_id"): s for s in (json.load(open(p)) if os.path.exists(p) else [])}
    s = _SETS.get(model_id) or {}
    author = ""
    try:
        txt = open(os.path.join(reflib.OMR_DIR, f"{model_id}.mpd"), encoding="utf-8", errors="replace").read(4000)
        m = re.search(r"^0 Author:\s*(.+)$", txt, flags=re.M)
        author = m.group(1).strip() if m else ""
    except OSError:
        pass
    return {"set": str(s.get("number", "")), "set_name": s.get("name", ""), "theme": s.get("theme", ""),
            "year": s.get("year", ""), "author": author,
            "source": (f"https://library.ldraw.org/omr/sets/{s['set_page_id']}" if s.get("set_page_id") else
                       "https://library.ldraw.org/omr")}


def build_example(cand: dict, renderer=None, force=False) -> dict | None:
    """Convert, verify and cache one example. Returns its record ('script' and 'preview' are file paths)."""
    os.makedirs(EX_DIR, exist_ok=True)
    parts, name, order = load_section(cand["model_id"], cand.get("section"), cand.get("yaw", 0))
    key = f"{cand['model_id']}__{_slug(name)}"
    rec_path = os.path.join(EX_DIR, key + ".json")
    if os.path.exists(rec_path) and not force:
        rec = json.load(open(rec_path))
        if os.path.exists(rec["script"]) and (rec.get("preview") or renderer is None):
            return rec
    parts = main_component(parts)
    if len(parts) < 12:
        return None
    script, stats, kept = to_script(parts)
    check = verify(script, kept)
    lib = library()
    elements = Counter(lib.part_id(fn) for fn, c, M in kept)
    rec = {"key": key, "model_id": cand["model_id"], "section": name, "title": cand.get("title") or name,
           "category": cand.get("category", ""), "tags": cand.get("tags", ""), **_set_meta(cand["model_id"]),
           **stats, "elements": dict(elements), "check": check,
           "script": os.path.join(EX_DIR, key + ".py"), "preview": None,
           "licence": "CC BY 4.0 (LDraw Official Model Repository)"}
    open(rec["script"], "w").write(script)
    if renderer is not None:
        from .render import contact_sheet
        from .model import Model, Placement
        m = Model(name=key, placements=[Placement(part=fn, color=c, M=M) for fn, c, M in kept])
        open(os.path.join(EX_DIR, key + ".ldr"), "w").write(m.to_ldraw(steps=False))
        ims = renderer.views(m.to_ldraw(steps=False), views=("front-left", "back-right", "right", "top"), size=448)
        sheet = contact_sheet(ims, ["front-left", "back-right", "right", "top"], cols=2)
        rec["preview"] = os.path.join(EX_DIR, key + ".jpg")
        sheet.save(rec["preview"], quality=86)
    json.dump(rec, open(rec_path, "w"), indent=1)
    return rec


def records() -> list[dict]:
    out = []
    if os.path.isdir(EX_DIR):
        for fn in sorted(os.listdir(EX_DIR)):
            if fn.endswith(".json"):
                try:
                    out.append(json.load(open(os.path.join(EX_DIR, fn))))
                except ValueError:
                    pass
    return out


_STOP = set("a an the of in with and its for to on at from by is are see through about scale long wide studs".split())


def choose(prompt: str, category: str = "", k: int = 2, exclude_sets=(), part_budget: int | None = None) -> list[dict]:
    """The k verified examples most useful for a request. exclude_sets: set numbers that must not be shown
    (the model a result will be judged against)."""
    words = {w for w in re.findall(r"[a-z0-9]+", (prompt + " " + category).lower()) if w not in _STOP and len(w) > 2}
    excl = {str(x).split("-")[0] for x in exclude_sets}
    cat = category.split(":")[0].strip().lower()
    scored = []
    for r in records():
        if not r["check"].get("ok") or not r["check"].get("buildable"):
            continue
        if r["set"].split("-")[0] in excl:
            continue
        rc = r.get("category", "")
        s = 0.0
        if category and rc.lower() == category.lower():
            s += 6
        elif cat and rc.split(":")[0].strip().lower() == cat:
            s += 3
        tags = set(re.findall(r"[a-z0-9]+", (r.get("tags", "") + " " + r.get("title", "")).lower()))
        s += 1.5 * len(words & tags)
        if part_budget:
            s -= min(3.0, abs(r["parts"] - part_budget) / max(part_budget, 1) * 3)
        scored.append((s, r["key"], r))
    scored.sort(key=lambda t: (-t[0], t[1]))
    picked, seen_titles = [], set()
    for s, key, r in scored:
        if s <= 0 and picked:
            break
        if r["title"] in seen_titles:
            continue
        picked.append(r)
        seen_titles.add(r["title"])
        if len(picked) >= k:
            break
    return picked


INTRO = """WORKED EXAMPLES (read these first; the request follows them). {n} official LEGO set{s} of a subject \
related to the request, written in the same construction-script language you write, with exact part placements in \
the set's own building order. Each passes the physical check as written. Study how a professional designer builds this kind of model: the chassis and how low it sits, how the wheels \
are mounted, which purpose-made elements carry the shape, how sideways (sub(..., up=...)) parts make smooth flanks \
and faces, how glazing and roof are done, and how few parts are needed.

Use them for construction, not for looks: you may reuse a whole sub-structure (for example the chassis with its \
wheel mounts, wheels and mudguards) and its exact coordinates as the starting point of your script, then design \
everything that gives the requested subject its own shape, proportions, colours and details. Your model must be \
recognisably the requested subject, not one of the examples in another colour."""


def blocks(recs: list[dict]) -> list[dict]:
    """Message blocks presenting examples to the generator: intro, then picture + script for each, then a
    catalogue line for every element they use."""
    from .session import _text, _image
    if not recs:
        return []
    out = [_text(INTRO.format(n=len(recs), s="s" if len(recs) > 1 else ""))]
    elements = Counter()
    for k, r in enumerate(recs):
        theme = (r.get("theme") or "").split(" > ")[0]
        out.append(_text(f"EXAMPLE {k + 1}: {r['title']} - official LEGO set {r['set']}"
                         f"{' (' + theme + ', ' + str(r['year']) + ')' if theme else ''}. {r['parts']} parts, "
                         f"{r['size_studs'][0]:g} x {r['size_studs'][1]:g} studs, {r['height_plates']:g} plates tall, "
                         f"{r['sideways']} parts built sideways. Views: front-left, back-right, right, top."))
        if r.get("preview") and os.path.exists(r["preview"]):
            out.append(_image(open(r["preview"], "rb").read()))
        out.append(_text(f"Construction script of example {k + 1}:\n\n```python\n" + open(r["script"]).read() + "```"))
        elements.update(r.get("elements") or {})
    lines = []
    for pid, n in elements.most_common():
        try:
            lines.append(catalog.describe_part(pid))
        except Exception:
            continue
    if lines:
        out.append(_text("Elements used in the examples (id, name, cell size at rot=0, height; notes):\n" +
                         "\n".join(lines)))
    return out
