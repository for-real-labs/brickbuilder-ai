"""Compact, attributed technique studies from the trusted local archive only."""

import json
import re
from collections import Counter
from functools import lru_cache
from itertools import zip_longest
from math import ceil, dist

import numpy as np
from PIL import Image

from .. import catalog, recipes, research
from ..assembly import inspect, modules
from ..assembly.fit import TOL, DualResolutionBodies, contacts, key
from ..focus_plan import text
from ..geometry import Piece, boxes, expand, sections
from ..render import render
from ..tools import encode_image
from . import connections
from .shapes import SHAPES
from .stock import suggestions

PAIR_KEY = (
    "Left: reference. Right: isolated pairLDU, A at origin, identity. B offset and row-major rotation, "
    "fit is a verified static connection only. pullB to remove B alone. "
    "Open candidates [A/B,kind,index,XYZ,axis or span] in A frame. "
    "Check stock and clearance again."
)
PAIR_TOOL = (
    "Only listed mount keys. Front-left bottom, quarter-turn yaw. Leave WDH clear. "
    "Support studXZ and preferably braceXZ relative to corner before rotation. Defaults to shown A,B colors."
)
SCULPT_KEY = PAIR_KEY + " f.pair(key,x,z,h,a=0,colors=None) on painted support. " + PAIR_TOOL
MOUNTS = "refs/pair-mounts.json"


def used_mounts(studio, code):
    """Retain the compact footprints of previously used recipes through isolated edits."""
    if "f.pair" not in code:
        return []
    keys = re.findall(r"\bf\.pair\(\s*(\d+)\b", code)
    recipes = json.loads(studio.ws.references.get(MOUNTS, "{}"))
    rows = []
    for number in dict.fromkeys(keys):
        if recipe := recipes.get(number):
            rows.append({**recipe["mount"], "defaults": [p[:2] for p in recipe["parts"]]})
    if not rows:
        return []
    return [text("f.pair(key,x,z,h,a=0,colors=None). " + PAIR_TOOL + " " + json.dumps(rows, separators=(",", ":")))]


def _card_image(lib, parts, isolated):
    """Use one image block. The section and the extracted joint have independent scales."""
    left = render(lib, parts, yaw=32, pitch=24, width=260, showcase=True, glazing=True)
    right = render(lib, isolated, yaw=32, pitch=24, width=160, showcase=True, glazing=True)
    height = max(left.height, right.height)
    image = Image.new("RGB", (left.width + right.width + 4, height), (243, 244, 247))
    image.paste(left, (0, (height - left.height) // 2))
    image.paste(right, (left.width + 4, (height - right.height) // 2))
    image.paste((200, 205, 215), (left.width + 1, 0, left.width + 3, height))
    return encode_image(image)


DETAILS = {
    "surfaces": "curved slopes glass windscreen body panel arch shell cladding smooth roof",
    "contour": "tapered wedge raised lower edge joints hinge wing outline taper fin",
    "finish": "inside mechanical detail gear wheel coupling engine lever controls interior mount",
    "pattern": "round tile grille badge headlight eye face markings decoration accents trim",
}


def _terms(phrase):
    return research._words(phrase) | catalog.concepts(phrase)


def open_ports(studio, parts):
    used = {}
    links = contacts(parts, studio.profiles, used)
    seated = [[] for _ in parts]
    for (a, b), points in used.items():
        seated[a].extend(points)
        seated[b].extend(points)
    for i, part in enumerate(parts):
        indices = Counter()
        for port in studio.profiles.get(part.name).ports:
            at = key(part.xyz + part.rotation @ port.point)
            axis = key(part.rotation @ port.axis)
            idx = indices[port.kind]
            indices[port.kind] += 1
            if port.kind in ("stud", "socket"):
                if any(dist(at, site) < TOL for site in seated[i]):
                    continue
            # Do not promise unused capacity on a specialized joint already in use.
            elif port.kind in ("pin", "hole", "clip", "bar", "bore") and any(
                abs(np.dot(axis, d)) > 0.999 for dirs in links[i].values() for d in dirs
            ):
                continue
            yield i, port.kind, idx, at, axis


def _numbers(values):
    return [int(x) if x == int(x) else float(x) for x in np.round(values, 6).flat]


def _valid_pose(r):
    return np.allclose(r.T @ r, np.eye(3), atol=1e-5, rtol=0) and np.linalg.det(r) > 0


def _sites(studio, parts, owners):
    """Sample the pair's ports in A's frame, omitting seats used in the source assembly."""
    origin = parts[owners[0]]
    examples = {}
    for i, kind, index, point, axis in open_ports(studio, parts):
        if i not in owners:
            continue
        at = _numbers(origin.rotation.T @ (point - origin.xyz))
        span = _numbers(origin.rotation.T @ axis)
        label = "A" if i == owners[0] else "B"
        examples.setdefault((label, kind, tuple(span)), [label, kind, index, *at, *span])
        if len(examples) == 3:
            break
    return list(examples.values())


def _isolated(joint):
    a, b = joint["ids"]
    ca, cb = joint["colors"]
    return [
        Piece(a + ".dat", ca, np.zeros(3), np.eye(3)),
        Piece(
            b + ".dat",
            cb,
            np.array(joint["Bxyz"], float),
            np.array(joint["Brot"], float).reshape(3, 3),
        ),
    ]


def _preferred_pairs(measured, parts, *, goal=None):
    """Prioritize actual joint hardware without spending every probe on one fit."""
    indices = [(i, j) for i, row in enumerate(measured) for j in row["joins"] if i < j]
    if goal:
        indices = [
            (i, j) for i, j in indices
            if goal.matches(measured[i]["contacts"].get(j, ()), (measured[i]["name"], measured[j]["name"]))
        ]
    query = research._technique_terms(parts) - research.BASIC_PART_TERMS
    if not query:
        return indices[:6]
    matches = [query & research._technique_terms(row["name"]) for row in measured]

    def coverage(ij):
        i, j = ij
        return len(matches[i] | matches[j]), bool(matches[i]) + bool(matches[j])

    best = sorted(indices, key=coverage, reverse=True)[:3]
    return list(dict.fromkeys([*best, *indices[:6]]))[:6]


def _coupling(studio, parts, measured, request="", *, goal=None):
    for i, j in _preferred_pairs(measured, request, goal=goal):
        left, right = measured[i], measured[j]
        first, second = left["sourceIndex"], right["sourceIndex"]
        a, b = parts[first], parts[second]
        if not _valid_pose(a.rotation) or not _valid_pose(b.rotation):
            continue
        joint = {
            "ids": [left["part"], right["part"]],
            "colors": [left["color"], right["color"]],
            "Bxyz": _numbers(a.rotation.T @ (b.xyz - a.xyz)),
            "Brot": _numbers(a.rotation.T @ b.rotation),
        }
        # Recheck the rounded values the builder will actually see.
        pair = _isolated(joint)
        if not _valid_pose(pair[1].rotation):
            continue
        if studio.validate_parts:
            try:
                studio.validate_parts(pair)
            except ValueError:
                continue
        studs = {}
        kinds = {}
        directions = contacts(pair, studio.profiles, studs, joint_kinds=kinds)[1].get(0)
        joint["fit"] = sorted(kinds.get((0, 1), ()))
        if goal and not goal.matches(joint["fit"], (left["name"], right["name"])):
            continue
        if (0, 1) in studs:
            joint["studXYZ"] = _numbers(min(studs[0, 1]))
        if not directions:
            continue
        bodies = DualResolutionBodies(pair, studio.profiles)
        if bodies.hit(1, 0) or any(not len(studio.profiles.get(p.name).samples) for p in pair):
            continue
        for pull in sorted(directions):
            if not bodies.hit(1, 0, pull):
                return {
                    **joint,
                    "rows": (i, j),
                    "pullB": _numbers(pull),
                    "open": _sites(studio, parts, (first, second)),
                }
    return None


def _local_grip(parts, measured, pair):
    """Show the two owners and up to six pieces with measured direct contact."""
    i, j = pair
    neighbors = set(measured[i]["contacts"]) | set(measured[j]["contacts"])
    nearby = sorted(neighbors - {i, j})[:6]
    return [parts[measured[k]["sourceIndex"]] for k in (i, j, *nearby)]


def _fits(studio, pair, *seats):
    # The probe plates never enter the recipe or consume customer inventory.
    probes = [Piece("3024.dat", pair[0].color, at, np.eye(3)) for at in seats]
    trial = [*probes, *pair]
    try:
        return bool(
            inspect(studio.profiles, trial, dual=True).instructions
            and modules._mount(studio.profiles, trial, len(probes)) == (0, -1, 0)
        )
    except ValueError:
        return False


def _brace(studio, pair, seat, seats):
    """Probe the furthest compatible second grip on the same stud lattice."""
    for other in sorted(seats, key=lambda v: -dist(v, seat))[:3]:
        delta = other - seat
        dx, dz = (round(delta[i] / 20) for i in (0, 2))
        offset = np.array([dx * 20, 0, dz * 20])
        if (dx or dz) and dist(delta, offset) < 0.025 and _fits(studio, pair, seat, seat + offset):
            return dx, dz
    return None


def _mount(studio, pair, number):
    """Probe a level underside on a real plate, then measure the grid around the seat."""
    if "3024.dat" not in studio.lib.titles:
        return None
    limits = boxes(studio.lib, pair)
    lo, hi = limits[:, 0].min(0), limits[:, 1].max(0)
    seats = [
        np.array(at)
        for _, kind, _, at, axis in open_ports(studio, pair)
        if kind == "socket" and axis == (0, 1, 0) and abs(at[1] - hi[1]) <= 0.025
    ]
    ordered = sorted(seats, key=lambda v: np.linalg.norm(v - (hi + lo) / 2))
    for seat in ordered[:3]:
        if not _fits(studio, pair, seat):
            continue
        x, z = [max(0, ceil((seat[i] - lo[i] - 10.025) / 20)) for i in (0, 2)]
        w, d = [max(1, ceil((hi[i] - seat[i] + 9.975) / 20)) for i in (0, 2)]
        height = ceil((seat[1] - lo[1] - 0.025) / 8)
        mount = {"key": number, "WDH": [x + w, z + d, height], "studXZ": [x, z]}
        if brace := _brace(studio, pair, seat, ordered):
            mount["braceXZ"] = [x + brace[0], z + brace[1]]
        return {
            "mount": mount,
            "parts": [[p.name[:-4], p.color, _numbers(p.xyz - seat), _numbers(p.rotation)] for p in pair],
        }
    return None


class Studies:
    def __init__(self, studio, features):
        self.studio = studio
        self.features = features
        self.stock = json.loads(studio.ws.read("refs/stock.json"))
        self.ranked = {f["feature"]: [] for f in features}
        if studio.shelf:
            for feature, path, section in research.select(
                studio.shelf, features, per_feature=5, require_technique=True
            ):
                self.ranked[feature["feature"]].append((path, section))
        self.links = connections.alternatives(studio, self.stock, features)
        self.presented = {}
        self.credits = {}
        self.mounts = {}
        self.previews = {}
        self.example = lru_cache(maxsize=40)(self._example)

    def _example(self, index, path, section):
        s = self.studio
        # Cache the derived card. A source loaded only to measure this
        # section should not consume a guest file slot or enter its sandbox.
        existing = path in s.ws.references
        try:
            return self._card(index, path, section, sections(s.load_reference(path)))
        finally:
            if not existing:
                s.ws.references.pop(path, None)

    def _card(self, index, path, section, data):
        s = self.studio
        if section == next(iter(data)):
            return None
        parts = list(s.profiles.wheels.resolve(expand(data, section)))
        if not 2 <= len(parts) <= 160 or any(p.name not in s.lib.titles for p in parts):
            return None
        feature = self.features[index]
        measured, missed = research._measure(s, parts, feature, self.stock, indexed=True)
        pair = _coupling(s, parts, measured, feature["parts"], goal=connections.request(feature))
        if not pair:
            return None
        direct = self.ranked[feature["feature"]]
        rows = pair.pop("rows")
        if (path, section) in direct:
            rank = direct.index((path, section))
            description = s.shelf.assemblies[f"{path}#{section}"][:150]
        else:
            rank = 5 + self.links[index].index((path, section))
            parts = _local_grip(parts, measured, rows)
            # The crop contains only measured rows. Only the pair has been fit-tested.
            missed = parts[2:]
            labels = " + ".join(measured[k]["name"][:46] for k in rows)
            description = "Alternative static fit. Local contacts only. " + labels
        lo, hi = boxes(s.lib, parts).transpose(1, 0, 2)
        dims = (hi.max(0) - lo.min(0)).round(1).tolist()
        lots = Counter((p.name[:-4], p.color) for p in parts)
        similar = tuple(sorted(lots))
        important = [f"{pid}/{color}x{n}" for (pid, color), n in lots.most_common(5)]
        alternatives = []
        for pid, color in lots:
            if color in self.stock.get(pid, ()):
                continue
            if pid in self.stock:
                alternatives.append((pid, self.stock[pid][:3]))
            else:
                matches = suggestions(s, s.lib.titles[pid + ".dat"], limit=2)
                alternatives.append((pid, list(matches)))
            if len(alternatives) >= 2:
                break
        source = getattr(s.shelf, "presented", {}).get(path, {}).get("source_url")
        info = {
            "path": path,
            "section": section,
            "set": s.shelf.descriptions[path].split()[0],
            "source": source,
        }
        note = {
            "feature": feature["feature"],
            "technique": description,
            "pairLDU": pair,
            "source": f"{info['set']} / {section}",
            "sizeXYZ": dims,
            "lots": important,
            "unverified": len(missed),
            "optionsToTest": alternatives,
        }
        isolated = _isolated(pair)
        image = _card_image(s.lib, parts, isolated)
        recipe = _mount(s, isolated, (rank + 1) * 10 + index)
        if recipe:
            note["mount"] = recipe["mount"]
        return similar, note, image, recipes._credits(s, [info]), recipe

    def _choices(self, index):
        """Select two distinct examples. Prefer usable mounts with matching hardware."""
        feature = self.features[index]
        request = research._technique_terms(feature["parts"]) - research.BASIC_PART_TERMS
        goal = connections.request(feature)
        seen, choices = set(), []
        remaining = 2
        direct = self.ranked[feature["feature"]]
        fallback = self.links.get(index, ())
        for path, section in dict.fromkeys([*direct, *fallback]):
            if (path, section) not in direct and self.presented.get((path, section), index) != index:
                continue
            try:
                result = self.example(index, path, section)
            except (KeyError, OSError, ValueError):
                continue
            if result is None or result[0] in seen:
                continue
            signature, note, image, credit, recipe = result
            seen.add(signature)
            names = (self.studio.lib.titles[pid + ".dat"] for pid in note["pairLDU"]["ids"])
            if goal:
                match = goal.fits[0] in note["pairLDU"]["fit"]
            else:
                match = any(request & research._technique_terms(name) for name in names)
            score = int(match) + int(recipe is not None)
            # A perfect first choice needs no second render for a single-card prompt.
            card = path, section, note, image, credit, recipe
            if score == 2:
                remaining -= 1
                yield card
            else:
                choices.append((score, card))
            # Probe one extra example only if neither of the first two scored both points.
            if len(seen) >= 2 and (remaining < 2 or len(seen) == 3):
                break
        for _, card in sorted(choices, key=lambda pair: pair[0], reverse=True)[:remaining]:
            yield card

    def examples(self, index):
        for path, section, note, image, credit, recipe in self._choices(index):
            if recipe:
                self.mounts[str(recipe["mount"]["key"])] = recipe
                self.studio.ws.references[MOUNTS] = json.dumps(self.mounts, separators=(",", ":"))
            self.presented[path, section] = index
            self.credits[path, section] = credit
            yield note, image

    def details(self, stage, used, issue=""):
        """Choose one previously unstudied feature for this specialist's two reference crops."""
        return self._cards(_terms(issue or DETAILS[stage]), used, limit=2)

    def repair(self, defect, used):
        """A single fresh local example for a specific visual defect, at most twice."""
        if len(used) >= 2:
            return []
        generic = {
            "detail",
            "row",
            "build",
            "piece",
            "part",
            "make",
            "better",
            "use",
            "front",
            "side",
            "back",
            "top",
            "rear",
            "shape",
            "color",
            "replace",
            "need",
            "give",
            "more",
            "real",
        }
        return self._cards(_terms(defect) - generic, used, limit=1)

    def _cards(self, target, used, *, limit):
        def rank(index):
            feature = self.features[index]
            return (
                2 * len(target & _terms(feature["feature"])) + len(target & _terms(feature["parts"])),
                -index,
            )

        options = [i for i in range(len(self.features)) if i not in used and rank(i)[0]]
        for index in sorted(options, key=rank, reverse=True)[:2]:
            used.add(index)
            cards = []
            for note, image in self.examples(index):
                cards.extend((text(json.dumps(note, separators=(",", ":"))), image))
                if len(cards) == 2 * limit:
                    break
            if cards:
                title = self.features[index]["feature"]
                return [
                    text(
                        f"Technique study for {title}. Adapt the technique, never copy the design. {SCULPT_KEY}"
                    ),
                    *cards,
                ]
        return []

    def scale_options(self, envelopes):
        """Test plausible X/Z/H envelopes against actual stocked part bounds."""
        families = []
        for feature in self.features:
            candidates = []
            names = suggestions(self.studio, feature["parts"], limit=5)
            for name in names:
                pid = name[:-4]
                try:
                    lo, hi = self.studio.lib.bounds(name)
                except (ValueError, KeyError):
                    continue
                w, h, d = (hi - lo) / [20, 8, 20]
                fits = [
                    i
                    for i, (x, z, y) in enumerate(envelopes)
                    if min(w, d) <= min(x, z) and max(w, d) <= max(x, z) and h <= y
                ]
                if fits:
                    candidates.append(
                        (
                            pid not in SHAPES,
                            pid,
                            self.studio.lib.titles[name][:48],
                            np.round([w, d, h], 2).tolist(),
                            fits,
                            self.stock[pid][:6],
                        )
                    )
            families.append(sorted(candidates, key=lambda row: row[0]))
        # The planner sees only the leading nine. Let each feature contribute
        # one fitting example before offering more widths of the same part.
        options = {}
        for batch in zip_longest(*families):
            for entry in batch:
                if entry:
                    options.setdefault(entry[1], entry[1:])
        return list(options.values())[:24]
