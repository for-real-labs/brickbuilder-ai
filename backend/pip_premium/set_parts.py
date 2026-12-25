"""Load only the selected Rebrickable inventories, independently of model availability."""

import csv
import json
import re
from collections import Counter, defaultdict
from io import StringIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

ARCHIVE = Path(__file__).with_name("set_parts.zip")


def _shape(part, titles):
    """A printed design can suggest the plain shape. Preserve the source ID separately."""
    key = part.lower() + ".dat"
    if key not in titles:
        key = re.sub(r"pr\d+\.dat$", ".dat", key)
    return key if key in titles else ""


class SetParts:
    def __init__(self):
        self.sources = defaultdict(lambda: defaultdict(Counter))
        self.primary = set()
        self.whole = set()
        self.files = {}

    def _install(self, studio, number, rows, colors):
        output = StringIO()
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(["Rebrickable part", "RB color ID", "Color", "Qty", "LDraw candidate", "Description"])
        for part, code, qty in rows:
            color = colors.get(str(code), str(code))
            name = _shape(part, studio.lib.titles)
            writer.writerow([part, code, color, qty, name, studio.lib.titles.get(name, "")])
            if name:
                self.sources[name][number][color] += qty
        path = f"refs/sets/{number}.csv"
        studio.ws.references[path] = output.getvalue()
        return {"number": number, "path": path, "rows": len(rows), "pieces": sum(r[2] for r in rows)}

    def load(self, studio, primary, related):
        self.primary.update(primary)
        self.whole.update([*primary, *related])
        self._load(studio, [*primary, *related])
        return self.files

    def add_studies(self, studio, examples):
        """An alternate build shares the parent inventory. Keep the actual section ID intact."""
        if not self.whole:
            return
        numbers = [item["set"].partition("_")[0] for item in examples.values()]
        self._load(studio, numbers)
        for item, number in zip(examples.values(), numbers):
            if number in self.files:
                item["inventory"] = self.files[number]

    def _load(self, studio, numbers):
        needed = [n for n in dict.fromkeys(numbers) if n not in self.files and re.fullmatch(r"[0-9]+-[0-9]+", n)]
        if not needed:
            return
        try:
            with ZipFile(ARCHIVE) as archive:
                colors = json.loads(archive.read("colors.json"))
                for number in needed:
                    try:
                        rows = json.loads(archive.read(number + ".json"))
                    except (KeyError, ValueError, BadZipFile):
                        continue
                    self.files[number] = self._install(studio, number, rows, colors)
        except (OSError, KeyError, ValueError, BadZipFile):
            pass  # The small discovery index and geometry shelf remain usable independently.

    def matches(self, name, study):
        # A cockpit study should not affect the suggestions for the rear axle.
        return {n: counts for n, counts in self.sources.get(name, {}).items() if n in self.whole or n == study}

    def describe(self, name, study):
        matches = self.matches(name, study)
        notes = []
        for number, counts in matches.items():
            colors = ", ".join(f"{n}x {c}" for c, n in counts.most_common())
            notes.append(f"{number} ({colors})")
        return " | seen in " + ", ".join(notes) if notes else ""
