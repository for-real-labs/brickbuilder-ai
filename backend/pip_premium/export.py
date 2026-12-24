"""Save a local, inspectable result. Never upload a build."""

import csv
import json
from collections import Counter

from .geometry import expand, inspect_model, sections
from .render import render


def export(directory, lib, text):
    groups = sections(text)
    parts = expand(groups)
    report = inspect_model(lib, parts)
    report["sections"] = len(groups)
    report["colors"] = len({p.color for p in parts})
    report["shapes"] = len({p.name for p in parts})
    report["scope"] = (
        "Geometry summary only. See model.ldr for checked assembly steps. Strength and balance unverified."
    )
    (directory / "report.json").write_text(json.dumps(report, indent=2))
    counts = Counter((p.name, p.color) for p in parts)
    with (directory / "parts.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["part", "color", "quantity", "description", "color_name"])
        for (name, color), quantity in sorted(counts.items()):
            writer.writerow([name, color, quantity, lib.titles[name], lib.colors.get(color, ("unknown",))[0]])
    render(lib, parts, width=1500, showcase=True).save(directory / "preview.png")
