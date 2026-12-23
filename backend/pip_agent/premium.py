"""Design references and mechanical starting geometry for Premium builds."""
from pathlib import Path
import re

from .examples import entries, load, prompt_section
from .examples.premium_library import REFERENCES, PremiumFinder, reference
from .examples.selection import record_examples
from .recipes import recipe_code

BRIDGE_IMAGES = (
    ("sf-skyline.png", "San Francisco 21043, tower openings"),
    ("cable-front-right.png", "Tower Bridge 10214, cable assembly"),
    ("syd-span.png", "Sydney 21032, harbour arch"),
    ("london-span.png", "Tower Bridge 10214, roadway and scale"),
)
GUIDANCE = """
Design a detailed display model with a recognizable silhouette and considered proportions.
Match the requested subject and any supplied photos. Study the examples for construction
techniques. Adapt their proportions, colors and details to the subject. Plan the structural
connections first. Use repeatable modules for fine detail. Inspect at least two different
angles of your actual geometry and refine conspicuous defects before finishing.
"""


def with_cables(code: str) -> str:
    """Keep the helper self-contained for future edits and replays."""
    if "def mainlines(" in code:
        return code
    return recipe_code("suspension span recipe") + "\n" + code


def suggested_helpers(request, settings):
    if settings.get("inventory_csv") or settings.get("suspension_span"):
        return []
    terms = set(re.findall(r"[a-z]+", request.lower()))
    if re.search(r"\b(miniature|micro|tiny|small|compact|simple) (?:\w+ ){0,2}(?:bridge|dragon|bat|wyvern|model|replica)\b",
                 request, re.I):
        return []
    limit = settings.get("reference_piece_limit")
    if ("bridge" in terms and terms & {"suspension", "suspended", "cable", "cables"}
            and not terms & {"stayed", "drawbridge", "arch"} and limit is None):
        return ["suspension span recipe"]
    if (terms & {"dragon", "wyvern", "bat", "drake"} and terms & {"wing", "wings"}
            and not terms & {"folded", "wingless", "closed"} and (limit is None or limit >= 500)):
        return ["swept wings recipe"]
    return []


def add_references(session, query, content, on_event, save_reference, limit, cache):
    settings = session.meta["settings"]
    session.meta["system"] += GUIDANCE
    golden_gate = re.search(r"\bgolden[ -]gate(?:[ -]bridge)?\b", query, re.I)
    settings["reference_piece_limit"] = limit
    if golden_gate and limit is None and not settings.get("inventory_csv"):
        examples = [load(e.id, REFERENCES) for e in entries(REFERENCES)
                    if e.set in {"10214-1", "21032-1", "21043-1"}]
        if not content:
            content.append({"type": "text", "text": "Subject photograph of the Golden Gate Bridge"})
            content.append(session.image_block(save_reference(REFERENCES / "GoldenGateBridge.jpg", session)))
        for filename, label in BRIDGE_IMAGES:
            content.append({"type": "text", "text": "Construction example only — " + label})
            path = save_reference(REFERENCES / filename, session, Path(filename).stem + ".jpg")
            content.append(session.image_block(path))
        if not re.search(r"\b(miniature|micro|tiny|small|compact|simple) (?:version|model|bridge|replica|golden)\b", query, re.I):
            settings["suspension_span"] = True
            session.meta["system"] += "\n" + (REFERENCES / "golden-gate.txt").read_text(encoding="utf-8")
    else:
        found = PremiumFinder(cache, api_key="", piece_limit=limit).find(query)
        examples = found.examples
        settings["example_search"] = found.record()
    if examples:
        session.meta["system"] += "\n\n" + prompt_section(examples)
    record_examples(session, on_event, presented=(reference(ex) for ex in examples))
