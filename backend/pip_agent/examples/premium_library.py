"""The production Pip Premium shelf. Only names from the packaged index can be opened."""

import json
import re
from functools import lru_cache
from zipfile import ZipFile

from . import LIBRARY
from .selection import REPOSITORY

REFERENCES = LIBRARY.parent / "premium"
ARCHIVE = LIBRARY.parent / "archive" / "models.zip"
SOURCE = REPOSITORY + "examples/archive/NOTICE.md"


@lru_cache(maxsize=1)
def _index():
    with ZipFile(ARCHIVE) as archive:
        entries = json.loads(archive.read("index.json"))
        links = json.loads(archive.read("omr-links.json"))
    return entries, links


class SetShelf:
    def __init__(self, on_event):
        self.paths, self.links = _index()
        self.descriptions = {key: row["title"] for key, row in self.paths.items()}
        self.assemblies = {
            f"{key}#{name}": title or row["title"]
            for key, row in self.paths.items()
            for name, title in row["sections"].items()
        }
        self.on_event = on_event
        self.presented = {}

    def read(self, key):
        """Inspect a candidate privately. Only selected examples belong in the UI."""
        if key not in self.paths:
            raise KeyError(key)
        with ZipFile(ARCHIVE) as archive:
            return archive.read(key).decode()

    def load(self, key):
        entry = self.paths[key]
        text = self.read(key)
        file = entry["file"]
        number = re.match(r"\d+-\d+", file)
        links = self.links.get(number[0], {}) if number else {}
        self.presented[key] = {
            "id": f"mpd/{file}",
            "title": entry["title"],
            "type": "prompt",
            "source_url": SOURCE,
            **links,
            **({"preview_label": "Set preview"} if links.get("preview_url") else {}),
        }
        if self.on_event:
            self.on_event("example_selection", {"presented": list(self.presented.values())})
        return text
