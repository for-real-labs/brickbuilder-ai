"""The production Pip Chat shelf. Only names from the packaged index can be opened."""

import json
import re
from functools import lru_cache
from urllib.parse import quote
from zipfile import ZipFile

from . import LIBRARY

REFERENCES = LIBRARY.parent / "premium"
ARCHIVE = LIBRARY.parent / "archive" / "models.zip"
SOURCE = "https://github.com/jjohnson5253/ldraw-nova/blob/54e8ddf0e3a3f9b18cf80ef91487411495bb5d5b/data/models-annotated/"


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

    def load(self, key):
        entry = self.paths[key]
        with ZipFile(ARCHIVE) as archive:
            text = archive.read(key).decode()
        file = entry["file"]
        number = re.match(r"\d+-\d+", file)
        links = self.links.get(number[0], {}) if number else {}
        self.presented[key] = {
            "id": f"mpd/{file}",
            "title": entry["title"],
            "type": "prompt",
            "source_url": SOURCE + quote(file),
            **links,
            **({"preview_label": "Set preview"} if links.get("preview_url") else {}),
        }
        if self.on_event:
            self.on_event("example_selection", {"presented": list(self.presented.values())})
        return text
