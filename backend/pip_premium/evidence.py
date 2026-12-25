"""Keep construction evidence private to the layout and the relevant isolated builder."""

import json
from dataclasses import asdict

import numpy as np

from pip_agent.examples.premium_library import SOURCE

from . import recipes
from .assembly.fit import contacts, key
from .feature_search import Query, Search, words
from .focus_plan import text
from .render import render
from .tools import encode_image


def excerpt(studio, hit, query, stock):
    """Anchor on a useful part and show a connected neighborhood in one frame."""
    terms = words(query.feature + " " + query.technique)
    parts = hit.parts

    def priority(i):
        piece = parts[i]
        return (bool(hit.joins[i]), piece.color in stock.get(piece.name[:-4], ()),
                len(terms & words(studio.lib.titles[piece.name])), len(hit.joins[i]), -i)

    anchor = max(range(len(parts)), key=priority)
    order = [anchor]
    for i in order:
        order.extend(sorted(set(hit.joins[i]).difference(order), key=priority, reverse=True))
        if len(order) >= 6:
            break
    ids = {i: n for n, i in enumerate(order[:6])}
    origin = parts[anchor].xyz
    used = {}
    contacts(parts, studio.profiles, used)
    engaged = set().union(*used.values())
    rows, sites = [], []
    for i, n in ids.items():
        part = parts[i]
        pid = part.name[:-4]
        offset = part.xyz - origin
        rotation = "I" if np.array_equal(part.rotation, np.eye(3)) else part.rotation.round(6).ravel().tolist()
        colors = stock.get(pid, [])
        eligible = [part.color] if part.color in colors else colors[:4]
        rows.append([pid, part.color, offset.round(4).tolist(), rotation,
                     sorted(ids[j] for j in hit.joins[i] if j in ids), eligible])
        for port in studio.profiles.get(part.name).ports:
            if port.kind not in ("stud", "socket") or len(sites) >= 4:
                continue
            world = part.xyz + part.rotation @ port.point
            if key(world) not in engaged:
                sites.append([n, port.kind, (world - origin).round(4).tolist(),
                              (part.rotation @ port.axis).round(4).tolist()])
    return {
        "source": hit.section, "description": hit.description,
        "size_ldu": (np.array(hit.bounds)[1] - hit.bounds[0]).round(3).tolist(),
        "approximate_source_pose": hit.rounded, "stock_gaps": sum(hit.gaps.values()),
        "rows": rows, "possible_sites": sites,
    }


def collect(session, studio, questions):
    if not studio.shelf:
        return {}, ""
    search = Search(studio)
    selected = []
    used = set()
    examples = {}
    for n, question in enumerate(questions, 1):
        query = Query(**question.model_dump())
        hits = search.find(query)
        winner = next((h for h in hits if (h.key, h.section) not in used), None)
        session.event(feature=n, query=asdict(query), ranked=[h.summary() for h in hits],
                      omitted=dict(search.rejected), selected=winner.section if winner else None)
        if winner is None:
            continue
        try:
            studio.load_reference(winner.key)
            preview = encode_image(render(studio.lib, winner.parts, yaw=30, pitch=25, width=320, showcase=True))
            record = excerpt(studio, winner, query, search.stock)
        except (OSError, ValueError, KeyError):
            session.event(feature=n, unavailable=True)
            continue
        selected.append({"path": winner.key, "section": winner.section, "source": SOURCE,
                         "set": studio.shelf.descriptions[winner.key].split()[0]})
        used.add((winner.key, winner.section))
        examples[n] = (record, preview)
    credits = recipes._credits(studio, selected)
    if selected:
        credits += "0 // Section descriptions by Carlos Antelo, adapted from ldraw-nova, CC BY-SA 4.0 " + SOURCE + "\r\n"
    return examples, credits


def for_builder(examples, numbers):
    blocks = []
    for n in numbers:
        if n not in examples:
            continue
        record, preview = examples[n]
        blocks.extend([text("Construction study only. Re-engineer and validate. Rows: id, original color (16 "
                            "inherits), relative XYZ LDU, rotation, neighbor indices, available colors. "
                            "Possible sites: row, kind, relative XYZ, normal. Check all clearances. "
                            + json.dumps(record, separators=(",", ":"))), preview])
    return blocks
