"""Edit a catalog vehicle while retaining its checked bench and installation motions."""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import replace
from functools import lru_cache
from hashlib import sha256
import json
import re

import numpy as np

from .full_vehicle import VEHICLES
from ..authored_guide import APPROACH, FINAL
from ..ldraw import LDrawLibrary


@lru_cache(maxsize=4)
def workshop(set_id):
    path = VEHICLES / (set_id + ".workshop.json")
    if not path.exists():
        return None
    from src.utils.pip_source_model import read_source_build

    data = json.loads(path.read_text())
    asset = (VEHICLES / (set_id + ".mpd")).read_bytes()
    if sha256(asset).hexdigest() != data["donor_sha256"]:
        raise ValueError("The section index refers to another revision of the catalog vehicle.")
    text = asset.decode("utf-8")
    model = read_source_build(text, 5000, instruction_upload=True)
    if not model.guide:
        raise ValueError("A catalog vehicle must include its assembly guide")
    data["model"] = model
    author = next(line[10:] for line in text.splitlines() if line.startswith("0 Author: "))
    data["credit"] = author.removeprefix("BrickBuilder, ")
    data["directions"], data["sequence"] = _guide_routes(model.guide)
    return data


def _guide_routes(guide):
    """Read each part or bench motion directly from the registered MPD."""
    descriptions = defaultdict(deque)
    for line in guide.text.splitlines():
        if line.startswith("0 FILE "):
            name = line[7:]
            phrase = None
        elif line.startswith("0 // Guide page "):
            phrase = line.split(" | ", 2)[2]
        elif line.startswith("1 "):
            if not phrase:
                raise ValueError("A catalog vehicle has an unlabeled assembly motion")
            descriptions[name].append(phrase)
            phrase = None
    scopes = {op.scope: ("car" if op.scope == 0 else op.name.removesuffix(".ldr"))
              for op in guide.operations}
    phrases, sequence = {}, []
    for op in guide.operations:
        phrase = descriptions[op.name].popleft()
        phrase_id = phrases.setdefault(phrase, len(phrases))
        item = op.members[0] if op.bench is None else scopes[op.bench]
        motion = op.motion
        row = [scopes[op.scope], motion.step, item, phrase_id]
        if motion.direction:
            row.append(motion.direction)
        if motion.approach:
            row.append((*motion.approach, motion.distance))
        sequence.append(row)
    return list(phrases), sequence


def section_removal_query(query):
    """The section editor handles removals; mixed construction requests use the standard edit agent."""
    if re.search(r"\b(add|replace|paint|repaint|recolou?r|move|install|attach|widen|extend)\b", query, re.I):
        return False
    return bool(re.search(r"\b(remove|delete|omit|two[ -]seat(?:er|s)?|2[ -]seat(?:er|s)?)\b", query, re.I))


def requested_body_color(query, colors):
    """An explicit body color in the vehicle phrase, excluding separately specified trim."""
    head = re.split(r"\bwith\b|[,;]", query.casefold(), maxsplit=1)[0]
    names = {c.name.lower().replace("_", " "): code for code, c in colors.items()
             if not c.transparent and code not in (16, 24)}
    names_pattern = r"\b(" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r")\b"
    explicit = re.search(names_pattern + r"\s+(?:body|bodywork|paint)\b", query.casefold())
    if explicit:
        return names[explicit[1]]
    # More than one requested paint, or a color attached to a named detail, needs Sol's interpretation.
    neutral = re.sub(r"\b[\w-]+\s+(?:seats?|stripes?|wheels?|interior|lights?|mirrors?)\b", "", head)
    matches = re.findall(names_pattern, neutral.replace("-", " "))
    return names[matches[0]] if len(set(matches)) == 1 else None


def _paint_color(piece, target, bench):
    if bench.palette.allows(piece.part, target):
        return target
    colors = bench.library.colors()
    family = colors[target].name.split("_")[-1]
    choices = [c for c in bench.palette.colors_for(piece.part) if c in colors and
               not colors[c].transparent and family in colors[c].name.split("_")]
    if not choices:
        raise ValueError(f"{piece.part} has no catalog paint in the requested {family} color family")
    rgb = bytes.fromhex(colors[target].hex.strip("#"))

    def distance(code):
        candidate = bytes.fromhex(colors[code].hex.strip("#"))
        return sum((a - b) ** 2 for a, b in zip(rgb, candidate)), code

    return min(choices, key=distance)


def stock_rows(source, *, omitted=(), paint=None, bench=None):
    """Use the fitted catalog geometry verbatim and resolve only requested paint changes."""
    paint = paint or {}
    result = {}
    for i, piece in enumerate(source.rows):
        if i in omitted:
            continue
        target = paint.get(piece.color, piece.color)
        if target != piece.color:
            piece = replace(piece, color=_paint_color(piece, target, bench))
        result[i] = (i, piece)
    return result


def _flush_panels(rows, panel, library):
    """Span the opening using the actual neighboring stripe tiles and their mounting plane."""
    replacements = {}
    short, long = panel["original"], panel["replacement"]
    def length(part):
        points = library.colored_surface(part)[0].reshape(-1, 3)
        return np.ptp(points, axis=0)
    old_size, new_size = length(short), length(long)
    if not np.allclose(old_size[1:], new_size[1:]):
        raise ValueError("The replacement panel must preserve the stripe width and tile height")
    for left, right in panel["edges"]:
        if left not in rows or right not in rows:
            continue
        first, second = rows[left][1], rows[right][1]
        if first.part != short or second.part != short:
            continue
        gap = np.asarray(second.position) - first.position
        distance = np.linalg.norm(gap)
        axis = np.reshape(first.matrix, (3, 3))[:, 0]
        if (abs(distance + old_size[0] - 2 * new_size[0]) > .05 or
                not np.allclose(first.matrix, second.matrix, atol=.0001) or
                abs(abs(np.dot(gap / distance, axis)) - 1) > .0001):
            raise ValueError("The replacement tiles cannot cover this opening on its mounting plane")
        offset = gap / distance * (new_size[0] - old_size[0]) / 2
        for uid, piece, move in ((left, first, offset), (right, second, -offset)):
            replacements[uid] = (rows[uid][0], replace(piece, part=long, position=tuple(piece.position + move)))
    return replacements


def match_revision(text, source, rules):
    """Recognize an existing revision by each physical part and pose, including pre-lineage exports."""
    from src.utils.pip_source_model import read_source_build

    if "10265" not in text[:1500]:
        return None
    model = read_source_build(text, 5000)
    if not model.guide:
        return None
    by_part = defaultdict(list)
    originals = stock_rows(source)
    panels = _flush_panels(originals, rules["flat_panel"], LDrawLibrary())
    for uid, (parent, p) in (*originals.items(), *panels.items()):
        by_part[p.part].append((uid, parent, np.array(p.position), np.array(p.matrix)))
    result = {}
    for p in model.placements:
        matches = [(uid, parent) for uid, parent, xyz, rot in by_part[p.part] if uid not in result
                   and np.max(abs(xyz - p.position)) < .025 and np.max(abs(rot - p.matrix)) < .00015]
        if len(matches) != 1:
            return None
        uid, parent = matches[0]
        result[uid] = (parent, p)
    return result


def retained_mounts(required, omitted):
    """Keep an installed support for each retained part, including supports of supports."""
    removed = set(omitted)
    while True:
        needed = {options[0] for member, options in required.items()
                  if int(member) not in removed and all(i in removed for i in options)}
        if not needed:
            return omitted - removed
        removed.difference_update(needed)


def apply_workshop_plan(source, rules, plan, revision, bench, limit, query):
    # Validate source IDs, requested colors, sections and added transforms.
    raw, changes = source.edit(plan, bench.library, None)
    omit = source.removals(plan)
    colors = {int(k): v for k, v in plan["colors"].items()}
    additions = raw.placements[len(source.rows) - len(omit):]
    if revision:
        installed = {parent for parent, _ in revision.values()}
        if set(plan["remove_ids"]) - installed:
            raise ValueError("A selected placement does not exist on this revision")
        if colors or additions:
            raise ValueError("This assembly-removal operation requires a deletion plan")
        rows = {uid: (parent, p) for uid, (parent, p) in revision.items() if parent not in omit}
        if len(rows) == len(revision):
            raise ValueError("The plan changes nothing on the current car")
        changes = {"removed": len(revision) - len(rows), "added": 0, "recolored": 0}
    else:
        if re.search(r"\b(convertible|cabriolet|open[ -]top|roadster)\b", query, re.I):
            if any(i not in omit and "roof" in path for i, path in enumerate(source.paths)):
                raise ValueError("The requested convertible still has its hardtop")
        requested = requested_body_color(query, bench.library.colors())
        if requested is not None and colors.get(272, 272) != requested:
            raise ValueError(f"The requested body paint requires changing the donor's dark blue to {requested}")
        needed = retained_mounts(rules["required_mounts"], omit)
        rows = stock_rows(source, omitted=omit - needed, paint=colors, bench=bench)
        changes["removed"] = len(source.rows) - len(rows)
        changes["recolored"] = sum(piece.color != source.rows[i].color for i, piece in rows.values())
        if needed:
            changes["retained_stock_mounts"] = sorted(needed)
    panel = rules["flat_panel"]
    opening = {i for i, path in enumerate(source.paths) if panel["opening"] in path}
    if opening.issubset(omit) and not plan.get("open_panel", False):
        caps = _flush_panels(rows, panel, bench.library)
        if any(not bench.palette.allows(p.part, p.color) for _, p in caps.values()):
            raise ValueError("The flush panel is unavailable in the existing stripe color")
        rows.update(caps)
        if caps:
            changes["flush_panel"] = {"replaced": len(caps), "from": panel["original"], "to": panel["replacement"]}
    model = assembly(source, rules, rows, additions)
    if limit is not None and len(model.placements) > limit:
        raise ValueError("The finished car exceeds the requested piece limit")
    return model, changes, rows


def _values(values):
    return " ".join(format(float(n), ".11g") for n in values)


def assembly(source, rules, rows, additions=()):
    """Build real submodels from the edited geometry. The route table contains no part poses."""
    from src.utils.pip_source_model import read_source_build

    scopes = defaultdict(list)
    origins = {}
    ready = set()
    used = set()
    for page, (scope, step, item, phrase, *route) in enumerate(rules["sequence"], 1):
        if isinstance(item, str):
            if item not in ready:
                continue
            pos, matrix, ref, color = origins[item], np.eye(3).flat, item + ".ldr", 16
        else:
            if item not in rows:
                continue
            used.add(item)
            p = rows[item][1]
            pos, matrix, ref, color = p.position, p.matrix, p.part + ".dat", p.color
        ready.add(scope)
        origin = origins.setdefault(scope, np.zeros(3) if scope == "car" else np.array(pos))
        text = rules["directions"][phrase]
        lines = [f"0 // Guide page {page} | {scope} {step} | {text}"]
        if len(route) > 1:
            approach = route[1]
            lines.append(f"{APPROACH}{_values(approach[:3])} to a staging point {approach[3]:g} LDU from the seated position.")
        if route and route[0] is not None:
            lines.append(f"{FINAL} {_values(route[0])}")
        lines.append(f"1 {color} {_values(np.array(pos) - origin)} {_values(matrix)} {ref}")
        scopes[scope].append((step, lines))
    # Honor every retained source part and every addition even outside the reviewed bench schedules.
    # The verifier decides whether these extra placements can be installed.
    tail = [p for uid, (_, p) in rows.items() if uid not in used] + list(additions)
    for n, p in enumerate(tail, 1):
        scopes["car"].append((10000 + n, [f"1 {p.color} {_values(p.position)} {_values(p.matrix)} {p.part}.dat"]))
    sections = []
    for scope in ["car", *(s for s in scopes if s != "car")]:
        name = "Mustang.ldr" if scope == "car" else scope + ".ldr"
        sections.extend([f"0 FILE {name}", f"0 {source.example.title}", f"0 Name: {name}",
                         f"0 Author: BrickBuilder, {source.credit}", "0 !LICENSE Licensed under CC BY 4.0 : see CAreadme.txt"])
        prev = None
        for step, lines in scopes[scope]:
            if prev is not None and step != prev:
                sections.append("0 STEP")
            sections.extend(lines)
            prev = step
        sections.append("0 NOFILE")
    return read_source_build("\n".join(sections) + "\n", 5000)
