"""Local section search. Separate the component from the style and subject of its parent."""

import json
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from math import log1p

import numpy as np

from . import catalog, research
from .assembly.fit import contacts
from .geometry import boxes, expand, sections
from .part_choices import Identities

# Construction vocabulary, independent of a set, account, or evaluation prompt.
# A transfer is a related mechanism, not permission to change the requested subject.
FAMILIES = (
    "cockpit seat backrest seating interior dashboard backseat seatback",
    "paw foot feet toe talon claw leg ankle",
    "limb leg arm knee elbow joint hip",
    "feather wing plumage fin",
    "beak bill snout jaw muzzle mouth mandible",
    "segment segmented articulated neck spine tail trunk tentacle chain",
    "mast tower pylon pillar truss pier",
    "column colonnade portico facade pilaster pillar archway porch entrance",
    "cap lantern beacon light lamp dome globe lightbox",
    "wheel suspension bogie axle strut undercarriage landing",
    "tyre wheel rim tire",
    "mudguard fender wheelarch",
    "rotor propeller turbine blade sail fan vane hub",
    "window windshield windscreen glazing glass pane",
    "slat grille grill louver vent radiator intake shutter fence",
    "petal blossom bud flower bloom floral lily rose daisy bouquet",
    "boiler barrel cylinder cylindrical drum tank fuselage tube rocket",
    "roof gable ridge eave attic dormer rafter mansard cabin",
    "mount tripod pivot cradle stand hinge turret swivel support turntable",
    "perch branch bough twig",
    "bracket offset studded sideways snot",
    "gear mechanism cog machinery mechanical technic",
    "eye lens headlight lamp",
)
SUBJECTS = (
    "bird eagle owl parrot penguin duck seagull pelican chicken swan toucan kingfisher falcon",
    "animal lion cat dog tiger bear horse elephant rhino mammal wolf mammoth beast",
    "train locomotive railway tram streetcar wagon tender railroad",
    "car coupe racer roadster supercar racing automobile convertible",
    "aircraft jet airplane aeroplane plane helicopter spacecraft",
    "architecture building house cabin cottage hall church castle temple civic",
    "rover truck jeep buggy vehicle offroad tractor",
    "botanical garden flower plant tree lily",
    "robot mech mechanical machine robotic",
    "building bridge viaduct aqueduct span",
    "mill windmill turbine fan wind",
    "reptile dragon dinosaur snake lizard shark crocodile",
)
IGNORE = set("low high detailed red black blue white small large mechanical metal front rear side back top lower upper center left right".split())


# A component's characteristic geometry can also be described without naming it.
PATTERNS = {
    "seat": "seat backrest chair backseat cushion seatback",
    "bill": "beak snout hooked curved",
    "foot": "paw toe claw talon ankle heel",
    "fender": "mudguard fender wheelarch",
    "lantern": "transparent window glass glazed clear gallery railing translucent balcony",
    "neck": "joint articulated hinge ball jointed segment hinged clip",
    "column": "pillar pier column colonnade lintel",
    "mount": "pivot hinged swivel turntable tilted bracket hinge rotating",
    "roof": "sloped gable ridge pitched hinge hinged inclined",
    "wing": "feather wedge layered articulated hinge curved tapered",
    "rotor": "blade hub four axle propeller",
    "boiler": "cylinder round curved cylindrical tank smokebox",
    "grille": "grille grill louvered slat vent",
    "wheel": "suspension axle arm strut pivot tyre",
    "window": "pane window door glass transparent",
    "flower": "petal blossom bud bloom flower",
}


def words(text):
    return research._words(text) | catalog.concepts(text)


def relatives(terms, groups):
    return set().union(*(set(group.split()) for group in groups if terms.intersection(group.split())))


@dataclass(frozen=True)
class Query:
    feature: str
    subject: str = ""
    technique: str = ""
    span: float | None = None  # longest intended dimension in studs


@dataclass
class Hit:
    key: str
    section: str
    description: str
    score: float
    parts: list
    bounds: list
    joins: list
    gaps: dict
    aliases: dict
    rounded: bool

    def summary(self):
        return dict(key=self.key, section=self.section, description=self.description, score=round(self.score, 3),
                    pieces=len(self.parts), bounds_ldu=self.bounds, joined_pairs=sum(map(len, self.joins)) // 2,
                    gaps=self.gaps, aliases=self.aliases, approximate_pose=self.rounded)


def _tokens(text):
    return research._words(text) - {"step", "main", "submodel", "made", "using", "featuring", "piece"}


class Index:
    """Rank the entire shelf cheaply before opening a bounded number of MPDs."""

    def __init__(self, shelf):
        self.titles = {k: _tokens(v) for k, v in shelf.descriptions.items()}
        self.rows = []
        frequency = Counter()
        for path, description in shelf.assemblies.items():
            key, _, section = path.partition("#")
            name = _tokens(section.rsplit(".", 1)[0])
            local = name | _tokens(description)
            frequency.update(local)
            self.rows.append((key, section, name, local, description))
        self.weight = {w: min(7, log1p(len(self.rows) / n)) for w, n in frequency.items()}

    def rank(self, query):
        feature = re.sub(r"\b(?:wheel (?:arch|well)|fender)\b", "mudguard", query.feature.lower())
        target = words(feature) - IGNORE
        subject = words(query.subject) - IGNORE
        # Identify the head of the noun phrase before a location ("handle on a door").
        head = re.split(r"\b(?:on|of|under|over|in|for|with)\b", feature)[0]
        components = set(" ".join(FAMILIES).split())
        nouns = [w.removesuffix("s") for w in re.findall(r"[a-z]+", head) if w.removesuffix("s") in components]
        focus = {nouns[-1]} if nouns else target
        if "landing" in target:
            focus = {"landing"}
        context = relatives(target - focus, SUBJECTS)
        related = relatives(focus, FAMILIES) - focus
        if "side" in feature.split() and not nouns:
            focus = {"side", "wall", "panel"}
            related = {"door", "window", "bay", "sill"}
        patterns = {w for w in PATTERNS if w in focus} or {w for w in PATTERNS if w in related}
        methods = words(query.technique) - IGNORE
        shapes = set(" ".join(PATTERNS[w] for w in patterns).split())
        supporting = ((subject & components) | methods) - focus
        if not context:
            context = relatives(subject, SUBJECTS)
        context -= focus | related
        if not focus:
            return []

        def weight(terms):
            return sum(self.weight.get(t, 1) for t in sorted(terms))

        rows = []
        for key, section, name, local, description in self.rows:
            direct = focus & local
            analogue = related & local
            technique = methods & local
            if not (direct or analogue or technique):
                continue
            parent = self.titles[key] | local
            score = 10 * bool(direct) + 6 * bool(direct & name)
            score += min(10, weight(analogue)) + 4 * bool(analogue & name)
            score += min(12, weight(technique)) + min(14, weight((target - focus) & parent) * 1.6)
            score += min(10, weight(supporting & local)) + min(12, 4 * len(shapes & local))
            score += 10 * bool(context & parent) + 4 * bool(context & local)
            score += 5 * bool((focus | related) & _tokens(description.split(" with ")[0][:42]))
            score += 4 * bool((focus | related) & _tokens(section.split(" - ")[-1]))
            if not direct and not analogue:
                score -= 6
            if context and not context & parent and direct and not (shapes & local or technique):
                score -= 6
            if not (direct or technique or (analogue & name) or (shapes & local) or (context & parent)):
                continue
            if "minifig" in local or "minifigure" in local:
                score -= 10
            if score >= 5:
                rows.append((-score, key, section, description))
        return sorted(rows)


def geometry_score(library, query, parts, bounds):
    """Reward evidence in the actual pieces, including patterns absent from the set title."""
    labels = Counter()
    for part in parts:
        labels.update(_tokens(library.titles[part.name]))
    target = words(query.feature)
    score = min(7, sum(min(3, labels[t]) for t in words(query.technique)))
    width, height, depth = bounds[1] - bounds[0]
    angles = {tuple(p.rotation.round(2).flat) for p in parts}
    if target & {"tower", "pillar", "mast", "column", "pier"}:
        score += 9 if height >= max(width, depth) else -6
    if target & {"wheel", "mudguard", "suspension", "landing"}:
        score += 10 if labels["tyre"] or labels["wheel"] else -6
    if target & {"window", "side", "facade", "wall", "lantern"}:
        score += min(12, sum(labels[t] for t in ("window", "glass", "panel", "door")) * 2)
    if target & {"wing", "feather", "blade", "petal", "flower", "lily", "fin"}:
        score += min(7, len(angles)) + min(5, labels["slope"] + labels["wing"])
    if target & {"neck", "tail", "trunk", "arm", "leg", "foot", "feet", "mount", "joint"}:
        score += min(9, sum(labels[t] for t in ("hinge", "clip", "handle", "ball", "socket")) * 2)
    if target & {"arch", "roof", "gable", "cabin", "boiler", "cylinder", "tube"}:
        score += min(9, labels["slope"] + labels["round"] + labels["arch"])
    return score


class Search:
    """Per-job cache. Only trusted shelf entries, never raw model-provided paths."""

    def __init__(self, studio):
        self.studio = studio
        self.index = Index(studio.shelf)
        self.stock = json.loads(studio.ws.read("refs/stock.json"))
        self.ids = Identities(studio.lib, self.stock)
        self._groups = lru_cache(maxsize=12)(lambda key: sections(studio.shelf.read(key)))
        self.rejected = Counter()

    def measure(self, key, section, description, score, query):
        profiles = self.studio.profiles
        source = expand(self._groups(key), section)
        if not 3 <= len(source) <= 1600:
            raise ValueError("size")
        physical = list(profiles.wheels.resolve(source))
        parts = [self.ids.resolve(p) for p in physical]
        aliases = {p.name: q.name for p, q in zip(physical, parts) if p.name != q.name}
        gaps = Counter(f"{p.name}/{p.color}" for p in parts
                       if p.color not in self.stock.get(p.name[:-4], ()))
        if any(p.name not in self.studio.lib.titles for p in parts):
            raise ValueError("missing mesh")
        # Archive angles are often rounded to three decimals. Keep those poses for
        # visual study only. Never project a donor rotation onto an approved model.
        matrices = np.array([p.rotation for p in parts])
        error = np.max(np.abs(matrices.transpose(0, 2, 1) @ matrices - np.eye(3)))
        if error > 0.002 or np.any(np.linalg.det(matrices) <= 0):
            raise ValueError("transform")
        rounded = bool(error > 1e-5)
        lower, upper = boxes(self.studio.lib, parts).transpose(1, 0, 2)
        bounds = np.array([lower.min(axis=0), upper.max(axis=0)])
        span = float((bounds[1] - bounds[0]).max()) / 20
        joins = contacts(parts, profiles)
        connected = sum(bool(row) for row in joins)
        if not connected:
            raise ValueError("no joints")
        score += 6 * connected / len(parts) + 6 * (1 - sum(gaps.values()) / len(parts))
        score += min(6, len(parts) / 2) - min(6, max(0, len(parts) - 100) / 50)
        score += geometry_score(self.studio.lib, query, parts, bounds)
        if query.span:
            score -= min(18, 6 * abs(np.log2(max(span, 0.01) / query.span)))
        return Hit(key, section, description, float(score), parts, bounds.round(3).tolist(), joins, dict(gaps), aliases, rounded)

    def find(self, query, limit=5):
        self.rejected.clear()
        candidates = []
        for negative, key, section, description in self.index.rank(query)[:50]:
            try:
                hit = self.measure(key, section, description, -negative, query)
            except (ValueError, OSError, KeyError) as exc:
                self.rejected[str(exc)[:100]] += 1
                continue
            candidates.append(hit)
            if len(candidates) >= 16:
                break
        families = []
        results = []
        for hit in sorted(candidates, key=lambda h: -h.score):
            inventory = Counter(p.name for p in hit.parts)
            if any((inventory & other).total() >= 0.85 * max(inventory.total(), other.total())
                   for other in families):
                self.rejected["near duplicate"] += 1
                continue
            results.append(hit)
            families.append(inventory)
            if len(results) == limit:
                break
        return results
