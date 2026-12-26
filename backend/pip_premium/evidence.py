"""Keep construction evidence private to the layout and the relevant isolated builder."""

import json
from dataclasses import asdict
from textwrap import shorten

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from pip_agent.examples.premium_library import SOURCE

from . import recipes
from .assembly.fit import contacts, key
from .feature_search import Query, Search, contextualize, detail_terms, words
from .focus_plan import text
from .interfaces import OPTIONS_PER_QUESTION
from .render import render
from .tools import encode_image


def excerpt(studio, hit, query, stock, interface=("", ())):
    """Anchor on a useful part and show a connected neighborhood in one frame."""
    terms = words(query.feature + " " + query.technique)
    hardware = detail_terms(query)
    parts = hit.parts
    parent, boundary = interface
    attached = {i for i, *_ in boundary}

    def priority(i):
        piece = parts[i]
        labels = words(studio.lib.titles[piece.name])
        return (
            bool(hit.joins[i]),
            bool(hardware & labels and stock.get(piece.name[:-4])),
            piece.color in stock.get(piece.name[:-4], ()),
            len(terms & labels),
            i in attached,
            len(hit.joins[i]),
            -i,
        )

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
    mounts = []
    for i, other, axis, points in boundary:
        if i not in ids:
            continue
        engaged.update(points)
        if len(mounts) < 2:
            mounts.append(
                {
                    "row": ids[i],
                    "mate": other.name,
                    "color": other.color,
                    "offset": (other.xyz - origin).round(4).tolist(),
                    "rotation": other.rotation.round(5).ravel().tolist(),
                    "outward": axis,
                    "stud_sites": [(point - origin).round(4).tolist() for point in points[:2]],
                }
            )
    rows, sites = [], []
    for i, n in ids.items():
        part = parts[i]
        pid = part.name[:-4]
        offset = part.xyz - origin
        rotation = "I" if np.array_equal(part.rotation, np.eye(3)) else part.rotation.round(6).ravel().tolist()
        colors = stock.get(pid, [])
        eligible = [part.color] if part.color in colors else colors[:4]
        rows.append(
            [
                pid,
                part.color,
                offset.round(4).tolist(),
                rotation,
                sorted(ids[j] for j in hit.joins[i] if j in ids),
                eligible,
            ]
        )
        for port in studio.profiles.get(part.name).ports:
            if port.kind not in ("stud", "socket") or len(sites) >= 4:
                continue
            world = part.xyz + part.rotation @ port.point
            if key(world) not in engaged:
                sites.append(
                    [
                        n,
                        port.kind,
                        (world - origin).round(4).tolist(),
                        (part.rotation @ port.axis).round(4).tolist(),
                    ]
                )
    return {
        "source": hit.section,
        "description": hit.description,
        "identity_redirects": hit.aliases,
        "size_ldu": (np.array(hit.bounds)[1] - hit.bounds[0]).round(3).tolist(),
        "approximate_source_pose": hit.rounded,
        "stock_gaps": sum(hit.gaps.values()),
        "rows": rows,
        "possible_sites": sites,
        "parent": parent,
        "observed_mates": mounts,
    }


def shortlist(session, studio, questions, *, prompt=""):
    """Let the already-budgeted planner pick techniques visually, without another model turn."""
    if not studio.shelf:
        return None, {}, []
    search = Search(studio)
    choices, previews = {}, []
    used = set()
    for n, question in enumerate(questions, 1):
        query = contextualize(Query(**question.model_dump()), prompt)
        hits = search.find(query, limit=OPTIONS_PER_QUESTION)
        labels, images = [], []
        for hit in hits:
            if (hit.key, hit.section) in used:
                continue
            try:
                preview = render(studio.lib, hit.parts, yaw=30, pitch=25, width=320, showcase=True, glazing=True)
            except (OSError, ValueError, KeyError):
                continue
            number = len(choices) + 1
            choices[number] = (hit, query, encode_image(preview))
            used.add((hit.key, hit.section))
            size = "x".join(str(int(v)) for v in np.subtract(*hit.bounds[::-1]).round())
            caption = shorten(hit.description, width=48, placeholder="…")
            labels.append(f"#{number} {caption} {size} LDU, {sum(hit.gaps.values())} gaps")
            images.append((number, preview))
        session.event(
            feature=n,
            query=asdict(query),
            ranked=[h.summary() for h in hits],
            omitted=dict(search.rejected),
            shown=labels,
        )
        if images:
            # Keep five previews within the old 540x150 image area. The selected studies
            # retain the unscaled render for their individual builders.
            width, height = (180, 150) if len(images) <= 3 else (144, 112)
            board = Image.new("RGB", (width * len(images), height), "white")
            draw = ImageDraw.Draw(board)
            font = ImageFont.load_default(size=13)
            for i, (number, image) in enumerate(images):
                image.thumbnail((width - 6, height - 16))
                x = width * i
                board.paste(image, (x + (width - image.width) // 2, 16 + (height - 16 - image.height) // 2))
                draw.text((x + 4, 0), f"#{number}", font=font, fill="#123145")
            previews.extend(
                [text(f"{query.feature} options (gaps in stock): " + " | ".join(labels)), encode_image(board)]
            )
    return search, choices, previews


def select(session, studio, search, choices, plan):
    """Load, measure and attribute only requested studies, once per distinct selection."""
    selected, examples = [], {}
    for n in sorted({number for module in plan.modules for number in module.studies}):
        if n not in choices:
            session.event(study=n, unavailable=True)
            continue
        winner, query, preview = choices[n]
        try:
            record = excerpt(studio, winner, query, search.stock, search.parent_joints(winner))
            studio.load_reference(winner.key)
        except (OSError, ValueError, KeyError):
            session.event(study=n, unavailable=True)
            continue
        session.event(study=n, archive_key=winner.key, selected=winner.section, mates=len(record["observed_mates"]))
        selected.append(
            {
                "path": winner.key,
                "section": winner.section,
                "source": SOURCE,
                "set": studio.shelf.descriptions[winner.key].split()[0],
            }
        )
        examples[n] = (record, preview)
    credits = recipes._credits(studio, selected)
    if selected:
        credits += (
            "0 // Section descriptions by Carlos Antelo, adapted from ldraw-nova, CC BY-SA 4.0 " + SOURCE + "\r\n"
        )
    return examples, credits


def for_builder(examples, numbers, stock=None):
    blocks = []
    for n in numbers:
        if n not in examples:
            continue
        record, preview = examples[n]
        if stock is not None:
            rows = []
            for pid, color, *details, _ in record["rows"]:
                colors = stock.get(pid, [])
                rows.append([pid, color, *details, [color] if color in colors else colors[:4]])
            record = {**record, "rows": rows}
            record.pop("stock_gaps", None)
        blocks.extend(
            [
                text(
                    "Construction study only. Re-engineer and validate. Rows: id, original color (16 "
                    "inherits), relative XYZ LDU, rotation, neighbor indices, available colors. "
                    "Possible sites: row, kind, relative XYZ, normal. Check all clearances. "
                    + json.dumps(record, separators=(",", ":"))
                ),
                preview,
            ]
        )
    return blocks
