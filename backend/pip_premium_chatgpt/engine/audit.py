"""Replay the saved assembly, rather than solving for a potentially different one."""

import csv
import json
import re
from collections import Counter
from itertools import chain
from pathlib import Path

import numpy as np

from .assembly import remap
from .catalog import db
from .instructions import check_steps, instructions, viewer_steps
from .ldraw import load
from .motion import has_closed_lid, open_lid
from .physical import analyze


def replay_files(folder):
    model = folder / "model.ldr"
    parts = load(model)
    saved = json.loads((folder / "assembly.json").read_text())
    moves = remap(saved["units"], {k + 1: k for k in range(len(parts))})
    report, _, order, graph = analyze(parts, replay=moves)
    if not report["exportable"]:
        raise ValueError(f"Assembly replay failed {report['errors'][:3]}")
    expected, groups = instructions(parts, order.operations)
    blocks = model.read_text().split("\n0 STEP\n")
    written = [
        sum(line.startswith("1 ") for line in block.splitlines()) for block in blocks
    ]
    if written != saved["main_steps"] or written != list(map(len, groups)):
        raise ValueError("Incorrect LDraw step boundaries")
    # Older saved guides predate viewer markers. When present they must
    # preserve the replayed approach and the bench assembly boundaries.
    if saved.get("viewer_markers") or any(
        "0 !BRICKBUILDER " in block for block in blocks
    ):
        for block, markers in zip(blocks, viewer_steps(expected), strict=True):
            lines = block.splitlines()
            actual = [line for line in lines if line.startswith("0 !BRICKBUILDER ")]
            if actual != markers or lines.index(markers[-1]) >= next(
                i for i, s in enumerate(lines) if s.startswith("1 ")
            ):
                raise ValueError("Viewer steps differ from assembly replay")
    check_steps(groups, graph)
    return parts, report, graph, expected


def verify(folder, *, checked=None):
    folder = Path(folder)
    parts, report, graph, expected = checked or replay_files(folder)
    with (folder / "placements.csv").open() as stream:
        placements = list(csv.DictReader(stream))
    with (folder / "parts.csv").open() as stream:
        inventory = list(csv.DictReader(stream))
    counts = Counter((p.part, p.color) for p in parts)
    if any(str(c) not in db("available").get(part, {}) for part, c in counts):
        raise ValueError("Inventory outside the Brickwith palette")
    if len(inventory) != len(counts):
        raise ValueError("Inventory length mismatch")
    for row in inventory:
        key = (row["Part"], int(row["LDraw color"]))
        if counts.pop(key, None) != int(row["Qty"]) or row["Example set"] != db(
            "evidence"
        ).get(key[0], {}).get(str(key[1]), ""):
            raise ValueError("Inventory mismatch")
    page = (folder / "instructions.html").read_text()
    data = re.search(r"const data=(.*), packed='", page)
    if not data:
        raise ValueError("Missing guide data")
    guide = json.loads(data[1])
    rows = list(chain.from_iterable(guide["groups"]))
    steps = guide["steps"]
    if steps != json.loads(json.dumps(expected)):
        raise ValueError("Guide differs from the checked insertion sequence")
    stats = json.loads((folder / "validation.json").read_text())
    if not (
        stats["exportable"]
        and stats["assembly"] == report["assembly"]
        and not stats["weak_links"]
        and not stats["assists"]
        and len(steps) == stats["guide_steps"]
        and stats["step_count"] == stats["connected_steps"] == len(guide["groups"])
        and stats["parts"] == len(parts)
    ):
        raise ValueError("Incomplete assembly record")
    axes = [
        "X LDU",
        "Y LDU",
        "Z LDU",
        *[f"R{i}{j}" for i in range(3) for j in range(3)],
    ]
    for i, (p, row, item) in enumerate(zip(parts, placements, rows, strict=True)):
        t = steps[int(row["Guide step"]) - 1]
        if not (
            int(row["Sequence"]) == i + 1
            and p.part == row["Part"] == item[1]
            and p.color == int(row["Color"]) == item[2]
            and row["Location"] == item[5]
            and np.allclose(
                [float(row[k]) for k in axes],
                np.r_[p.xyz, p.matrix.ravel()],
                atol=1e-6,
                rtol=0,
            )
            and np.allclose(item[3], p.xyz, atol=1e-6, rtol=0)
            and np.allclose(item[4], p.matrix.ravel(), atol=1e-7, rtol=0)
            and t["begin"] <= i < t["end"]
            and t["main_step"] == int(row["Step"])
            and t["action"] == row["Action"]
        ):
            raise ValueError(f"Guide and placements diverge at {i + 1}")
    if checked is None and has_closed_lid(parts):
        opened, motion = open_lid(parts, graph)
        other = load(folder / "hood-open.ldr")
        if stats.get("lid_motion") != motion or not all(
            a.part == b.part
            and a.color == b.color
            and np.allclose(a.xyz, b.xyz, atol=1e-6, rtol=0)
            and np.allclose(a.matrix, b.matrix, atol=1e-7, rtol=0)
            for a, b in zip(opened, other, strict=True)
        ):
            raise ValueError("Moving parts differ from the verified hood")
        # The guide uses original drawing IDs, while the LDraw files use
        # assembly order. Each moving piece must have the same raised pose.
        poses = guide.get("lid", {}).get("parts", {})
        if len(poses) != motion["moving_parts"]:
            raise ValueError("Missing or incomplete guide hood")
        for row, closed, raised in zip(rows, parts, opened, strict=True):
            if closed is raised:
                continue
            pose = poses.get(str(row[0]))
            if pose is None or not (
                np.allclose(pose[0], raised.xyz, atol=1e-6, rtol=0)
                and np.allclose(pose[1], raised.matrix.ravel(), atol=1e-7, rtol=0)
            ):
                raise ValueError("Guide hood differs from the verified raised pose")
    return stats
