"""Compact, attributed technique studies from the trusted local archive only."""

import json
from collections import Counter
from functools import lru_cache

import numpy as np

from .. import catalog, recipes, research
from ..assembly.fit import contacts, key
from ..focus_plan import text
from ..geometry import boxes, expand, sections
from ..render import render
from ..tools import encode_image
from .shapes import SHAPES
from .stock import suggestions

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
    seated = set().union(*used.values())
    for i, part in enumerate(parts):
        indices = Counter()
        for port in studio.profiles.get(part.name).ports:
            at = key(part.xyz + part.rotation @ port.point)
            axis = key(part.rotation @ port.axis)
            idx = indices[port.kind]
            indices[port.kind] += 1
            if port.kind in ("stud", "socket"):
                if at in seated:
                    continue
            # Do not promise unused capacity on a specialized joint already in use.
            elif port.kind in ("pin", "hole", "clip", "bar", "bore") and any(
                abs(np.dot(axis, d)) > 0.999 for dirs in links[i].values() for d in dirs
            ):
                continue
            yield i, port.kind, idx, at, axis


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
        self.credits = {}
        self.example = lru_cache(maxsize=40)(self._example)

    def _example(self, index, path, section):
        s = self.studio
        data = sections(s.load_reference(path))
        if section == next(iter(data)):
            return None
        parts = list(s.profiles.wheels.resolve(expand(data, section)))
        if not 2 <= len(parts) <= 160 or any(p.name not in s.lib.titles for p in parts):
            return None
        feature = self.features[index]
        measured, missed = research._measure(s, parts, feature, self.stock)
        if not any(r["joins"] for r in measured):
            return None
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
        sites = []
        for i, kind, _, point, axis in open_ports(s, parts):
            if parts[i].name[:-4] in self.stock:
                sites.append([parts[i].name[:-4], kind, *point, *axis])
            if len(sites) >= 3:
                break
        source = getattr(s.shelf, "presented", {}).get(path, {}).get("source_url")
        info = {
            "path": path,
            "section": section,
            "set": s.shelf.descriptions[path].split()[0],
            "source": source,
        }
        description = s.shelf.assemblies[f"{path}#{section}"][:150]
        first = next(r for r in measured if r["joins"])
        second = measured[first["joins"][0]]
        connection = [r["part"] for r in (first, second)]
        note = {
            "feature": feature["feature"],
            "technique": description,
            "connectedParts": connection,
            "deltaXYZ": (np.array(second["xyz"]) - first["xyz"]).round(2).tolist(),
            "source": f"{info['set']} / {section}",
            "sizeXYZ": dims,
            "lots": important,
            "openXYZaxis": sites,
            "unverified": len(missed),
            "optionsToTest": alternatives,
        }
        image = encode_image(render(s.lib, parts, yaw=32, pitch=24, width=316, showcase=True, glazing=True))
        return similar, note, image, recipes._credits(s, [info])

    def examples(self, index):
        feature = self.features[index]["feature"]
        seen = set()
        for path, section in self.ranked[feature]:
            try:
                result = self.example(index, path, section)
            except (KeyError, OSError, ValueError):
                continue
            if result is None or result[0] in seen:
                continue
            signature, note, image, credit = result
            seen.add(signature)
            self.credits[path, section] = credit
            yield note, image
            if len(seen) >= 2:
                break

    def details(self, stage, used):
        """Choose one previously unstudied feature for this specialist's two reference crops."""
        return self._cards(_terms(DETAILS[stage]), used, limit=2)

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
                        f"Technique study for {title}. Reference examples only. Adapt the construction idea, never copy the design."
                    ),
                    *cards,
                ]
        return []

    def scale_options(self, envelopes):
        """Test plausible X/Z/H envelopes against actual stocked part bounds."""
        candidates = []
        for feature in self.features:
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
        return [entry[1:] for entry in sorted(candidates, key=lambda r: r[0])[:24]]
