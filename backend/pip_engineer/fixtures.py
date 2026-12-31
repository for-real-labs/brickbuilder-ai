"""Test how an offset stud bank can sit on a standard support before designing."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from pip_premium_chatgpt.engine.ldraw import geometry

from .footprint import grid
from .frames import frame

# Width along X, depth along Z at yaw zero. Brick first, then plate.
SUPPORTS = {
    (1, 1): ("3005", "3024"),
    (2, 1): ("3004", "3023"),
    (3, 1): ("3622", "3623"),
    (4, 1): ("3010", "3710"),
    (6, 1): ("3009", "3666"),
    (2, 2): ("3003", "3022"),
    (3, 2): ("3002", "3021"),
    (4, 2): ("3001", "3020"),
    (6, 2): ("2456", "3795"),
}


def probes(pid, yaw):
    mesh = geometry(pid)
    bank = grid(mesh)
    if not bank:
        return
    rot = np.array(frame(yaw=yaw)[1])
    extent = abs(rot) @ (mesh.high - mesh.low)
    w, d = np.rint(extent[[0, 2]] / 20).astype(int)
    if w * d > 160 or w * d <= bank[0] * bank[1] or extent[1] < 20:
        return
    studs = mesh.studs
    top = studs[(studs[:, 4] < -0.999) & (abs(studs[:, 1] - mesh.low[1]) < 4.1)]
    center = rot @ (top[:, :3].mean(axis=0) - (mesh.high + mesh.low) / 2)
    cx, cz = (w - 1) / 2, (d - 1) / 2
    x, z = cx + center[0] / 20, cz + center[2] / 20
    cols, rows = bank if yaw == 0 else bank[::-1]
    aligned = cols >= rows
    for support in SUPPORTS.get((max(cols, rows), min(cols, rows)), ()):
        yield (
            f"sheet([(x,z) for x in range({w}) for z in range({d})],272,0,layers=2)\n"
            f"put('{support}',321,{x:g},2,{z:g},{0 if aligned else 90})\n"
            f"put('{pid}',321,{cx:g},2,{cz:g},{yaw})\n"
        )


def mounting_notes(matches, workshop):
    """Show only tested assemblies with a direct shell-to-support connection."""
    notes = {}
    with TemporaryDirectory(prefix="pip-fit-") as temp:
        for pid, description in list(matches.items())[:3]:
            yaw = 90 if "at yaw 90 " in description else 0
            for n, code in enumerate(probes(pid, yaw)):
                folder = Path(temp) / f"{pid}-{n}"
                review = workshop.review(code, folder)
                if not review.guide or (folder / "seated.py").exists():
                    continue
                pairs = json.loads((folder / "parts.json").read_text())["joints"]
                if [review.count - 2, review.count - 1] not in pairs:
                    continue
                notes[pid] = code
                break
    return notes


def describe(notes):
    if not notes:
        return ""
    return (
        "\nWorkshop-tested mounts for matching photo features. Use these if the visible contour agrees. "
        "The sheet is a test surface. You may reuse an existing sheet. Translate all coordinates "
        "together and pass the same f= frame to each call. The support fits INSIDE the cover, "
        "so keep both bottom heights equal. Colors are illustrative.\n"
        + "\n".join(notes.values())
    )
