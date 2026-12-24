"""Save a local, inspectable result. Never upload a build."""

import csv
import json
from collections import Counter

from .geometry import expand, sections
from .render import render


def export(directory, studio, text):
    lib = studio.lib
    groups = sections(text)
    parts = expand(groups)
    report = dict(studio.inspect_text(text))
    report["sections"] = len(groups)
    report["colors"] = len({p.color for p in parts})
    report["shapes"] = len({p.name for p in parts})
    report["scope"] = (
        "Standard physical checks with all LDraw parts. Strength, balance and insertion clearance remain unverified."
    )
    (directory / "report.json").write_text(json.dumps(report, indent=2))
    counts = Counter((p.name, p.color) for p in parts)
    with (directory / "parts.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["part", "color", "quantity", "description", "color_name"])
        for (name, color), quantity in sorted(counts.items()):
            writer.writerow([name, color, quantity, lib.titles[name], lib.colors.get(color, ("unknown",))[0]])
    render(lib, parts, width=1500, showcase=True).save(directory / "preview.png")
