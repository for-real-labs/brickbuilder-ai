"""Construction reference library: sub-assemblies of official LEGO sets taken from the LDraw Official Model
Repository (OMR, CC BY 4.0), indexed by subject and technique, with measured size, attachment points and
exact part placements that can be stamped into a build.
"""
from __future__ import annotations

import io
import json
import os
import re
from collections import Counter

import numpy as np

from . import DATA, STUD, PLATE
from .ldraw import library, colour_name, colour_code

REF_DIR = os.path.join(DATA, "refs")
OMR_DIR = os.path.join(REF_DIR, "omr")
INDEX = os.path.join(REF_DIR, "library.json")
PREVIEWS = os.path.join(REF_DIR, "previews")
SOURCES = os.path.join(REF_DIR, "sources.json")

_LIB: list | None = None
_BYID: dict | None = None

CATEGORY_WORDS = {
    "Birds": "bird eagle parrot owl duck penguin flamingo falcon hawk flyer chicken rooster swan phoenix toucan",
    "Insects": "insect bug bee butterfly spider ant beetle scorpion dragonfly mantis ladybird wasp insectoid",
    "Animals": "animal dinosaur dragon tiger lion dog cat rabbit creature fish shark horse bear panda monkey "
               "crocodile turtle safari rainforest jungle elephant giraffe wolf fox deer cow pig frog snake whale "
               "dolphin octopus crab kitten puppy rex raptor pony mouse squirrel koala",
    "Vehicles": "car truck van buggy racer bike motorcycle plane aeroplane airplane helicopter jet ship boat "
                "train locomotive tractor bus taxi ambulance rover speeder shuttle rocket kart loader crane digger "
                "bulldozer forklift trailer wagon fighter cruiser chopper roadster beetle camper dragster formula",
    "Architecture": "house building tower bridge castle station garage shop store cottage hotel museum temple "
                    "cathedral church skyline lighthouse windmill hideout fort wall gate arch modular villa cafe "
                    "restaurant bank hospital school barn hut pyramid pagoda palace",
}
TECH_ORDER = ["SNOT (sideways building)", "bracket", "clip-and-bar joint", "ball joint", "hinge", "turntable",
              "jumper offset", "curved slopes", "slopes", "inverted slopes", "wedge plates", "round parts",
              "tiles (smooth finish)", "wheels", "Technic frame", "gears", "axles and pins", "windows and doors",
              "arches", "plants", "transparent parts"]


# ------------------------------------------------------------------ parsing OMR files
def parse_mpd(text: str):
    """Returns (ordered section names, {lower name: [type-1 tuples]}, {lower name: header lines})."""
    order, secs, heads = [], {}, {}
    cur = "__main__"
    order.append(cur)
    secs[cur] = []
    heads[cur] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        s = line.strip()
        if s.startswith("0 FILE "):
            cur = s[7:].strip()
            order.append(cur)
            secs[cur.lower()] = []
            heads[cur.lower()] = []
            continue
        if s.startswith("0 NOFILE"):
            cur = "__skip__"
            secs.setdefault(cur, [])
            heads.setdefault(cur, [])
            continue
        key = cur.lower()
        if s.startswith("1 "):
            t = s.split(None, 14)
            if len(t) >= 15:
                try:
                    vals = [float(v) for v in t[2:14]]
                    col = int(t[1]) if re.fullmatch(r"-?\d+", t[1]) else 16
                except ValueError:
                    continue
                secs[key].append((col, vals, t[14].strip().replace("\\", "/")))
        elif s.startswith("0 ") and len(heads[key]) < 12:
            heads[key].append(s[2:].strip())
    if not secs["__main__"]:
        order = [o for o in order if o != "__main__"]
    return order, secs, heads


def flatten(name: str, secs: dict, depth=0, colour=16):
    """[(part file, colour, 4x4)] for one model section, sub-models expanded."""
    lib = library()
    out = []
    if depth > 8:
        return out
    for col, v, child in secs.get(name.lower(), []):
        M = np.eye(4)
        M[:3, 3] = v[0:3]
        M[:3, :3] = np.array(v[3:12]).reshape(3, 3)
        c = colour if col == 16 else col
        key = child.lower()
        if key in secs and not key.endswith(".dat"):
            for part, c2, M2 in flatten(child, secs, depth + 1, c):
                out.append((part, c2, M @ M2))
        else:
            try:
                fn = lib.canonical(child)
            except Exception:
                continue
            if lib.has(fn):
                out.append((fn, c, M))
    return out


def _desc(fn):
    try:
        return library().parse(fn).desc.strip()
    except Exception:
        return ""


def _is_quarter(R):
    return bool(np.allclose(R, np.round(R), atol=1e-4) and abs(abs(R[1, 1]) - 1) < 1e-4 and R[1, 1] > 0)


def local_frame(parts):
    """Translate placements so the assembly's min corner sits on the stud lattice at the origin, underside at y=0."""
    from .model import Placement, part_world_aabb
    from .validate import part_connectors, KID
    los, his, xs, zs, ys = [], [], [], [], []
    for fn, c, M in parts:
        lo, hi = part_world_aabb(Placement(part=fn, color=c, M=M))
        los.append(lo)
        his.append(hi)
        if _is_quarter(M[:3, :3]):
            pc = part_connectors(fn)
            sel = pc["kind"] == KID["stud"]
            if sel.any():
                p = pc["pos"][sel] @ M[:3, :3].T + M[:3, 3]
                xs.extend(((p[:, 0] - 10) % 20).round(1).tolist())
                zs.extend(((p[:, 2] - 10) % 20).round(1).tolist())
                ys.extend((p[:, 1] % 8).round(1).tolist())
    lo, hi = np.min(los, axis=0), np.max(his, axis=0)

    def mode(v, default=0.0):
        return Counter(v).most_common(1)[0][0] if v else default
    px, pz, py = mode(xs), mode(zs), mode(ys)
    x0 = px + 20 * np.floor((lo[0] - px + 0.05) / 20)
    z0 = pz + 20 * np.floor((lo[2] - pz + 0.05) / 20)
    y0 = py + 8 * np.ceil((hi[1] - py - 0.05) / 8)
    L = np.eye(4)
    L[:3, 3] = (-x0, -y0, -z0)
    out = [(fn, c, L @ M) for fn, c, M in parts]
    size = ((hi[0] - x0) / STUD, (hi[2] - z0) / STUD, (y0 - lo[1]) / PLATE)
    return out, size


def techniques(parts) -> list[str]:
    from .validate import part_connectors, KINDS
    t = Counter()
    n = len(parts)
    for fn, c, M in parts:
        d = _desc(fn).lower()
        pc = part_connectors(fn)
        kinds = {KINDS[k] for k in pc["kind"]}
        if "stud" in kinds:
            ax = pc["axis"][pc["kind"] == 0]
            if (np.abs(ax[:, 1]) < 0.3).any():
                t["SNOT (sideways building)"] += 1
        if not _is_quarter(M[:3, :3]) and abs(M[1, 1]) < 0.2:
            t["SNOT (sideways building)"] += 1
        if "bracket" in d:
            t["bracket"] += 1
        if "clip" in kinds or "clip" in d:
            t["clip-and-bar joint"] += 1
        if "ball" in d and ("joint" in d or "socket" in d or "towball" in d) or "ball" in kinds or "socket" in kinds:
            t["ball joint"] += 1
        if "hinge" in d:
            t["hinge"] += 1
        if "turntable" in d:
            t["turntable"] += 1
        if "centre stud" in d or "jumper" in d:
            t["jumper offset"] += 1
        if "slope" in d and "curved" in d or "curved top" in d:
            t["curved slopes"] += 1
        elif "slope" in d and "inverted" in d:
            t["inverted slopes"] += 1
        elif "slope" in d:
            t["slopes"] += 1
        if d.startswith("wing") or d.startswith("wedge"):
            t["wedge plates"] += 1
        if "round" in d or d.startswith(("cone", "dish", "cylinder")):
            t["round parts"] += 1
        if d.startswith("tile"):
            t["tiles (smooth finish)"] += 1
        if d.startswith(("wheel", "tyre")):
            t["wheels"] += 1
        if d.startswith("technic") and ("beam" in d or "brick" in d or "liftarm" in d):
            t["Technic frame"] += 1
        if "gear" in d and d.startswith("technic"):
            t["gears"] += 1
        if d.startswith("technic") and ("axle" in d or " pin" in d):
            t["axles and pins"] += 1
        if d.startswith(("window", "door", "glass", "windscreen")):
            t["windows and doors"] += 1
        if d.startswith("arch"):
            t["arches"] += 1
        if d.startswith("plant"):
            t["plants"] += 1
        if 32 <= c <= 60 or c in (285, 293, 294):
            t["transparent parts"] += 1
    out = []
    for name in TECH_ORDER:
        k = t.get(name, 0)
        need = 1 if name in ("SNOT (sideways building)", "bracket", "clip-and-bar joint", "ball joint", "hinge",
                             "turntable", "gears", "wheels", "arches", "plants") else max(2, n // 8)
        if k >= need:
            out.append(name)
    return out


def category(text: str, theme: str) -> str:
    low = " " + re.sub(r"[^a-z]+", " ", text.lower()) + " "
    for cat, words in CATEGORY_WORDS.items():
        for w in words.split():
            if f" {w} " in low or f" {w}s " in low:
                return cat
    top = theme.split(" > ")[0]
    if top in ("Technic", "Mindstorms"):
        return "Technic"
    if top in ("Architecture", "Modular Buildings"):
        return "Architecture"
    if top in ("Racers", "Speed Champions", "Train", "Model Team", "Boat"):
        return "Vehicles"
    return "Other"


def attachment(parts_local) -> dict:
    """Where an assembly offers studs on top and anti-studs underneath (cell coordinates), plus joint counts."""
    from .validate import part_connectors, KINDS
    top, bot, joints = [], [], Counter()
    for fn, c, M in parts_local:
        pc = part_connectors(fn)
        R, T = M[:3, :3], M[:3, 3]
        for k in range(len(pc["kind"])):
            kind = KINDS[pc["kind"][k]]
            a = R @ pc["axis"][k]
            p = R @ pc["pos"][k] + T
            if kind == "stud" and a[1] < -0.9:
                top.append((round(p[0] / STUD - 0.5, 1), round(p[2] / STUD - 0.5, 1), round(-p[1] / PLATE, 1)))
            elif kind == "astud" and abs(a[1]) > 0.9:
                e = max(p[1] + a[1] * pc["t0"][k], p[1] + a[1] * pc["t1"][k])
                bot.append((round(p[0] / STUD - 0.5, 1), round(p[2] / STUD - 0.5, 1), round(-e / PLATE, 1)))
            elif kind in ("clip", "bar", "pin", "pinhole", "axle", "axlehole", "ball", "socket", "gen"):
                joints[kind] += 1
    ztop = max((t[2] for t in top), default=None)
    free_top = sorted({(t[0], t[1]) for t in top if ztop is not None and t[2] >= ztop - 0.01})
    zbot = min((b[2] for b in bot), default=None)
    free_bot = sorted({(b[0], b[1]) for b in bot if zbot is not None and b[2] <= zbot + 0.01})
    return {"top_z": ztop, "top_studs": free_top[:40], "bottom_z": zbot, "bottom_cells": free_bot[:40],
            "joints": dict(joints)}


# ------------------------------------------------------------------ building the index
def build_library(verbose=True) -> list[dict]:
    lib = library()
    idx_path = os.path.join(REF_DIR, "omr_index.json")
    sets = json.load(open(idx_path)) if os.path.exists(idx_path) else []
    by_model = {s["model_id"]: s for s in sets if s.get("model_id") is not None}
    by_num = {s["number"]: s for s in sets}
    refs = []
    files = sorted(f for f in os.listdir(OMR_DIR) if f.endswith(".mpd"))
    for fi, f in enumerate(files):
        mid = int(f[:-4])
        try:
            text = open(os.path.join(OMR_DIR, f), encoding="utf-8", errors="replace").read()
            order, secs, heads = parse_mpd(text)
        except Exception:
            continue
        if not order:
            continue
        main = order[0]
        head = " | ".join(heads.get(main.lower(), [])[:6])
        meta = by_model.get(mid)
        if meta is None:
            m = re.match(r"\s*(\d{3,6})", main if main != "__main__" else head.replace("Name:", " "))
            if not m:
                m = re.search(r"Name:\s*(\d{3,6})", head)
            if m:
                meta = by_num.get(m.group(1) + "-1")
        author = ""
        for h in heads.get(main.lower(), []):
            if h.lower().startswith("author:"):
                author = h[7:].strip()
        set_num = meta["number"] if meta else ""
        set_name = meta["name"] if meta else re.sub(r"\.ldr$", "", main, flags=re.I)
        theme = meta["theme"] if meta else ""
        year = meta["year"] if meta else ""
        page = (f"https://library.ldraw.org/omr/sets/{meta['set_page_id']}" if meta else
                "https://library.ldraw.org/omr")
        k = 0
        for name in order:
            if name.lower().endswith(".dat"):
                continue
            try:
                parts = flatten(name, secs)
            except Exception:
                continue
            n = len(parts)
            if n < 4 or n > 260:
                continue
            descs = [_desc(p[0]) for p in parts]
            if sum(1 for d in descs if d.startswith("Minifig")) > 0.5 * n:
                continue
            try:
                local, size = local_frame(parts)
                tech = techniques(local)
                att = attachment(local)
            except Exception:
                continue
            disp = re.sub(r"\.(ldr|mpd)$", "", name, flags=re.I)
            disp = re.sub(r"^\s*\d{3,6}(-\d)?\s*-\s*", "", disp).strip() or "main"
            if name == "__main__":
                disp = "main"
            is_main = (name == main)
            cat = category(f"{set_name} {disp}", theme)
            cols = Counter(colour_name(c).replace("_", " ") for _, c, _ in parts)
            pl = Counter((lib.part_id(fn), colour_name(c).replace("_", " ")) for fn, c, _ in parts)
            refs.append({
                "id": f"omr-{mid}-{k}", "name": disp, "is_main": is_main, "set": set_num, "set_name": set_name,
                "theme": theme, "year": year, "author": author, "licence": "CC BY 4.0 (LDraw OMR)", "source": page,
                "file": f, "section": name, "parts": n, "unique": len({p[0] for p in parts}),
                "size": [round(float(v), 1) for v in size], "techniques": tech, "category": cat,
                "colours": [c for c, _ in cols.most_common(6)],
                "part_list": [[pid, col, q] for (pid, col), q in pl.most_common(14)],
                "part_words": " ".join(sorted({w for d in descs for w in re.findall(r"[a-z]{4,}", d.lower())}))[:600],
                "attach": att,
                "tilted": round(sum(1 for _, _, M in parts if not _is_quarter(M[:3, :3])) / n, 2),
            })
            k += 1
        if verbose and fi % 50 == 0:
            print(fi, len(files), len(refs), flush=True)
    os.makedirs(REF_DIR, exist_ok=True)
    json.dump(refs, open(INDEX, "w"))
    global _LIB, _BYID
    _LIB, _BYID = refs, {r["id"]: r for r in refs}
    return refs


# ------------------------------------------------------------------ querying
def _load():
    global _LIB, _BYID
    if _LIB is None:
        _LIB = json.load(open(INDEX)) if os.path.exists(INDEX) else []
        _BYID = {r["id"]: r for r in _LIB}
    return _LIB


def get(rid: str) -> dict | None:
    _load()
    return _BYID.get(rid)


SYN = {
    "bird": "wing feather beak talon eagle parrot owl flyer tail", "wing": "wing flap feather",
    "insect": "leg antenna bug bee butterfly spider shell insectoid", "car": "wheel chassis hood bumper car racer",
    "vehicle": "wheel chassis cockpit car truck", "building": "wall window roof door arch facade house",
    "house": "wall window roof door house cottage", "animal": "head leg tail body jaw ear creature",
    "dog": "dog puppy head leg tail animal", "cat": "cat kitten head leg tail", "eye": "eye head face",
    "leg": "leg limb foot paw claw", "tail": "tail", "head": "head face jaw skull", "tree": "tree plant leaves",
    "plane": "plane aeroplane wing jet propeller flyer", "motorcycle": "bike motorcycle wheel fork",
    "dinosaur": "dinosaur rex raptor jaw tail leg", "dragon": "dragon wing jaw tail", "robot": "robot mech arm leg",
    "arm": "arm claw gripper shoulder", "joint": "ball joint hinge clip", "tower": "tower lighthouse wall",
    "giraffe": "neck leg animal safari", "fish": "fish fin tail shark", "boat": "boat ship hull",
    "helicopter": "helicopter rotor skid tail", "flower": "flower plant petal stem", "wheel": "wheel tyre axle",
    "parrot": "parrot bird wing beak", "owl": "owl bird wing eye", "panda": "panda bear head", "tiger": "tiger cat",
    "lighthouse": "lighthouse tower lamp", "truck": "truck cab trailer wheel", "train": "train locomotive wagon",
}


def search(query: str, limit: int = 8) -> list[dict]:
    refs = _load()
    toks = [t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) > 1]
    toks = [t[:-1] if t.endswith("s") and len(t) > 4 else t for t in toks]
    extra = []
    for t in toks:
        extra += SYN.get(t, "").split()
    scored = []
    for r in refs:
        name = r["name"].lower()
        setn = r["set_name"].lower()
        tech = " ".join(r["techniques"]).lower()
        blob = f"{r['theme']} {r['category']} {r['part_words']}".lower()
        s = 0.0
        for t in toks:
            s += 4.0 * (t in name) + 3.0 * (t in setn) + 2.5 * (t in tech) + 0.8 * (t in blob)
        for t in extra:
            s += 1.2 * (t in name) + 0.9 * (t in setn) + 0.6 * (t in tech)
        if s <= 0:
            continue
        if 8 <= r["parts"] <= 90:
            s += 1.0
        s += 0.25 * min(len(r["techniques"]), 6)
        if r["is_main"] and r["parts"] > 150:
            s -= 1.0
        scored.append((s, r))
    scored.sort(key=lambda t: -t[0])
    out, per_set = [], Counter()
    for s, r in scored:
        if per_set[r["file"]] >= 2:
            continue
        per_set[r["file"]] += 1
        out.append(r)
        if len(out) >= limit:
            break
    return out


def summary_line(r: dict) -> str:
    src = f"{r['set_name']}" + (f" ({r['set']}, {r['theme'].split(' > ')[0]} {r['year']})" if r["set"] else "")
    return (f"{r['id']} | {r['name']} - from {src} | {r['parts']} parts, {r['size'][0]:g}x{r['size'][1]:g} studs, "
            f"{r['size'][2]:g} plates tall | {', '.join(r['techniques'][:5]) or 'basic stacking'}")


def load_placements(r: dict):
    text = open(os.path.join(OMR_DIR, r["file"]), encoding="utf-8", errors="replace").read()
    order, secs, heads = parse_mpd(text)
    parts = flatten(r["section"], secs)
    local, size = local_frame(parts)
    return local


def code_lines(r: dict, limit: int = 60) -> list[str]:
    """The assembly as construction-script lines (upright parts as add(); sideways parts described)."""
    from . import catalog
    from .api import _ry
    lib = library()
    out = []
    parts = sorted(load_placements(r), key=lambda p: (round(-p[2][1, 3], 1), round(p[2][2, 3], 1), round(p[2][0, 3], 1)))
    for fn, c, M in parts[:limit]:
        pid = lib.part_id(fn)
        col = colour_name(c).replace("_", " ")
        R, T = M[:3, :3], M[:3, 3]
        done = False
        if _is_quarter(R):
            try:
                info = catalog.part_info(pid)
                for rot in (0, 90, 180, 270):
                    Rr = _ry(rot)
                    if np.allclose(R, Rr, atol=1e-3):
                        xs = [(Rr @ np.array([cx, 0, cz]))[0] for cx in (info["f0"][0], info["f1"][0])
                              for cz in (info["f0"][1], info["f1"][1])]
                        zs = [(Rr @ np.array([cx, 0, cz]))[2] for cx in (info["f0"][0], info["f1"][0])
                              for cz in (info["f0"][1], info["f1"][1])]
                        x = (T[0] + min(xs)) / STUD
                        y = (T[2] + min(zs)) / STUD
                        z = (-T[1] - info["bottom_y"]) / PLATE
                        out.append(f'add("{pid}", {x:g}, {y:g}, {z:g}, "{col}"' + (f", rot={rot})" if rot else ")")
                                   + f"   # {info['desc'][:40]}")
                        done = True
                        break
            except Exception:
                pass
        if not done:
            try:
                from .exemplar import script_line
                line = script_line(fn, c, M)
            except Exception:
                line = None
            if line:
                out.append(line + f"   # {_desc(fn)[:40]}")
                done = True
        if not done:
            up = R @ np.array([0.0, -1.0, 0.0])
            names = {"up": (0, -1, 0), "down": (0, 1, 0), "front": (0, 0, -1), "back": (0, 0, 1), "left": (-1, 0, 0),
                     "right": (1, 0, 0)}
            best = max(names, key=lambda k: float(np.dot(up, names[k])))
            tilt = "" if float(np.dot(up, names[best])) > 0.99 else " (tilted)"
            out.append(f'# sideways/tilted: {pid} {_desc(fn)[:36]} in {col}, its top facing {best}{tilt}, near '
                       f'x={T[0] / STUD:.1f} y={T[2] / STUD:.1f} z={-T[1] / PLATE:.1f}')
    if len(parts) > limit:
        out.append(f"# ... {len(parts) - limit} more parts")
    return out


def detail_text(r: dict, measured: bool) -> str:
    L = [f"{r['id']}: \"{r['name']}\" from LEGO set {r['set']} {r['set_name']} ({r['theme']}, {r['year']}). "
         f"LDraw OMR model by {r['author'] or 'unknown'}, {r['licence']}.",
         f"{r['parts']} parts, {r['unique']} different elements. Techniques: "
         f"{', '.join(r['techniques']) or 'basic stacking'}.",
         "Main parts: " + ", ".join(f"{q}x {pid} ({col})" for pid, col, q in r["part_list"][:12])]
    if measured:
        a = r["attach"]
        L.insert(1, f"Measured size: {r['size'][0]:g} x {r['size'][1]:g} studs, {r['size'][2]:g} plates tall.")
        if a.get("top_studs"):
            L.append(f"Free studs on top (z={a['top_z']:g}) at cells: " +
                     " ".join(f"({x:g},{y:g})" for x, y in a["top_studs"][:24]))
        if a.get("bottom_cells"):
            L.append(f"Anti-studs underneath (z={a['bottom_z']:g}) at cells: " +
                     " ".join(f"({x:g},{y:g})" for x, y in a["bottom_cells"][:24]))
        if a.get("joints"):
            L.append("Joint connectors: " + ", ".join(f"{v} {k}" for k, v in a["joints"].items()))
        L.append(f'To reuse it exactly: stamp("{r["id"]}", x, y, z, rot=0, recolor={{"{r["colours"][0]}": "red"}}) '
                 f"places the whole assembly with its min corner at (x, y) and its underside at z. "
                 f"Its colours: {', '.join(r['colours'])}.")
        L.append("Exact placements in its own grid (adapt freely):")
        try:
            L.extend(code_lines(r))
        except Exception as e:  # noqa
            L.append(f"(placements unavailable: {e})")
    return "\n".join(L)


def to_ldraw(r: dict) -> str:
    out = [f"0 {r['id']}"]
    for fn, c, M in load_placements(r):
        v = [M[0, 3], M[1, 3], M[2, 3]] + [M[i, j] for i in range(3) for j in range(3)]
        out.append("1 %d %s %s" % (c, " ".join(f"{x:.4f}".rstrip("0").rstrip(".") for x in v), fn))
    return "\n".join(out) + "\n"


def preview_bytes(r: dict, renderer=None) -> bytes | None:
    os.makedirs(PREVIEWS, exist_ok=True)
    path = os.path.join(PREVIEWS, r["id"] + ".jpg")
    if os.path.exists(path):
        return open(path, "rb").read()
    if renderer is None:
        return None
    try:
        from .render import contact_sheet
        ims = renderer.views(to_ldraw(r), views=("front-left", "back-right"), size=384)
        sheet = contact_sheet(ims, ["front-left", "back-right"], cols=2)
        sheet.save(path, quality=84)
        return open(path, "rb").read()
    except Exception:
        return None
