"""Versioned vehicle starting assemblies. The sandbox can only read models listed here."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import re

from .kit import Kit, KitError, Placement

ROOT = Path(__file__).parent / "data" / "vehicle_models"


@dataclass(frozen=True)
class VehicleModel:
    id: str
    title: str
    kind: str
    piece_count: int
    subjects: tuple[str, ...]
    credit: str = ""


MODELS = (
    VehicleModel("uss-arizona-v1", "USS Arizona BB-39 battleship with rounded hull and tiled deck", "boat", 1705,
                 ("uss arizona", "u s s arizona", "battleship arizona", "arizona battleship", "bb 39", "bb39"),
                 "USS Arizona brick model by BrickBuilder"),
    VehicleModel("harbor-tug-v1", "Harbor tugboat with wheelhouse, towing deck and round bow", "boat", 242,
                 ("tugboat", "tug boat", "harbor tug", "harbour tug", "ocean tug")),
    VehicleModel("research-vessel-v1", "Oceanographic research vessel with working deck and bridge", "boat", 409,
                 ("research vessel", "research ship", "survey ship", "survey vessel", "research boat")),
)
BY_ID = {model.id: model for model in MODELS}


@lru_cache(maxsize=len(MODELS))
def parts(identity: str) -> tuple[Placement, ...]:
    model = BY_ID.get(identity)
    if model is None:
        raise KitError("Unknown vehicle starting model")
    section, step, result = "model", 0, []
    for line in (ROOT / (model.id + ".ldr")).read_text(encoding="utf-8").splitlines():
        if line.startswith("0 // "):
            section = line[5:]
        elif line == "0 STEP":
            step += 1
        elif line.startswith("1 "):
            _, color, *coords, ref = line.split()
            values = tuple(map(float, coords))
            result.append(Placement(ref.removesuffix(".dat"), int(color), values[:3], values[3:], section, step))
    return tuple(result)


def place_model(kit: Kit, identity: str, *, paint=None, omit=()):
    """Place the saved sections in file order, with optional per-section LDraw color maps."""
    rows = parts(identity)
    paint = {} if paint is None else paint
    if not isinstance(paint, dict) or not isinstance(omit, (list, tuple, set)):
        raise KitError("paint must map section names to color maps; omit must list section names")
    names = {p.module for p in rows}
    if (set(paint) | set(omit)) - names or any(not isinstance(v, dict) for v in paint.values()):
        raise KitError("Unknown vehicle section or invalid color map")
    if BY_ID[identity].credit:
        kit.build.credits.add(BY_ID[identity].credit)
    previous_step = None
    for p in rows:
        if p.module in omit:
            continue
        if previous_step is not None and p.step != previous_step:
            kit.step()
        previous_step = p.step
        kit.module(p.module)
        kit.place_ldu(p.part, paint.get(p.module, {}).get(p.color, p.color), p.position, p.matrix)


def select_model(query: str, limit: int, kind: str | None, *, rerank=None) -> VehicleModel | None:
    words = " " + re.sub(r"[^a-z0-9]+", " ", query.lower()).strip() + " "
    # A secondary vehicle in a scene or a different generation of the car needs a fresh build.
    if re.search(r"\b(garage|showroom|diorama|dealership|parking lot|museum)\b", words):
        return None
    eligible = [m for m in MODELS if (not kind or m.kind == kind) and m.piece_count <= limit]
    named = [m for m in eligible if any(" " + alias + " " in words for alias in m.subjects)]
    if len(named) == 1:
        return named[0]
    if not kind or not rerank or not eligible:
        return None
    # Bound paid retrieval as the library grows. Only the winning model loads its geometry.
    terms = set(words.split())
    eligible.sort(key=lambda m: -len(terms.intersection(re.findall(r"[a-z0-9]+", m.title.lower()))))
    eligible = eligible[:12]
    scores = rerank({m.id: {"type": "noul", "instructions": [
        "Would this complete starting vehicle match the primary subject and structure of the request? "
        "Require the same vehicle type and purpose. A shared setting alone is insufficient.", m.title,
    ]} for m in eligible})
    ranked = sorted(zip(scores, eligible), key=lambda pair: -pair[0])
    if ranked and ranked[0][0] >= 0.65 and (len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= 0.20):
        return ranked[0][1]
    return None


def starting_script(model: VehicleModel) -> str:
    rows = parts(model.id)
    counts = Counter(p.module for p in rows)
    lines = [f"# {model.title}", "# Sections (piece counts):"]
    for name, count in counts.items():
        section = [p for p in rows if p.module == name]
        span = ", ".join(f"{min(axis):g}..{max(axis):g}" for axis in zip(*(p.position for p in section)))
        colors = sorted({p.color for p in section})
        lines.append(f"# {name}: {count} pcs, LDraw colors {colors}, origin ranges (x,y,z LDU) {span}")
    return "\n".join([*lines, f"vehicle_model({model.id!r}, paint={{}}, omit=())", ""])
