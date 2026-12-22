"""The example references supplied to Pip and the model it actually started from."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote

from . import LIBRARY

if TYPE_CHECKING:
    from ..agent import Event
    from ..session import Session
    from ..vehicle_models import VehicleModel
    from . import Example
    from .full_vehicle import VehicleExample

REPOSITORY = "https://github.com/for-real-labs/brickbuilder-ai/blob/main/backend/pip_agent/"


@lru_cache(maxsize=2)
def _links(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def prompt_reference(example: Example, *, directory: str = "library") -> dict:
    entry = example.entry
    set_number = re.match(r"^\d+-\d+(?=-|$)", entry.set)
    links = (_links(LIBRARY / "omr-links.json").get(set_number[0], {})
             if set_number else {})
    return {
        "id": f"{directory}/{entry.id}",
        "title": entry.title,
        "type": "prompt",
        "source_url": REPOSITORY + f"examples/{directory}/{quote(entry.id)}.py",
        **links,
        **({"preview_label": "Set preview"} if links.get("preview_url") else {}),
    }


def vehicle_reference(example: VehicleExample) -> dict:
    metadata = _links(LIBRARY.parent / "starter-links.json").get(example.set_id, {})
    return {
        "id": f"vehicle/{example.set_id}",
        "title": example.title,
        "type": "vehicle",
        "source_url": example.source_url or REPOSITORY + f"examples/vehicles/{quote(example.set_id)}.mpd",
        **({"preview_url": example.preview_url, "preview_label": "Source model preview"} if example.preview_url else {}),
        **metadata,
    }


def starter_reference(model: VehicleModel) -> dict:
    return {
        "id": f"starter/{model.id}",
        "title": model.title,
        "type": "starter",
        **_links(LIBRARY.parent / "starter-links.json").get(model.id, {}),
    }


def record_examples(session: Session, on_event: Event | None, *, presented=(), chosen=None, starter=None) -> None:
    prior = session.meta.get("example_selection", {})
    examples = {example["id"]: example for example in (*prior.get("presented", ()), *presented)}
    selection = {"presented": list(examples.values()), "chosen": chosen or prior.get("chosen"),
                 "starter": starter or prior.get("starter")}
    session.meta["example_selection"] = selection
    session.save()
    if on_event is not None:
        on_event("example_selection", selection)
