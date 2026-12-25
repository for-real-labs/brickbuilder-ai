"""Exercise untrusted parametric builders in clean guests. Verify outputs on the host."""

import json
import subprocess
from collections import Counter
from dataclasses import dataclass
from itertools import product
from pathlib import Path

import numpy as np

from .assembly import inspect
from .geometry import Piece, boxes, expand, sections
from .workspace import Workspace


@dataclass
class Build:
    model: str
    instructions: str
    parts: list
    measurements: dict


def _mount(studio, parts, low, high):
    """Prove the socket or stud is accessible by actually building with a 1x1 plate."""
    center = (low + high) / 2
    sites = []
    for part in parts:
        for port in studio.profiles.get(part.name).ports:
            if port.kind not in ("stud", "socket"):
                continue
            socket = port.kind == "socket"
            if abs((part.rotation @ port.axis)[1] - (1 if socket else -1)) > 1e-5:
                continue
            at = part.xyz + part.rotation @ port.point
            if (socket and at[1] < high[1] - 0.05) or (not socket and at[1] > low[1] + 4.05):
                continue
            sites.append((float(np.linalg.norm((at - center)[::2])), port.kind, at))
    for _, kind, at in sorted(sites, key=lambda s: s[0]):
        origin = at if kind == "socket" else at - [0, 8, 0]
        test = Piece("3024.dat", 4, origin, np.eye(3))
        if inspect(studio.profiles, [*parts, test], dual=True).instructions:
            return {"kind": kind, "xyz": at.round(5).tolist(), "plate_3024_xyz": origin.round(5).tolist()}
    raise ValueError("Expose a 3024-compatible socket at the very bottom or stud at the very top.")


def instantiate(studio, definition, size, color):
    """Only the guest sees executable model code. Never share draft files between invocations."""
    if type(size) is not int or size < 1 or type(color) is not int or color not in studio.lib.colors:
        raise ValueError("Expected a positive integer size and library color.")
    ws = Workspace({
        "refs/recipes.json": json.dumps({"seed": definition["seed"]}),
        "refs/stock.json": studio.ws.read("refs/stock.json"),
    })
    ws.write("kit.py", Path(__file__).with_name("kit.py").read_text())
    ws.write("component.py", definition["spec"]["code"])
    try:
        ws.run(f"from kit import Model\nfrom component import build\nm=Model()\nbuild(m,{size},{color})\nm.save()")
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Builder timed out.") from exc
    model = ws.read("model.mpd")
    parts = expand(sections(model))
    result = inspect(studio.profiles, parts, studio.validate_parts, dual=True)
    if not result.instructions:
        raise ValueError(result.report["error"])
    bounds = boxes(studio.lib, parts)
    low, high = bounds[:, 0].min(axis=0), bounds[:, 1].max(axis=0)
    mount = _mount(studio, parts, low, high)
    return Build(model, result.instructions, parts, dict(
        size=size, color=color, extent=(high - low).round(3).tolist(), mount=mount, **result.report,
    ))


def check_recolor(original, changed, before, after):
    def poses(parts):
        return Counter((p.color, p.name, *p.xyz.round(4), *p.rotation.round(5).flat) for p in parts)

    old, new = poses(original), poses(changed)
    removed, added = old - new, new - old
    if (not removed or any(row[0] != before for row in removed)
            or Counter({(after, *row[1:]): n for row, n in removed.items()}) != added):
        raise ValueError("Change the primary color, preserving geometry and other colors.")


def exercise(studio, definition, verify):
    spec = definition["spec"]
    sizes = (spec["size"], spec["other_size"])
    colors = (spec["color"], spec["other_color"])
    if not all(type(v) is int for v in sizes + colors) or sizes[0] >= sizes[1] or colors[0] == colors[1]:
        raise ValueError("Give a larger second size and a different second color.")
    results = {}
    for size, color in product(sizes, colors):
        try:
            run = instantiate(studio, definition, size, color)
            verify(run.parts, definition["seed"])
            if size != sizes[0]:
                normal = results[sizes[0], color]
                gain = np.subtract(run.measurements["extent"], normal.measurements["extent"])
                if max(gain) < 1 or len(run.parts) == len(normal.parts):
                    raise ValueError("Increasing size must extend the build and change the number of pieces.")
            if color != colors[0]:
                normal = results[size, colors[0]]
                check_recolor(normal.parts, run.parts, colors[0], color)
            results[size, color] = run
        except (KeyError, ValueError) as exc:
            raise ValueError(f"build(m, {size}, {color}): {exc}") from exc
    return list(results.values())
