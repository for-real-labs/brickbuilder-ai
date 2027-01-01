"""Check ordinary retrieval and editor entry offline. Never force a source."""

import argparse
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "backend"))
os.environ.setdefault("LDRAW_DIR", str(Path.home() / "ldraw"))

from pip_premium_chatgpt.engine import designer, features, figure_edits, study_edits
from pip_premium_chatgpt.engine.paths import write_json


def route(prompt, cues):
    with TemporaryDirectory() as directory:
        design = designer.Design(
            designer.Options("lookup", prompt, workshop=True, retrieval="keywords")
        )
        design.path = Path(directory)
        design.target = [
            {
                "id": i,
                "section": text,
                "detail": "",
                "source": "request",
                "priority": "essential",
            }
            for i, text in enumerate(cues or [prompt], 1)
        ]
        write_json(
            design.path / "target.json", {"subject": prompt, "features": design.target}
        )
        features.refresh(design, prompt)
        studies = design.feature_plan.get("studies", {})
        name = study_edits.select(design)
        return {
            "prompt": prompt,
            "selected": name,
            "editor": ("figure" if figure_edits.compatible(design) else "study")
            if name
            else None,
            "candidates": [
                (r["id"], r["score"], r["keywords"], r["rejected"], r["factors"])
                for r in studies.get("alternatives", [])
            ],
            "sections": [r["id"] for r in studies.get("sections", [])],
        }


def check(slug, related, control, cues):
    if slug.replace("-", " ") in related.lower().replace("-", " "):
        raise ValueError("Use a related prompt without the source slug")
    positive = route(related, cues)
    negative = route(control, [])
    print(json.dumps([positive, negative], indent=2))
    if positive["selected"] != slug or negative["selected"] == slug:
        raise ValueError(
            "Automatic selection failed. Inspect relevance and metadata before publishing"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slug")
    parser.add_argument("related")
    parser.add_argument("control")
    parser.add_argument("--feature", action="append", default=[])
    opts = parser.parse_args()
    check(opts.slug, opts.related, opts.control, opts.feature)
