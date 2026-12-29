"""Search by design intent first. Resolve the selected mount only during construction."""

import csv
import math
import re
from collections import Counter
from functools import cache

import numpy as np

from src.utils.supplier_catalog import catalog_path, design_only
from src.utils.supplier_colors import FINISHES

from . import backfill, ldraw, mechanical, parts, physical, stock_assemblies
from .build import direction, integer
from .catalog import db, tokens
from .part_roles import ROLES, family
from .part_tags import keywords

ALIASES = {
    "human": "figure",
    "humanoid": "figure",
    "minifigure": "figure",
    "minifig": "figure",
    "person": "figure",
    "technic": "technical",
    "tyre": "tire",
    "windshield": "windscreen",
    "hairpiece": "hair",
    "fishing": "fish",
    "fisherman": "fish",
    "glazing": "glas",
    "feet": "foot",
    "shoe": "foot",
    "boot": "foot",
}


def terms(text):
    return {ALIASES.get(t, t) for t in tokens(text)}


@cache
def unmapped():
    return design_only(catalog_path())


@cache
def index():
    stock = db("available")
    with catalog_path().open(encoding="utf-8-sig") as stream:
        names = {r["part_id"]: r["name"] for r in csv.DictReader(stream)}
    rows = {}
    names.update({key: row[0] for key, row in unmapped().items()})
    for n in [*stock, *unmapped()]:
        label = terms(names[n])
        hints = terms(keywords(n, names[n]))
        broad = terms(ROLES.get(family(names[n]), ""))
        rows[n] = (names[n], label | hints | broad, label, hints)
    counts = Counter(t for _, words, _, _ in rows.values() for t in words)
    return rows, {t: math.log1p(len(rows) / count) for t, count in counts.items()}


# Source designs can guide a redesign, but these suggestions never grant
# placement permission or change an imported instance.
REFERENCE_OPTIONS = {
    "11211": (("87087",), "Pair two bricks with their side studs aligned."),
    "99780": (("36840",), "Pair two inverted brackets at the original offset."),
    "99781": (("36841",), "Pair two upright brackets at the original offset."),
    "11477": (
        ("29119", "29120", "15068"),
        "Check wedge handedness or span two adjacent curves.",
    ),
    "6143": (
        ("3941",),
        "Check the round brick's internal reinforcement and axle clearance.",
    ),
    "60474": (("79491",), "Four corners form a ring only if the center is unused."),
    "15064": (
        ("40379", "55236"),
        "Match the silhouette and redesign the bar attachment.",
    ),
    "22885": (
        ("79389",),
        "Rebuild the support behind paired brackets and check stud height.",
    ),
}


def reference_options(query):
    stock = index()[0]
    for number in dict.fromkeys(re.findall(r"[a-z0-9-]+", query.lower())):
        if number in stock or number not in REFERENCE_OPTIONS:
            continue
        options, note = REFERENCE_OPTIONS[number]
        candidates = [n for n in options if n in stock]
        if candidates:
            yield number, candidates, note


def search(query, limit=3):
    rows, weights = index()
    words = terms(query)
    exact = set(re.findall(r"[a-z0-9-]+", query.lower()))
    alternatives = [n for _, options, _ in reference_options(query) for n in options]
    ranks = []
    for n, (_, tags, label, hints) in rows.items():
        common = tags & words
        if n in exact:
            score = 1000
        elif n in alternatives:
            score = 900 - alternatives.index(n)
        elif common:
            score = (
                math.fsum(
                    weights[t] * (1 if t in label else 0.78 if t in hints else 0.28)
                    for t in common
                )
                / (3 + len(label)) ** 0.5
            )
        else:
            continue
        ranks.append((-score, n))
    return [n for _, n in sorted(ranks)[:limit]]


def chain(number):
    if number == "2736":
        return [number, "14704", "41682"]
    path = [number]
    while path[-1] in mechanical.registry():
        host = mechanical.registry()[path[-1]]["host"]
        if host in path:
            raise ValueError("Cyclic mount")
        path.append(host)
    return path


PLAIN = frozenset().union(*parts.RECT.values())


def specialty_mount(number):
    """Offer stocked shapes first. A standalone mount does not validate a donor pair."""
    if number in PLAIN or number not in db("available") or parts.provisional(number):
        return None
    path = chain(number)
    root = path[-1]
    if root not in parts.APPROVED and root not in backfill.tested():
        return None
    kind = mechanical.registry().get(number, {}).get("kind")
    if kind in mechanical.LOOSE or kind == "integral_glazing":
        return None
    guide = stock_assemblies.GUIDANCE.get(number)
    if guide:
        return guide
    if len(path) > 1:
        return f"{kind} via " + " then ".join(path[1:])
    if number in parts.BRACKETS or number in parts.SIDE:
        return "side studs"
    return "stud"


def priority(number):
    route = specialty_mount(number)
    if not route:
        return 0
    if route == "stud":
        return 1
    return 2 + len(chain(number))


def guidance(prompt, features):
    queries = [prompt] + [
        f.get("section", "") + " " + f.get("action", "") + " " + f.get("detail", "")
        for f in features[:24]
    ]
    groups = [search(q) for q in queries if q]
    # Preserve short result sets, including exact part numbers.
    ids = list(
        dict.fromkeys(
            n for rank in range(3) for group in groups for n in group[rank : rank + 1]
        )
    )
    if not ids:
        return ""
    lines = list(
        dict.fromkeys(
            f"{source} is reference only. Consider {', '.join(options)}. {note} Verify fit before editing."
            for query in queries
            for source, options, note in reference_options(query)
        )
    )
    # Preserve the feature shortlist and explicit requests. Within that
    # shortlist, present supported adapters and specialized mounts first.
    for n in sorted(ids[:24], key=priority, reverse=True):
        colors = (
            sorted(parts.colors(n)) if (ldraw.LIB / "LDConfig.ldr").is_file() else []
        )
        row = backfill.measurements().get(n)
        shape = ""
        if row:
            lo, hi = np.array(row["bounds"])
            shape = " xyz LDU " + "x".join(f"{v:.0f}" for v in hi - lo)
        if n in stock_assemblies.GUIDANCE:
            shape += " " + stock_assemblies.GUIDANCE[n]
        adapters = chain(n)[1:]
        if adapters:
            shape += " via " + " then ".join(adapters)
        kind = mechanical.registry().get(n, {}).get("kind")
        if kind in mechanical.LOOSE:
            shape += " (upright loose display only, no clutch or structural support)"
        if kind == "integral_glazing":
            shape += " (integral glazing, use only as a preassembled windscreen)"
        if n in unmapped():
            shape = " (design only, missing CAD mapping, use flagMount)"
            colors = sorted(unmapped()[n][1])
        elif n in backfill.FOUNDATIONS:
            shape += " (ground only, y=0 under a core at y=1, x/z at a central stud)"
        elif n not in parts.APPROVED and n not in backfill.tested() and not adapters:
            shape += " (unverified mount, give fallback)"
        if n not in unmapped() and parts.provisional(n):
            shape += " (provisional geometry, check real fit and appearance)"
        lines.append(f"{n} {index()[0][n][0]}{shape} colors {colors}")
    finishes = ", ".join(f"{code} {name.replace('_', ' ')}" for code, name, *_ in FINISHES.values())
    return (
        "Brickwith feature matches, specialized mounts first. "
        "Consider the best shape for each detail even if its mount is missing. "
        "Use preferPart for your first choice and specify a fallback when useful. "
        f"Sizes are local bounding boxes before mounting. Extra finishes: {finishes}.\n"
        + "\n".join(lines)
    )


def mount(number, xyz, color, facing, section, seat=1):
    path = chain(number)
    root = path[-1]
    if number in unmapped():
        raise ValueError("Missing CAD mapping")
    if number not in db("available"):
        raise ValueError("Unknown supplier ID")
    if root not in parts.APPROVED and root not in backfill.tested() and root not in backfill.FOUNDATIONS:
        row = backfill.measurements()[root]
        if row["source"] != "ldraw":
            raise ValueError("Missing production geometry")
        if not parts.colors(root):
            raise ValueError("No supported color")
        raise ValueError("Missing mount rule")
    if color not in parts.colors(number):
        raise ValueError("Unavailable color")
    if number in stock_assemblies.GUIDANCE:
        return stock_assemblies.build(number, xyz, color, facing, section, seat)
    spec = parts.profile(root)
    if root in backfill.FOUNDATIONS:
        if seat != 1:
            raise ValueError("No such foundation seat")
        # Even spans put the center half a stud off the integer build grid.
        pos = xyz - np.array([10, spec.high[1], 10])
        return [ldraw.Instance(root, color, pos, parts.rotation(facing), section)]
    if not 1 <= seat <= len(spec.sockets):
        raise ValueError("No such upright seat")
    rot = parts.rotation(facing)
    pos = xyz - rot @ spec.sockets[seat - 1]

    def paint(n):
        return (
            color if n == number or color in parts.colors(n) else min(parts.colors(n))
        )

    model = [ldraw.Instance(root, paint(root), pos, rot, section)]
    for n in reversed(path[:-1]):
        model.append(mechanical.place(model[-1], n, paint(n)))
    return model


def apply(draft, requests):
    """Optional details never unlock, recolor or replace any part of the core."""
    for section, op, args in requests:
        if op == "flagMount":
            if len(args) != 4:
                raise ValueError("Expected flagMount(id,host,intent,alternative)")
            n, host, intent, alternative = map(str, args)
            if n not in index()[0]:
                raise ValueError("Unknown supplier ID for flagMount")
            draft.changes.append(
                {
                    "action": "mount request",
                    "part": n,
                    "requested_host": host,
                    "section": section,
                    "intent": intent,
                    "proposed_alternative": alternative,
                }
            )
            continue
        if not 7 <= len(args) <= 11:
            raise ValueError(
                "Expected preferPart(id,x,z,y,color,dir,intent[,fallback,color,seat,host])"
            )
        number, x, z, y, c, face, intent, *extra = args
        x, z, y, c = map(integer, (x, z, y, c))
        if max(abs(x), abs(z)) > 120 or not 0 <= y <= 220:
            raise ValueError("Invalid detail location")
        face = direction(face)
        xyz = np.array([20 * x, -8 * y, 20 * z])
        seat = integer(extra[2]) if len(extra) > 2 else 1
        desired = str(extra[3]) if len(extra) > 3 else ""
        choices = [(str(number), c, seat)]
        if extra and extra[0]:
            choices.append(
                (str(extra[0]), integer(extra[1]) if len(extra) > 1 else c, 1)
            )
        record = {
            "action": "part preference",
            "part": str(number),
            "section": section,
            "intent": str(intent)[:100],
            "xzy": [x, z, y],
            "direction": face,
            "color": c,
            "seat": seat,
            "requested_host": desired,
            "used": None,
            "failures": [],
        }
        draft.changes.append(record)
        for rank, (n, paint, site) in enumerate(choices):
            try:
                additions = mount(n, xyz, paint, face, section, site)
                actual = stock_assemblies.host(n, additions)
                if n in backfill.FOUNDATIONS:
                    actual = "ground"
                if rank == 0 and desired and actual != desired:
                    raise ValueError(
                        f"Missing mount on {desired}. Known mount on {actual}"
                    )
                if not draft.ready():
                    raise ValueError("Core failed validation")
                trial = draft.parts + additions
                report, _, order, _ = physical.analyze(trial)
                if not report["exportable"] or len(order) != len(trial):
                    errors = report.get("errors") or [
                        [
                            "weak link"
                            if report.get("weak_links")
                            else "assembly or stability"
                        ]
                    ]
                    raise ValueError(str(errors[:2])[:150])
            except (ValueError, FileNotFoundError) as exc:
                reason = (
                    "Missing production geometry"
                    if isinstance(exc, FileNotFoundError)
                    else str(exc)
                )
                record["failures"].append({"part": n, "reason": reason[:150]})
                continue
            draft.parts, draft.report, draft.order = trial, report, order
            if parts.provisional(n):
                record["geometry"] = "provisional"
            record.update(
                used=n, used_color=paint, supports=[p.part for p in additions[:-1]]
            )
            break
    return draft
