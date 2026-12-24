"""Save a local, inspectable result. Never upload a build."""

import csv
import json
from collections import Counter

from .assembly import Profiles, inspect
from .geometry import expand, sections
from .render import render


def export(directory, lib, text):
    groups = sections(text)
    parts = expand(groups)
    report = inspect(Profiles(lib), parts).report
    report["sections"] = len(groups)
    report["scope"] = "Sampled mesh and joint checks. Strength and balance unverified."
    (directory / "report.json").write_text(json.dumps(report, indent=2))
    counts = Counter((p.name, p.color) for p in parts)
    with (directory / "parts.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["part", "color", "quantity", "description", "color_name"])
        for (name, color), quantity in sorted(counts.items()):
            writer.writerow([name, color, quantity, lib.titles[name], lib.colors.get(color, ("unknown",))[0]])
    render(lib, parts, width=1500, showcase=True).save(directory / "preview.png")
