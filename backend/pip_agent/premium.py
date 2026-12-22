"""Design references and mechanical starting geometry for Premium builds."""
from pathlib import Path
import re

from .examples import LIBRARY, PROMPT_BUDGET, entries, load, prompt_section
from .examples.retrieval import ExampleFinder
from .examples.selection import prompt_reference, record_examples

REFERENCES = LIBRARY.parent / "premium"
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
    recipe = Path(__file__).parent / "recipes/_suspension_span.py"
    return recipe.read_text(encoding="utf-8") + "\n" + code


def add_references(session, query, content, on_event, save_reference, limit, cache):
    settings = session.meta["settings"]
    session.meta["system"] += GUIDANCE
    golden_gate = re.search(r"\bgolden[ -]gate(?:[ -]bridge)?\b", query, re.I)
    span = re.search(r"\bsuspension bridge\b", query, re.I)
    if (golden_gate or span) and limit is None and not settings.get("inventory_csv"):
        examples = [load(e.id, REFERENCES) for e in entries(REFERENCES)
                    if e.set in {"10214-1", "21032-1", "21043-1"}]
        if golden_gate and not content:
            content.append({"type": "text", "text": "Subject photograph of the Golden Gate Bridge"})
            content.append(session.image_block(save_reference(REFERENCES / "GoldenGateBridge.jpg", session)))
        for filename, label in BRIDGE_IMAGES:
            content.append({"type": "text", "text": "Construction example only — " + label})
            path = save_reference(REFERENCES / filename, session, Path(filename).stem + ".jpg")
            content.append(session.image_block(path))
        if golden_gate and not re.search(r"\b(miniature|micro|tiny|small|compact|simple) (?:version|model|bridge|replica|golden)\b", query, re.I):
            settings["suspension_span"] = True
            session.meta["system"] += "\n" + (REFERENCES / "golden-gate.txt").read_text(encoding="utf-8")
    else:
        finder = ExampleFinder(cache, library=REFERENCES, api_key="", piece_limit=limit)
        found = finder.find(query)
        # Avoid unrelated sets that share only a color or a size adjective.
        words = set(re.findall(r"\w+", query.casefold()))
        examples = [ex for ex in found.examples if words.intersection(ex.entry.keywords.casefold().split())
                    or ex.entry.set.split("-")[0] in words]
        # A component hit should carry the parent build's scale and layout.
        if examples and not limit:
            parent = next((e for e in entries(REFERENCES)
                           if e.set == examples[0].entry.set and e.kind == "model"), None)
            if parent and all(ex.entry != parent for ex in examples):
                while sum(ex.entry.chars for ex in examples) + parent.chars > PROMPT_BUDGET:
                    examples.pop()
                examples.insert(0, load(parent.id, REFERENCES))
        settings["example_search"] = {**found.record(), "examples": [ex.entry.id for ex in examples]}
    if examples:
        session.meta["system"] += "\n\n" + prompt_section(examples)
    record_examples(session, on_event, presented=(prompt_reference(ex, directory="premium") for ex in examples))
