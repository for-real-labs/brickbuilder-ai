"""LDraw parts library access: file resolution, parsing, and triangle meshes with correct winding (BFC)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

import numpy as np

from . import LDRAW_DIR


def norm_name(name: str) -> str:
    return name.strip().lower().replace("\\", "/")


@dataclass
class Ref:
    color: int
    R: np.ndarray  # 3x3 (may include scale / mirroring)
    T: np.ndarray  # 3
    child: str
    invert: bool   # BFC INVERTNEXT applied


@dataclass
class Parsed:
    name: str
    desc: str = ""
    category: str = ""
    keywords: list = field(default_factory=list)
    org: str = ""              # Part / Subpart / Primitive / Shortcut / ...
    refs: list = field(default_factory=list)
    tris: np.ndarray = None    # (n,3,3) float32
    tri_colors: np.ndarray = None  # (n,) int32
    edges: np.ndarray = None   # (m,2,3)
    moved_to: str | None = None


class LDrawLibrary:
    def __init__(self, root: str = LDRAW_DIR):
        self.root = root
        self.index: dict[str, str] = {}
        for sub, prefix in (("parts", ""), ("parts/s", "s/"), ("p", ""), ("p/48", "48/"), ("p/8", "8/")):
            d = os.path.join(root, sub)
            if not os.path.isdir(d):
                continue
            for fn in os.listdir(d):
                if fn.lower().endswith(".dat"):
                    self.index.setdefault(prefix + fn.lower(), os.path.join(d, fn))
        self._parsed: dict[str, Parsed] = {}
        self._mesh: dict[str, tuple] = {}
        self._extra: dict[str, str] = {}   # in-memory files (embedded MPD sections)

    # ---------------------------------------------------------------- files
    def has(self, name: str) -> bool:
        n = norm_name(name)
        if n in self.index or n in self._extra:
            return True
        return (n + ".dat") in self.index

    def fname(self, name: str) -> str:
        n = norm_name(name)
        if n in self.index or n in self._extra or n.endswith(".dat") or n.endswith(".ldr"):
            return n
        return n + ".dat"

    def path(self, name: str) -> str | None:
        return self.index.get(self.fname(name))

    def text(self, name: str) -> str:
        n = self.fname(name)
        if n in self._extra:
            return self._extra[n]
        p = self.index.get(n)
        if p is None:
            raise KeyError(f"LDraw file not found: {name}")
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            return f.read()

    def part_id(self, name: str) -> str:
        """'3001.dat' -> '3001'"""
        n = norm_name(name)
        return n[:-4] if n.endswith(".dat") else n

    # ---------------------------------------------------------------- parse
    def parse(self, name: str) -> Parsed:
        n = norm_name(name)
        if not n.endswith(".dat") and not n.endswith(".ldr"):
            n += ".dat"
        if n in self._parsed:
            return self._parsed[n]
        txt = self.text(n)
        p = Parsed(name=n)
        tris, cols, edges = [], [], []
        ccw = True
        invert_next = False
        first = True
        for raw in txt.splitlines():
            line = raw.strip()
            if not line:
                continue
            c0 = line[0]
            if c0 == "0":
                body = line[1:].strip()
                if first:
                    p.desc = body
                    first = False
                    m = re.match(r"~Moved to (\S+)", body)
                    if m:
                        p.moved_to = m.group(1).lower()
                    continue
                if body.startswith("!LDRAW_ORG"):
                    parts = body.split()
                    p.org = parts[1] if len(parts) > 1 else ""
                elif body.startswith("!CATEGORY"):
                    p.category = body[len("!CATEGORY"):].strip()
                elif body.startswith("!KEYWORDS"):
                    p.keywords += [k.strip() for k in body[len("!KEYWORDS"):].split(",") if k.strip()]
                elif body.startswith("BFC"):
                    toks = body.split()[1:]
                    if "CW" in toks:
                        ccw = False
                    if "CCW" in toks:
                        ccw = True
                    if "INVERTNEXT" in toks:
                        invert_next = True
                continue
            first = False
            if c0 == "1":
                parts = line.split(None, 14)
                if len(parts) < 15:
                    continue
                try:
                    color = int(parts[1])
                except ValueError:
                    color = _parse_color(parts[1])
                v = [float(x) for x in parts[2:14]]
                T = np.array(v[0:3], dtype=np.float64)
                R = np.array(v[3:12], dtype=np.float64).reshape(3, 3)
                p.refs.append(Ref(color, R, T, norm_name(parts[14]), invert_next))
                invert_next = False
            elif c0 == "3":
                parts = line.split()
                if len(parts) < 11:
                    continue
                v = np.array([float(x) for x in parts[2:11]], dtype=np.float32).reshape(3, 3)
                if not ccw:
                    v = v[::-1]
                tris.append(v)
                cols.append(_color_of(parts[1]))
            elif c0 == "4":
                parts = line.split()
                if len(parts) < 14:
                    continue
                v = np.array([float(x) for x in parts[2:14]], dtype=np.float32).reshape(4, 3)
                if not ccw:
                    v = v[::-1]
                tris.append(v[[0, 1, 2]])
                tris.append(v[[0, 2, 3]])
                c = _color_of(parts[1])
                cols += [c, c]
            elif c0 == "2":
                parts = line.split()
                if len(parts) >= 8:
                    edges.append(np.array([float(x) for x in parts[2:8]], dtype=np.float32).reshape(2, 3))
        p.tris = np.array(tris, dtype=np.float32).reshape(-1, 3, 3)
        p.tri_colors = np.array(cols, dtype=np.int32)
        p.edges = np.array(edges, dtype=np.float32).reshape(-1, 2, 3)
        if not p.category and p.desc:
            w = p.desc.lstrip("~_=").split()
            p.category = w[0] if w else ""
        self._parsed[n] = p
        return p

    # ---------------------------------------------------------------- mesh
    def mesh(self, name: str):
        """Flattened triangles of a file in its own coordinates: (tris (n,3,3) float32, colors (n,) int32).
        Colour 16 means 'inherit'. Triangles are wound counter-clockwise seen from outside when the part is BFC-certified."""
        n = norm_name(name)
        if not n.endswith(".dat") and not n.endswith(".ldr"):
            n += ".dat"
        if n in self._mesh:
            return self._mesh[n]
        p = self.parse(n)
        tri_list = [p.tris]
        col_list = [p.tri_colors]
        for r in p.refs:
            if not self.has(r.child):
                continue
            ct, cc = self.mesh(r.child)
            if len(ct) == 0:
                continue
            t = ct @ r.R.T.astype(np.float32) + r.T.astype(np.float32)
            flip = (np.linalg.det(r.R) < 0) != r.invert
            if flip:
                t = t[:, ::-1, :]
            c = cc.copy()
            if r.color != 16:
                c[c == 16] = r.color
            tri_list.append(t.astype(np.float32))
            col_list.append(c)
        tris = np.concatenate(tri_list, axis=0) if tri_list else np.zeros((0, 3, 3), np.float32)
        cols = np.concatenate(col_list, axis=0) if col_list else np.zeros((0,), np.int32)
        self._mesh[n] = (tris, cols)
        return self._mesh[n]

    def bbox(self, name: str):
        t, _ = self.mesh(name)
        if len(t) == 0:
            return np.zeros(3), np.zeros(3)
        return t.reshape(-1, 3).min(axis=0), t.reshape(-1, 3).max(axis=0)

    def canonical(self, name: str) -> str:
        """Follow '~Moved to' aliases to the current file name."""
        n = norm_name(name)
        if not n.endswith(".dat"):
            n += ".dat"
        seen = set()
        while n in self.index and n not in seen:
            seen.add(n)
            p = self.parse(n)
            if p.moved_to:
                n = p.moved_to + ".dat"
            else:
                break
        return n

    def closure(self, names) -> list[str]:
        """All library files reachable from the given files (for packing a self-contained model)."""
        out, stack = [], [norm_name(n) for n in names]
        seen = set()
        while stack:
            n = stack.pop()
            if n in seen or not self.has(n):
                continue
            seen.add(n)
            out.append(n)
            for r in self.parse(n).refs:
                stack.append(r.child)
        return out


def _parse_color(tok: str) -> int:
    if tok.lower().startswith("0x2"):
        return 0x2000000 + int(tok[3:], 16)
    try:
        return int(tok)
    except ValueError:
        return 16


def _color_of(tok: str) -> int:
    try:
        return int(tok)
    except ValueError:
        return _parse_color(tok)


# ------------------------------------------------------------------ colours
@dataclass
class Colour:
    code: int
    name: str
    value: str
    edge: str
    alpha: int = 255
    finish: str = "solid"


_COLOURS: dict[int, Colour] | None = None
_BY_NAME: dict[str, Colour] | None = None


def _norm_colour_name(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("gray", "grey"))


def colours() -> dict[int, Colour]:
    global _COLOURS, _BY_NAME
    if _COLOURS is None:
        _COLOURS, _BY_NAME = {}, {}
        path = os.path.join(LDRAW_DIR, "LDConfig.ldr")
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if not line.startswith("0 !COLOUR"):
                    continue
                toks = line.split()
                name = toks[2]
                d = {}
                i = 3
                finish = "solid"
                while i < len(toks):
                    t = toks[i]
                    if t in ("CODE", "VALUE", "EDGE", "ALPHA", "LUMINANCE") and i + 1 < len(toks):
                        d[t] = toks[i + 1]
                        i += 2
                    else:
                        if t in ("CHROME", "PEARLESCENT", "RUBBER", "MATTE_METALLIC", "METAL", "MATERIAL"):
                            finish = t.lower()
                        i += 1
                alpha = int(d.get("ALPHA", 255))
                if alpha < 255 and finish == "solid":
                    finish = "transparent"
                c = Colour(int(d["CODE"]), name, d.get("VALUE", "#808080"), d.get("EDGE", "#333333"), alpha, finish)
                _COLOURS[c.code] = c
                _BY_NAME[_norm_colour_name(name)] = c
    return _COLOURS


ALIASES = {
    "lightgrey": "lightbluishgrey", "lightgray": "lightbluishgrey", "grey": "lightbluishgrey",
    "darkgrey": "darkbluishgrey", "darkgray": "darkbluishgrey", "lbg": "lightbluishgrey", "dbg": "darkbluishgrey",
    "brown": "reddishbrown", "transclear": "transclear", "clear": "transclear", "transblue": "transdarkblue",
    "gold": "pearlgold", "silver": "flatsilver", "pink": "brightpink", "purple": "darkpurple",
    "lightblue": "brightlightblue", "beige": "tan", "cream": "tan", "nougat": "nougat", "skin": "nougat",
    "azure": "mediumazure", "teal": "darkturquoise", "turquoise": "darkturquoise", "chrome": "chromesilver",
    "lightorange": "brightlightorange", "lightyellow": "brightlightyellow", "darkyellow": "darktan",
    "olive": "olivegreen", "limegreen": "lime", "sand": "tan", "transred": "transred", "transyellow": "transyellow",
    "transgreen": "transgreen", "transorange": "transorange", "translightblue": "translightblue",
    "glass": "transclear", "windowblue": "translightblue", "maroon": "darkred", "navy": "darkblue",
    "magenta": "magenta", "violet": "mediumlavender", "lavender": "lavender", "ivory": "white",
}


def colour_code(c) -> int:
    """Accepts an LDraw colour code or a colour name ('red', 'Dark_Bluish_Gray', 'dark bluish grey')."""
    cols = colours()
    if isinstance(c, (int, np.integer)):
        if int(c) in cols:
            return int(c)
        raise ValueError(f"unknown colour code {c}")
    s = str(c).strip()
    if re.fullmatch(r"-?\d+", s):
        return colour_code(int(s))
    key = _norm_colour_name(s)
    key = ALIASES.get(key, key)
    if key in _BY_NAME:
        return _BY_NAME[key].code
    # tolerant: try with 'bright'/'medium' dropped or partial unique match
    cands = [v for k, v in _BY_NAME.items() if k.endswith(key) or key.endswith(k)]
    if len(cands) == 1:
        return cands[0].code
    import difflib
    close = difflib.get_close_matches(key, list(_BY_NAME), n=4, cutoff=0.6)
    raise ValueError(f"unknown colour '{c}'. Close names: {[_BY_NAME[k].name for k in close]}")


def colour_name(code: int) -> str:
    c = colours().get(int(code))
    return c.name if c else str(code)


_LIB: LDrawLibrary | None = None


def library() -> LDrawLibrary:
    global _LIB
    if _LIB is None:
        _LIB = LDrawLibrary()
    return _LIB
