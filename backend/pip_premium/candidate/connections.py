"""Find measured joint examples before sending any reference images."""

import csv
import hashlib
from dataclasses import dataclass
from functools import lru_cache

from pip_agent.examples.premium_library import ARCHIVE, SetShelf

from .. import research

PIVOT = {"articulated", "hinge", "hinged", "folding", "pivot", "joint", "jointed"}


@dataclass(frozen=True)
class Request:
    fits: tuple[str, ...]
    required: str = ""

    def matches(self, kinds, names):
        return any(fit in kinds for fit in self.fits) and (
            not self.required or self.required in research._technique_terms(" ".join(names))
        )


def request(feature):
    """Do not require a pivot for a static feature that merely mentions a clip."""
    target = research._technique_terms(feature["feature"])
    parts = research._technique_terms(feature["parts"])
    if target & PIVOT or ("segmented" in target and parts & PIVOT):
        if "pin" in parts and "clip" not in parts:
            return Request(("pin", "bar-clip"))
        return Request(("bar-clip", "pin"))
    if "tyre" in parts and {"wheel", "rim"} & (target | parts):
        return Request(("rim-tyre",))
    if "gear" in target and "axle" in parts:
        return Request(("axle",), "gear")
    if "pin" in parts and {"rod", "linkage", "beam", "liftarm"} & target:
        return Request(("pin",))
    return None


def _read(archive, index):
    """Discard stale hints when the packaged library has been replaced."""
    if not index.is_file():
        return
    with index.open(newline="") as stream:
        reader = csv.reader(stream)
        if next(reader, None) != ["sha256", hashlib.sha256(archive.read_bytes()).hexdigest()]:
            return
        if next(reader, None) != ["source", "section", "fit", "a", "b", "mount", "pieces"]:
            return
        for path, ordinal, kind, a, b, mount, size in reader:
            yield path, int(ordinal), kind, a, b, int(mount), int(size)


@lru_cache(maxsize=1)
def _library():
    return tuple(_read(ARCHIVE, ARCHIVE.with_name("connections.csv")))


def alternatives(studio, stock, features):
    """Rank other sources by their actual component pair, local purpose and mount.

    Keys are trusted shelf ordinals. A hint never supplies a transform or
    changes the measurements, inventory checks or collision tests.
    """
    shelf = studio.shelf
    if not isinstance(shelf, SetShelf):
        return {}
    needs = [(i, request(f)) for i, f in enumerate(features)]
    if not any(req for _, req in needs):
        return {}
    _, families = research._archive_sections(shelf)
    options = {}
    for i, req in needs:
        if req is None:
            continue
        feature = features[i]
        target = research._technique_terms(feature["feature"])
        shapes = research._technique_terms(feature["parts"]) - research.BASIC_PART_TERMS
        ranked = []
        for path, number, kind, a, b, mount, size in _library():
            if kind not in req.fits or not stock.get(a) or not stock.get(b):
                continue
            titles = [studio.lib.titles.get(pid + ".dat", "") for pid in (a, b)]
            if not req.matches([kind], titles):
                continue
            section = list(shelf.paths[path]["sections"])[number]
            local = research._technique_terms(shelf.assemblies[path + "#" + section])
            if "minifig" in local and "minifig" not in target:
                continue
            hardware = research._technique_terms(" ".join(titles))
            score = 4 * len(local & target) + 2 * len(shapes & hardware) + mount
            if len(req.fits) > 1:
                score += 2 * bool(local & PIVOT) - req.fits.index(kind)
            ranked.append((-score, size, path, section, (a, b)))
        picks, seen, pairs = [], set(), set()
        for _, _, path, section, pair in sorted(ranked):
            family = families.get(path, path)
            if family in seen or pair in pairs:
                continue
            picks.append((path, section))
            seen.add(family)
            pairs.add(pair)
            if len(picks) == 4:
                break
        options[i] = picks
    return options
