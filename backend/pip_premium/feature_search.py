"""Local section search. Separate the component from the style and subject of its parent."""

import json
import re
from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
from math import log1p

import numpy as np

from . import catalog, openings, research, section_parts
from .assembly.fit import contacts
from .geometry import boxes, expand, sections
from .part_choices import Identities

# Construction vocabulary, independent of a set, account, or evaluation prompt.
# A transfer is a related mechanism, not permission to change the requested subject.
FAMILIES = (
    "cockpit seat backrest seating interior dashboard backseat seatback",
    "paw foot feet toe talon claw leg ankle finger heel",
    "limb leg arm knee elbow joint hip",
    "feather wing plumage fin flipper",
    "beak bill snout jaw muzzle mouth mandible",
    "segment segmented articulated neck spine tail trunk tentacle chain",
    "mast tower pylon pillar truss pier gantry trestle frame span",
    "column colonnade portico facade pilaster pillar archway porch entrance gate doorway veranda arcade",
    "cap lantern beacon light lamp dome globe lightbox observatory turret cupola",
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
    "telescope radar satellite dish antenna scope camera sensor",
    "bracket offset studded sideways snot",
    "gear mechanism cog machinery mechanical technic",
    "eye lens headlight lamp",
)
SUBJECTS = (
    "bird eagle owl parrot penguin duck seagull pelican chicken swan toucan kingfisher falcon",
    "animal lion cat dog tiger bear horse elephant rhino mammal wolf mammoth beast",
    "train locomotive railway tram streetcar coach carriage passenger wagon tender railroad",
    "car coupe racer roadster supercar racing automobile convertible sports sport sedan gt cabriolet",
    "aircraft jet airplane aeroplane plane helicopter spacecraft",
    "architecture building house cabin cottage hall church castle temple civic",
    "rover truck jeep buggy vehicle offroad tractor",
    "botanical garden flower plant tree lily",
    "robot mech mechanical machine robotic android cyborg",
    "building bridge viaduct aqueduct span",
    "mill windmill turbine fan wind",
    "reptile dragon dinosaur snake lizard shark crocodile",
)
SUBJECT_WORDS = set(" ".join(SUBJECTS).split())
IGNORE = {
    "low",
    "high",
    "detailed",
    "red",
    "black",
    "blue",
    "white",
    "small",
    "large",
    "mechanical",
    "metal",
    "front",
    "rear",
    "side",
    "back",
    "top",
    "lower",
    "upper",
    "center",
    "left",
    "right",
}


# A component's characteristic geometry can also be described without naming it.
PATTERNS = {
    "seat": "seat backrest chair backseat cushion seatback",
    "bill": "beak snout hooked curved",
    "tower": "portal arch open vertical column span crossbeam truss trestle",
    "foot": "paw toe claw talon ankle heel perch hinge perched clip",
    "fender": "mudguard fender wheelarch tyre rim wheel arch raised inverted slope curved",
    "lantern": "transparent window glass glazed clear gallery railing translucent balcony",
    "neck": "joint articulated hinge ball jointed segment hinged clip flexible connected section",
    "column": "pillar pier column colonnade columned colonnaded lintel entrance facade",
    "mount": "pivot hinged swivel turntable tilted bracket hinge rotating base vertical arm angled fork adjustable",
    "roof": "sloped gable ridge pitched hinge hinged inclined",
    "wing": "feather wedge layered articulated hinge curved tapered feathered overlapping",
    "rotor": "blade hub four axle propeller",
    "boiler": "cylinder round curved cylindrical tank smokebox",
    "grille": "grille grill louvered slat vent",
    "wheel": "suspension axle arm strut pivot tyre",
    "window": "pane window door glass transparent",
    "flower": "petal blossom bud bloom flower",
}


# Additional physical cues. These describe LDraw shape families and contain
# neither source identifiers nor any generated or historical example.
SHAPES = {
    "foot leg": "toe claw clip hinge joint socket ball",
    "wing feather": "wing wedge slope clip hinge",
    "neck tail": "hinge joint ball socket clip handle",
    "mount": "turntable hinge fork axle pin",
    "column tower": "arch pillar column round beam support grooved",
    "lantern window": "transparent panel window dish round",
    "flower": "leaf flower clip bar curved petal",
    "wheel fender": "tyre wheel axle mudguard bearing",
    "seat": "hinge seat handle clip curved",
    "roof": "slope ridge inverted panel",
    "boiler": "round curved cylinder panel",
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


def contextualize(query, prompt):
    """Restore category cues when an observer describes only the local surface in the subject field."""
    categories = words(prompt.partition("\nUse ")[0][:1600]) & SUBJECT_WORDS
    extra = sorted(categories - words(query.subject) - IGNORE)
    return replace(query, subject=" ".join((query.subject, *extra)).strip()) if extra else query


# Physical shape evidence for a repeated, specific request. A style or a
# suggested analogy alone cannot turn a generic component into a mechanism.
DETAILS = (
    ("gear cog gearing meshed sprocket", "gear sprocket"),
    ("windscreen windshield canopy glazing", "windscreen canopy"),
    ("fender mudguard wheelarch", "mudguard"),
    ("horn tusk fang tooth", "horn fang tusk tooth"),
    ("articulated jointed pose segmented", "joint socket ball hinge clip"),
    ("wing feather wedge tapered scalloped", "wing wedge"),
    ("light lamp lens trans transparent", "transparent"),
    ("slat louver intake vent scoop", "grille vent wedge"),
    ("piston rod link linkage crank", "liftarm crank rod"),
    ("bar tube hose pipe", "bar hose pipe"),
    ("clip hinge hinged pivot", "clip hinge turntable"),
    ("piston cylinder barrel", "cylinder round"),
    ("axle shaft", "axle"),
    ("bracket snot sideways", "bracket side"),
)


def _method(query):
    return re.split(r"\b(?:as in|like|such as)\b", query.technique.lower())[0]


def detail_terms(query):
    if not query.technique:
        return set()
    feature = words(_component(query.feature))
    subject = words(_component(query.subject))
    methods = words(_method(query))
    result = set()
    for cues, parts in DETAILS:
        tokens = set(cues.split())
        if sum(bool(tokens & field) for field in (feature, subject, methods)) >= 2:
            result.update(parts.split())
    return result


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
        return {
            "key": self.key,
            "section": self.section,
            "description": self.description,
            "score": round(self.score, 3),
            "pieces": len(self.parts),
            "bounds_ldu": self.bounds,
            "joined_pairs": sum(map(len, self.joins)) // 2,
            "gaps": self.gaps,
            "aliases": self.aliases,
            "approximate_pose": self.rounded,
        }


def _component(text):
    return re.sub(r"\b(?:wheel[-_ ]?(?:arch(?:es)?|wells?)|fenders?)\b", "mudguard", text.lower())


def _tokens(text):
    # Normalize descriptive compounds consistently on both sides of a search.
    text = _component(text)
    text = re.sub(r"\bcolumn(?:ed|aded)\b", "column", text)
    text = re.sub(r"\bfeathered\b", "feather", text)
    return research._words(text) - {"step", "main", "submodel", "made", "using", "featuring", "piece"}


class Index:
    """Rank the entire shelf cheaply before opening a bounded number of MPDs."""

    def __init__(self, shelf):
        self.titles = {k: _tokens(v) for k, v in shelf.descriptions.items()}
        # Infer additional subject context from repeated section cues, without
        # letting a single incidental part label stand in for the parent.
        vocabulary = {key: Counter() for key in self.titles}
        self.rows = []
        frequency = Counter()
        for path, description in shelf.assemblies.items():
            key, _, section = path.partition("#")
            name = _tokens(section.rsplit(".", 1)[0])
            local = name | _tokens(description)
            frequency.update(local)
            vocabulary[key].update(name)
            if local & {
                "fender",
                "mudguard",
                "cockpit",
                "tire",
                "tyre",
                "wheel",
                "windscreen",
                "engine",
                "chassis",
                "seat",
            }:
                vocabulary[key]["automotive"] += 1
            self.rows.append((key, section, name, local, description))
        for key, counts in vocabulary.items():
            if (
                counts["automotive"] >= 4
                and len(counts.keys() & {"fender", "mudguard", "wheel", "engine", "chassis", "seat"}) >= 2
            ):
                self.titles[key].add("car")
        self.weight = {w: min(7, log1p(len(self.rows) / n)) for w, n in frequency.items()}

    def rank(self, query, materials=None):
        feature = _component(query.feature)
        target = words(feature) - IGNORE
        subject = words(query.subject) - IGNORE
        # Identify the head of the noun phrase before a location ("handle on a door").
        head = re.split(r"\b(?:on|of|under|over|in|for|with)\b", feature)[0]
        components = set(" ".join(FAMILIES).split())
        nouns = [w.removesuffix("s") for w in re.findall(r"[a-z]+", head) if w.removesuffix("s") in components]
        focus = {nouns[-1]} if nouns else target
        phrases = re.split(r"\band\b|&", head)
        if query.technique and len(phrases) > 1:
            # A coordinated request may name two different components. Preserve each head even when
            # one is absent from the family vocabulary.
            for phrase in phrases:
                terms = [w.removesuffix("s") for w in re.findall("[a-z]+", phrase) if w.removesuffix("s") in target]
                if terms:
                    focus.add(terms[-1])
        if "landing" in target:
            focus = {"landing"}
        specific = relatives(target - focus, SUBJECTS)
        secondary = relatives(target - focus, FAMILIES) - focus
        context = set(specific)
        related = relatives(focus, FAMILIES) - focus
        if "side" in feature.split() and not nouns and (not query.technique or not target - SUBJECT_WORDS):
            focus = {"side", "wall", "panel"}
            related = {"door", "window", "bay", "sill"}
        patterns = {w for w in PATTERNS if w in focus} or {w for w in PATTERNS if w in related}
        methods = words(_method(query)) - IGNORE
        shapes = set(" ".join(PATTERNS[w] for w in patterns).split())
        supporting = ((subject & components) | methods) - focus
        if not context:
            context = relatives(subject, SUBJECTS)
        context -= focus | related
        if not focus and not methods:
            return []

        def weight(terms):
            return sum(self.weight.get(t, 1) for t in sorted(terms))

        rows = []
        structural = openings.context(target | methods)
        analogues = []
        for key, section, name, local, description in self.rows:
            direct = focus & local
            analogue = related & local
            support = secondary & local
            technique = methods & local
            if structural and len(structural & local) >= 2:
                overlap = len(structural & local) + bool(structural & name)
                analogues.append((-overlap, key, section, description))
            if not (direct or analogue or technique):
                continue
            parent = self.titles[key] | local
            score = 10 * bool(direct) + 6 * bool(direct & name)
            score += min(10, weight(analogue)) + 4 * bool(analogue & name)
            score += min(14, weight((target - focus) & parent) * 1.6)
            if methods:
                score += min(12, weight(technique)) + 12 * len(technique) / len(methods)
            score += min(6, weight(supporting & local)) + min(6 if methods else 15, 4 * len(shapes & local))
            if support and (direct or analogue):
                score += min(9, weight(support))
            if (direct | analogue) & name and shapes & local:
                score += 4
            if "mount" in focus and support and "mount" not in local and shapes & local:
                score += 6
            score += 10 * bool(context & parent) + 4 * bool(context & local)
            # Reward a component in the named family, whether captioned directly
            # or described in the containing model. An incidental noun is weaker.
            if specific and specific & parent and (direct | analogue) & name:
                score += 6
            if direct & name and "step" in section and not direct & _tokens(description):
                score -= 9
            score += 5 * bool((target - focus - components) & local)
            score += 5 * bool(specific & self.titles[key])
            # A focused subsection gives better mounting evidence than a full model
            # whose caption happens to mention a foot, lamp or other small detail.
            if (direct | analogue) & name:
                score += 4
            elif not (focus | related) & _tokens(description[:36]) and len(description) > 120:
                score -= 6
            if specific and not specific & parent and (direct or analogue):
                score -= 5
            if not (direct | analogue) & name and not direct and len(shapes & local) < 2:
                score -= 5
            if "main" in section and not direct:
                score -= 4
            if methods and "main" in section and not (direct | analogue) & name:
                score -= 9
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
        if analogues and rows:
            baseline = max(5, -min(rows)[0] - 22)
            seen = {(k, n) for _, k, n, _ in rows}
            for neg, k, n, desc in sorted(analogues)[:24]:
                if (k, n) not in seen:
                    rows.append((-(baseline + min(14, -3 * neg)), k, n, desc))
        if materials is None:
            return sorted(rows)
        # Add candidates the caption alone misses. Concentrated, complementary
        # shape matches matter more than hundreds of common elements.
        cues = shapes | methods | related | focus
        for family, extra in SHAPES.items():
            if (focus | patterns) & set(family.split()):
                cues.update(extra.split())
        candidates = section_parts.related(materials, cues)
        peak = max(candidates.values(), default=1)
        scores = {(k, n): -neg for neg, k, n, _ in rows}
        top = max(scores.values(), default=25)
        descriptions = {(k, n): d for k, n, _, _, d in self.rows}
        for (key, name), relevance in candidates.items():
            strength = relevance / peak
            if strength < 0.45:
                continue
            if (key, name) in scores:
                scores[key, name] += (12 if methods else 6) * strength
            elif methods and strength > 0.70 and (key, name) in descriptions and context & self.titles[key]:
                scores[key, name] = top - 25 + 12 * strength
        # A mechanism can be useful even when neither its parent nor its
        # caption matches. Reserve a few trials for sections containing
        # multiple requested kinds of physical elements. Keep common terms
        # like "round" alone from overpowering a specific subject.
        construction = set(" ".join(SHAPES.values()).split()) | {
            "bracket",
            "clip",
            "arch",
            "canopy",
            "dome",
            "turntable",
            "windscreen",
            "socket",
            "hinge",
            "axle",
        }
        if methods & construction:
            evidence = section_parts.related(materials, methods)
            best = max(evidence.values(), default=1)
            for ref in sorted(evidence, key=lambda r: (-evidence[r], r))[:6]:
                if ref in descriptions and evidence[ref] >= best * 0.65:
                    scores[ref] = max(scores.get(ref, 0), top - 20 + 11 * evidence[ref] / best)
        details = detail_terms(query)
        if details:
            # Search actual part occurrences before the geometry shortlist. Keep a path for an
            # uncatalogued component when its name and surrounding caption lack the right words.
            matches = Counter()
            for token in sorted(details):
                for ref, (size, count) in materials.get(token, {}).items():
                    matches[ref] += min(4, count) / (1 + size / 80)
            for ref in sorted(matches, key=lambda r: (-matches[r], r))[:8]:
                if ref in descriptions:
                    scores[ref] = max(scores.get(ref, 0), top - 19)
            for ref in matches.keys() & scores.keys():
                scores[ref] += 12 + min(6, 2 * matches[ref])
        return sorted((-score, k, n, descriptions[k, n]) for (k, n), score in scores.items())


def geometry_score(library, query, parts, bounds):
    """Reward evidence in the actual pieces, including patterns absent from the set title."""
    labels = Counter()
    for part in parts:
        labels.update(_tokens(library.titles[part.name]))
    target = words(_component(query.feature))
    methods = words(_method(query))
    tags = target | methods
    # Distinguish a whole mechanism from its trim, or a repeated facade
    # from one loose pane. Use actual elements, not the caption.
    hardware = sum(labels[k] for k in ("hinge", "clip", "handle", "joint", "pin", "ball", "socket", "turntable"))
    glass = sum(library.colors.get(p.color, ("",))[0].startswith("Trans_") for p in parts)
    rims = labels["tyre"] + labels["wheel"]
    curves = labels["slope"] + labels["wedge"] + labels["wing"]
    if glass:
        labels["transparent"] = glass
    score = min(7, sum(min(3, labels[t]) for t in methods))
    details = detail_terms(query)
    if details:
        score += 12 if details & labels.keys() else -8
    if methods:
        if "bracket" in methods or "bracket" in target:
            score += 9 if labels["bracket"] or labels["side"] else -7
        if methods & {"glass", "transparent", "windscreen"} and methods & {"dome", "bubble", "curved", "round"}:
            shaped = any(
                library.colors.get(p.color, ("",))[0].startswith("Trans_")
                and _tokens(library.titles[p.name]) & {"dome", "bubble", "windscreen", "curved", "round", "canopy"}
                for p in parts
            )
            score += 14 if shaped else -8
        if methods & {"hinge", "clip", "turntable"}:
            score += 5 if hardware else -7
    width, height, depth = bounds[1] - bounds[0]
    angles = {tuple(p.rotation.round(2).flat) for p in parts}
    if tags & {"bridge", "tower", "portico", "arcade", "archway", "gateway", "gantry", "facade", "colonnade"}:
        score += min(11, len(parts) / 4) + min(5, labels["arch"])
        if len(parts) < 10:
            score -= 6
    if target & {"tower", "pillar", "mast", "column", "pier"}:
        score += 9 if height >= max(width, depth) else -6
    if target & {"wheel", "mudguard", "suspension", "landing"} and not tags & {"tower", "bridge", "mast"}:
        score += 9 if rims else -7
        if "mudguard" in tags or "fender" in tags:
            score += 12 if labels["mudguard"] else min(4, labels["arch"])
            if not rims and (labels["arch"] or labels["mudguard"] or curves >= 2):
                score += 13
        elif tags & {"arm", "rover", "suspension", "gear", "strut", "landing"}:
            score += min(10, hardware * 3) + 3 * bool(labels["axle"])
    # "Side" as a direction does not imply a glazed wall.
    side_wall = "side" in target and not target - IGNORE - SUBJECT_WORDS
    if side_wall or target & {"window", "facade", "wall", "lantern"}:
        openings = sum(labels[t] for t in ("window", "glas", "panel", "door"))
        score += min(12, openings * 2) + min(12, glass * 2)
        if "side" in tags and (openings + glass) >= 4:
            score += 6
        if "lantern" in tags:
            score += min(7, len(parts) / 2) - 14 * (len(parts) > 100)
    if target & {"wing", "feather", "blade", "petal", "flower", "lily", "fin"}:
        score += min(7, len(angles)) + min(8, curves)
        score += 4 if hardware and curves else 0
        if 8 <= len(parts) <= 80:
            score += 4
        if labels["wing"] >= 2 or labels["wedge"] >= 2:
            score += 5
    if target & {"neck", "tail", "trunk", "arm", "leg", "foot", "feet", "mount", "joint"}:
        score += min(8, hardware * 2)
        if "mount" in tags:
            score += (5 if hardware and len(angles) >= 2 else -4) + min(4, labels["axle"] * 2)
        if "leg" in tags:
            score += 7 if height >= max(width, depth) else -3
        if tags & {"neck", "tail", "trunk", "segment", "segmented"}:
            score += 6 if hardware >= 2 and len(angles) > 2 else -3
    if tags & {"beak", "bill", "jaw", "snout"}:
        score += min(8, curves * 2)
    if tags & {"seat", "cockpit", "interior", "backrest"}:
        score += min(6, curves) + 4 * (labels["tile"] >= 2) - 7 * (len(parts) > 50)
        if height > max(width, depth) * 1.8:
            score -= 6
    if tags & {"petal", "flower", "lily", "blossom"}:
        score += min(9, hardware + len(angles) // 2)
    if tags & {"boiler", "cylinder", "tube", "tank", "barrel"}:
        score += 7 if max(depth, width) >= 1.3 * height else -4
    if target & {"arch", "roof", "gable", "cabin", "boiler", "cylinder", "tube"}:
        score += min(9, labels["slope"] + labels["round"] + labels["arch"])
    return score


class Search:
    """Per-job cache. Only trusted shelf entries, never raw model-provided paths."""

    def __init__(self, studio):
        self.studio = studio
        self.index = Index(studio.shelf)
        from pip_agent.examples.premium_library import SetShelf

        self.materials = section_parts.build(studio.lib) if isinstance(studio.shelf, SetShelf) else None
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
        gaps = Counter(f"{p.name}/{p.color}" for p in parts if p.color not in self.stock.get(p.name[:-4], ()))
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
        score += openings.score(words(query.feature + " " + query.technique), parts, self.studio.lib, lower, upper)
        # Prefer a measured component to a broad kit with incidental matching hardware.
        if query.technique and "main" in section and len(parts) > 60:
            score -= min(16, len(parts) / 10)
        if query.span:
            score -= min(18, 6 * abs(np.log2(max(span, 0.01) / query.span)))
        return Hit(
            key,
            section,
            description,
            float(score),
            parts,
            bounds.round(3).tolist(),
            joins,
            dict(gaps),
            aliases,
            rounded,
        )

    def find(self, query, limit=5):
        self.rejected.clear()
        candidates = []
        # Reserve slots for other families and other descriptions of the same
        # mechanism. One deeply nested MPD may contribute hundreds of rows.
        by_model = Counter()
        ranking = self.index.rank(query, self.materials)
        max_candidates = 44 if openings.context(words(query.feature + " " + query.technique)) else 32
        for negative, key, section, description in ranking[:90]:
            if by_model[key] >= 7:
                continue
            try:
                hit = self.measure(key, section, description, -negative, query)
            except (ValueError, OSError, KeyError) as exc:
                self.rejected[str(exc)[:100]] += 1
                continue
            candidates.append(hit)
            by_model[key] += 1
            if len(candidates) >= max_candidates:
                break
        # The containing section can reveal the mechanism of a repeated
        # element (for example a row of glazed panels). Keep the child as
        # well and require actual cross-boundary connections.
        measured = {(h.key, h.section) for h in candidates}
        for child in sorted(candidates, key=lambda h: -h.score)[:6]:
            groups = self._groups(child.key)
            for section, rows in groups.items():
                if (child.key, section) in measured:
                    continue
                repeats = sum(p.name == child.section for p in rows)
                if repeats < 2:
                    continue
                description = self.studio.shelf.assemblies.get(child.key + "#" + section)
                if not description:
                    continue
                measured.add((child.key, section))
                try:
                    size = len(expand(groups, section))
                    if size > 600 or size <= len(child.parts):
                        continue
                    parent = self.measure(child.key, section, description, 0, query)
                    if not self.parent_joints(child, section)[1]:
                        continue
                except (OSError, KeyError, ValueError):
                    continue
                # Keep the parent's score below the proven individual study.
                parent.score = child.score - 3 - min(12, size / 80)
                if query.span:
                    extent = max(np.subtract(*parent.bounds[::-1])) / 20
                    parent.score -= min(10, 4 * abs(np.log2(max(extent, 0.01) / query.span)))
                candidates.append(parent)
                break
        families = []
        results = []
        selected = Counter()

        def utility(hit):
            return hit.score - 4 * selected[hit.key]

        while candidates and len(results) < limit:
            hit = candidates.pop(max(range(len(candidates)), key=lambda i: utility(candidates[i])))
            if any(h.section == hit.section and h.section.split(" - ")[0].isnumeric() for h in results):
                self.rejected["same section variant"] += 1
                continue
            inventory = Counter(p.name for p in hit.parts)
            if any(
                (inventory & other).total() >= 0.80 * max(inventory.total(), other.total()) for other in families
            ):
                self.rejected["near duplicate"] += 1
                continue
            results.append(hit)
            families.append(inventory)
            selected[hit.key] += 1
        return results

    def parent_joints(self, hit, parent_name=None):
        """Find observed cross-boundary mates in one immediate parent, in the section frame.

        An isolated submodel's unused sockets are only possibilities. The surrounding
        MPD shows which contacts were actually used. Do not infer joints through
        a missing, scaled or reflected neighbor.
        """
        groups = self._groups(hit.key)
        scopes = [
            (name, rows)
            for name, rows in groups.items()
            if (not parent_name or name == parent_name) and any(p.name == hit.section for p in rows)
        ]
        for name, rows in sorted(scopes, key=lambda pair: len(pair[1]))[:3]:
            index, entry = next((i, p) for i, p in enumerate(rows) if p.name == hit.section)
            if (
                not np.allclose(entry.rotation.T @ entry.rotation, np.eye(3), atol=1e-5)
                or np.linalg.det(entry.rotation) < 0
            ):
                continue
            try:
                parent = expand(groups, name)
                if len(parent) > 2000:
                    continue
                start = sum(len(expand(groups, p.name)) if p.name in groups else 1 for p in rows[:index])
                neighbors = parent[:start] + parent[start + len(expand(groups, hit.section)) :]
                nearby = []
                lower, upper = np.asarray(hit.bounds)
                for p in self.studio.profiles.wheels.resolve(neighbors):
                    p = self.ids.resolve(p)
                    if p.name not in self.studio.lib.titles:
                        continue
                    pos = entry.rotation.T @ (p.xyz - entry.xyz)
                    rot = entry.rotation.T @ p.rotation
                    if (
                        np.any(pos < lower - 160)
                        or np.any(pos > upper + 160)
                        or not np.allclose(rot.T @ rot, np.eye(3), atol=1e-5)
                        or np.linalg.det(rot) < 0
                    ):
                        continue
                    nearby.append(replace(p, xyz=pos, rotation=rot))
                    if len(nearby) >= 160:
                        break
                peers = hit.parts + nearby
                sites = {}
                joins = contacts(peers, self.studio.profiles, sites)
            except (ValueError, KeyError, OSError):
                continue
            found = []
            for i, row in enumerate(joins[: len(hit.parts)]):
                for j, axes in row.items():
                    if j >= len(hit.parts) and axes:
                        found.append((i, peers[j], min(axes), sorted(sites.get((i, j), ()))))
            if found:
                return name, found
        return "", []
