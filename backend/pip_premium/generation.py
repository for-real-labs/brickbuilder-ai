"""Run the Pip Premium studio inside a generation job."""

import base64
import csv
import json
import logging
from collections import Counter
from functools import lru_cache
from io import BytesIO

from anthropic import Anthropic
from pip_agent.examples.premium_library import SetShelf
from pip_agent.ldraw import default_library_dir
from pip_agent.studio import studio_preview
from src.utils.pip_source_model import import_source

from . import agent
from .geometry import Library, boxes, expand, sections
from .render import render
from .tools import Studio


@lru_cache(maxsize=1)
def _library():
    return Library(default_library_dir())


def _brief(prompt, photos, inventory, max_parts, files):
    if max_parts is not None:
        prompt += f"\nUse at most {max_parts} physical pieces, counting repeated assemblies."
    if inventory:
        rows = [f"{p.part_id},{p.color_id},{p.quantity}" for p in inventory.parts]
        files["refs/inventory.csv"] = "part_id,color,quantity\n" + "\n".join(rows)
        prompt += (
            "\nUse only the supplied inventory in refs/inventory.csv. Stay within each part and color "
            "quantity. Check your draft with check_model. First available lots (part, color, quantity):\n"
            + "\n".join(rows[:150])
        )
    if not photos:
        return prompt
    return [
        {"type": "text", "text": prompt},
        *(
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": base64.b64encode(photo).decode("ascii"),
                },
            }
            for photo in photos
        ),
    ]


def _editable(parts):
    # Only validated physical placements enter the public file and future Standard edits.
    # Never retain agent-authored Python, arbitrary MPD directives or workspace files.
    rows = []
    for p in parts:
        transform = " ".join(format(n, ".12g") for n in (*p.xyz, *p.rotation.flat))
        rows.append(f"1 {p.color} {transform} {p.name}")
    return import_source("\n".join(rows).encode())


def _preview(root, library, parts, ldraw):
    lo, hi = boxes(library, parts).transpose(1, 0, 2)
    bounds = lo.min(axis=0).tolist() + hi.max(axis=0).tolist()
    (root / "model.ldr").write_text(ldraw)
    (root / "report.json").write_text(json.dumps({"bounds": bounds}))
    preview = studio_preview(root)
    if preview:
        return preview.read_bytes()
    buffer = BytesIO()
    render(library, parts, yaw=20, pitch=14, width=1200, showcase=True).save(buffer, format="PNG")
    return buffer.getvalue()


class UnpublishedDraft(Exception):
    """A safe, editable draft is available for the existing failed-job download."""


def _save_draft(root, studio):
    text = studio.ws.files.get("model.mpd")
    if not text:
        return
    try:
        parts = expand(sections(text))
        if any(p.name not in studio.lib.titles or not 0 <= p.color <= 65535 for p in parts):
            return
        _, ldraw = _editable(parts)
    except (ValueError, KeyError):
        return
    message = "Premium stopped before publication. Verify the entire model and its connections."
    report = {"passed": False, "stopped": message, "errors": [{"kind": "unfinished", "message": message}]}
    (root / "model.ldr").write_text(ldraw)
    (root / "verification.json").write_text(json.dumps(report))
    (root / "README.txt").write_text(message)
    with (root / "parts.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["part", "color", "quantity"])
        for (part, color), count in Counter((p.name, p.color) for p in parts).items():
            writer.writerow([part, color, count])
    raise UnpublishedDraft(message)


def build(root, prompt, photos, key, on_event, inventory=None, max_parts=None):
    files = {}
    brief = _brief(prompt, photos, inventory, max_parts, files)
    catalog = inventory.catalog() if inventory else None

    def validate(parts):
        if max_parts is not None and len(parts) > max_parts:
            raise ValueError(f"Reduce the model to {max_parts} pieces or fewer.")
        if catalog:
            catalog.validate(Counter((p.name.removesuffix(".dat"), p.color) for p in parts))
        if any(p.color in (16, 24) or not 0 <= p.color <= 65535 for p in parts):
            raise ValueError("Use explicit LDraw colors on physical parts after inheritance.")
        _editable(parts)

    studio = Studio(_library(), files, {}, SetShelf(on_event), validate_parts=validate, prompt=prompt)
    # Fail before a paid call if this host cannot isolate scripts.
    studio.ws.run("from kit import Model")
    with Anthropic(api_key=key, max_retries=0, timeout=1200, base_url="https://api.anthropic.com") as client:
        agent.run(client, studio, brief, root, on_event=on_event)
    if not studio.published:
        _save_draft(root, studio)
        raise ValueError("Pip could not finish this Premium build. Try a simpler request.")
    report = studio.inspect_text(studio.published[0])["standard"]
    logging.getLogger(__name__).info(
        "Pip Premium physical review passed=%s solid_pairs=%s unsupported_parts=%s clearances=%s order=%s",
        report["passed"], report["solid_collisions"], report["pieces_without_ground_path"],
        report["unresolved_clearances"], report["assembly_order"],
    )
    parts = expand(sections(studio.published[0]))
    script, ldraw = _editable(parts)
    if on_event:
        on_event("studio_render", {})
    return ldraw, script, _preview(root, studio.lib, parts, ldraw)
