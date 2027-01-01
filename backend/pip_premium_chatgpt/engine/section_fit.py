"""Turn measured sections into editable local placements, never automatic cuts."""

import json
import re
from functools import lru_cache
from itertools import product

import numpy as np

from . import ldraw, portfolio, section_swivel, study_edits
from .paths import write_json
from .seated_figure import rotation


@lru_cache(maxsize=1)
def turns():
    result = {}
    for angles in product((0, 90, -90, 180), repeat=3):
        mat = np.eye(3)
        for angle, axis in zip(angles, (1, 0, 2), strict=True):
            mat = mat @ rotation(angle, axis)
        result.setdefault(tuple(mat.round().flat), angles)
    return result


def drawing(row):
    return [
        ldraw.Instance(name.removesuffix(".dat"), color, xyz, matrix)
        for color, xyz, matrix, name in map(ldraw.read1, portfolio.placements(row))
    ]


def pose(part, xyz, mat):
    # Quantization finds candidates only. The ordinary compiler checks every fit.
    return part, tuple(np.round(xyz, 3)), tuple(np.round(mat, 5).flat)


def relative(pieces, origin):
    """Only represent exact integer offsets and the editor's 24 rigid rotations."""
    rows = []
    for piece in pieces:
        pos = origin.matrix.T @ (piece.xyz - origin.xyz)
        mat = origin.matrix.T @ piece.matrix
        angles = turns().get(tuple(mat.round().flat))
        if angles is None or not np.allclose(mat, mat.round(), atol=1e-5, rtol=0):
            return []
        if not np.allclose(pos, pos.round(), atol=1e-3, rtol=0):
            return []
        rows.append((piece, pos.round(), mat.round(), angles))
    return rows


def fit(rows, model, index, anchor):
    host = model[anchor - 1]
    shared, additions = [], []
    for piece, pos, mat, angles in rows:
        key = pose(piece.part, host.xyz + host.matrix @ pos, host.matrix @ mat)
        if key in index:
            shared.append(index[key])
        else:
            args = [anchor, piece.part, piece.color, *map(int, pos), *angles]
            additions.append("studyLocal(" + json.dumps(args)[1:-1] + ")")
    return shared, additions


def options(pieces, model, index):
    """Look for a common support and repeated copies of its local neighborhood."""
    if not pieces or len(pieces) > 80:
        return {}
    common = [j for j, p in enumerate(pieces) if pose(p.part, p.xyz, p.matrix) in index]
    if not common:
        return {}
    origin = pieces[common[0]]
    rows = relative(pieces, origin)
    matches = {}
    # Repeated seats must reproduce the same support pattern. A match by
    # count alone could accidentally substitute another part of the payload.
    if rows:
        supports = [rows[j] for j in common]
        for i, p in enumerate(model, 1):
            if p.part != origin.part:
                continue
            if any(
                pose(piece.part, p.xyz + p.matrix @ pos, p.matrix @ mat) not in index
                for piece, pos, mat, _ in supports
            ):
                continue
            shared, additions = fit(rows, model, index, i)
            if not additions or len(shared) != len(common):
                continue
            # A single coincidence doesn't justify repeating a mount elsewhere.
            if (
                len(shared) == 1
                and i != index[pose(origin.part, origin.xyz, origin.matrix)]
            ):
                continue
            matches[i] = (shared, additions)
            if len(matches) >= 12:
                break
    return matches


def prepare(design, name):
    design.swivels = section_swivel.offered(design.path)
    studies = (getattr(design, "feature_plan", None) or {}).get("studies", {})
    catalog = portfolio.catalog()
    selected = [
        s["id"]
        for s in studies.get("sections", [])
        if s["id"] in catalog and s.get("parent") != "reviewed-" + name
    ]
    if not selected:
        return ""
    model, _ = study_edits.base(name)
    index = {pose(p.part, p.xyz, p.matrix): i for i, p in enumerate(model, 1)}
    design.section_fits = {}
    design.section_host = (model, index)
    text = [
        (
            "Optional measured sections matched by feature. Combine examples within a feature. "
            "Before editing, use @notes to identify the appearance donor, structural support and "
            "movement mechanism for each moving feature. Consider its adjacent support too. "
            "Compare the inherited joint with a suggested bearing from another example for "
            "travel, stability and clearance. After validating a baseline, try the most promising "
            "alternative in a separate version while budget allows. Transfer just the bearing "
            "under the whole moving section using studyLocal when the donor shape is unrelated. "
            "Check the load stays connected through the bearing with no rigid bypass. "
            "Keep the validated fallback if the experiment fails or adds no useful motion. "
            "Use compatible examples even without a graft key. "
            "First write the body edit and clear conflicting originals, keeping the listed supports. "
            "Then use @fit_section ID NUMBER [NUMBER ...] on a separate tool line after @edit_script and before "
            "@run_script. It appends editable studyLocal calls for missing pieces only. "
            "List multiple proposed anchors to repeat a section. No pieces are removed automatically. "
            "Do not also draw those additions. Use @extract_assembly ID to inspect the numbered "
            "section. If no anchor is proposed, @fit_section ID source:target aligns a numbered "
            "section support to an identical part ID on the body (both indices one-based). "
            "For other interfaces adapt manually with studyLocal. Candidate fits still need validation. "
            "Suggestions inferred from the brief are optional, never new requirements."
        )
    ]
    if design.swivels:
        text.append(
            "After a verified fit, try @fit_section ID NUMBER swivel KEY in a separate "
            "version on one unchanged measured load. This repositions the entire payload "
            "on a donor plate and turntable between two full underside seats. Run and "
            "inspect before accepting. @extract_assembly KEY shows the donor. Available "
            "swivels: " + ", ".join(design.swivels)
        )
    log = {}
    for key in selected:
        row = catalog[key]
        pieces = drawing(row)
        if not pieces:
            continue
        matches = options(pieces, model, index)
        design.section_fits[key] = (pieces, matches)
        lessons = [r["how"] for r in catalog.values() if key in r.get("studies", [])]
        mounts = {
            i: {"retain": shared, "add": len(lines)}
            for i, (shared, lines) in matches.items()
        }
        log[key] = {"anchors": mounts, "lessons": lessons[:2]}
        text.append(f"{key} · {row['how']} Proposed anchors: {mounts or 'none'}.")
        text.extend(lessons[:2])
    write_json(design.path / "section-options.json", log)
    return "\n".join(text) if log else ""


def append(code, args, design):
    sections = getattr(design, "section_fits", {})
    tokens = args.split()
    if not code or len(tokens) < 2 or tokens[0] not in sections:
        raise ValueError(
            "Write the body first, then give a selected ID and anchor numbers"
        )
    key = tokens[0]
    pieces, matches = sections[key]
    if len(tokens) == 4 and tokens[2] == "swivel":
        anchor = int(tokens[1])
        module = getattr(design, "swivels", {}).get(tokens[3])
        if module is None or anchor not in matches:
            raise ValueError("Use a proposed anchor and offered swivel key")
        shared, lines = matches[anchor]
        marker = f'section("{key}/{anchor}")'
        if marker + "\n" + "\n".join(lines) not in code:
            raise ValueError("Restore the original fitted section first")
        result = section_swivel.insert(
            code, anchor, design.section_host[0], shared, lines, module
        )
        result = result.replace(marker, marker + "\n-- swivel " + module.key, 1)
        if len(result) > 100000:
            raise ValueError("Script size limit")
        return result
    if len(tokens) == 2 and ":" in tokens[1]:
        source, target = map(int, tokens[1].split(":"))
        model, index = design.section_host
        if not (1 <= source <= len(pieces) <= 80 and 1 <= target <= len(model)):
            raise ValueError("Check section and host indices or fit a smaller section")
        origin = pieces[source - 1]
        if origin.part != model[target - 1].part:
            raise ValueError("Select the same support design on each side")
        rows = relative(pieces, origin)
        shared, additions = fit(rows, model, index, target)
        if target not in shared or not additions:
            raise ValueError(
                "No rigid local additions. Adapt manually with studyLocal."
            )
        matches = {target: (shared, additions)}
        anchors = [target]
    else:
        anchors = list(map(int, tokens[1:]))
    if len(set(anchors)) != len(anchors) or any(i not in matches for i in anchors):
        raise ValueError("Use distinct proposed anchors for this section")
    lines = []
    for i in anchors:
        marker = f'section("{key}/{i}")'
        if marker in code:
            raise ValueError("Section already added at this anchor")
        lines.extend([marker, *matches[i][1]])
    result = code + "\n" + "\n".join(lines)
    if len(result) > 100000:
        raise ValueError("Script size limit")
    return result


def alternative(design, code):
    """Offer one concrete experiment after a verified fit, without changing it."""
    if not getattr(design, "swivels", None) or not getattr(
        design, "section_fits", None
    ):
        return ""
    studies = (getattr(design, "feature_plan", None) or {}).get("studies", {})
    bearings = design.path / "bearing-options.json"
    if not bearings.exists():
        return ""
    rows = json.loads(bearings.read_text())
    for section in studies.get("sections", []):
        key = section["id"]
        if key not in design.section_fits:
            continue
        for row in rows:
            donor = row["key"]
            label = section.get("section", "").strip()
            if (
                not label
                or donor not in design.swivels
                or not any(
                    re.search(r"\b" + re.escape(label) + r"\b", target, re.IGNORECASE)
                    for target in row["targets"]
                )
            ):
                continue
            for anchor, (_, lines) in design.section_fits[key][1].items():
                if "\n".join(lines) not in code:
                    continue
                args = f"{key} {anchor} swivel {donor}"
                try:
                    append(code, args, design)
                except ValueError:
                    continue
                return (
                    f" Optional experiment for {section['section']}: @fit_section {args} "
                    "then @run_script on a new line. The local seats fit. Check whole-model "
                    "clearance and compare with the verified version before deciding."
                )
    return ""
