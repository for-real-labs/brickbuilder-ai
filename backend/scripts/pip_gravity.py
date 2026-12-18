"""Optional five-second rigid-body tipping experiment for a local LDraw model.

Run from backend with uv run --with mujoco python -m scripts.pip_gravity model.ldr.
The pieces are rigidly joined and approximated by their body bounds. This cannot
measure connection strength, independent part motion, or working mechanisms.
"""

import argparse
import json
from pathlib import Path
from time import perf_counter
from xml.etree import ElementTree as ET

import numpy as np

from pip_agent.balance import estimate_balance
from pip_agent.ldraw import LDrawLibrary
from pip_agent.palette import load_palette
from pip_agent.shape import ShapeLibrary
from src.utils.pip_source_model import read_source_build

METRES_PER_LDU = 0.0004


def _vector(values):
    return " ".join(str(float(v)) for v in values)


def rigid_model(rows, shapes, palette):
    """Put the lowest oriented box on the floor and rotate LDraw Y down to Z up."""
    root = ET.Element("mujoco")
    ET.SubElement(root, "option", timestep="0.002")
    world = ET.SubElement(root, "worldbody")
    ET.SubElement(world, "geom", type="plane", size="1 1 0.05")
    body = ET.SubElement(world, "body", quat="0.70710678 -0.70710678 0 0")
    ET.SubElement(body, "freejoint")
    floor = -np.inf
    for row in rows:
        shape = shapes.get(row.part)
        rotation = np.reshape(row.matrix, (3, 3))
        if not np.allclose(rotation.T @ rotation, np.eye(3), atol=0.002) or np.linalg.det(rotation) < 0:
            raise ValueError("Gravity preview requires rigid, non-mirrored placements.")
        half = (np.asarray(shape.hi) - shape.lo) * (METRES_PER_LDU / 2)
        center = (rotation @ ((np.asarray(shape.lo) + shape.hi) / 2) + row.position) * METRES_PER_LDU
        if min(half) <= 0:
            raise ValueError(f"Missing solid bounds for {row.part}")
        floor = max(floor, center[1] + np.abs(rotation[1]) @ half)
        geom = ET.SubElement(body, "geom", type="box", pos=_vector(center), size=_vector(half),
                             xyaxes=_vector(rotation.T[:2].ravel()))
        mass = palette.weight_kg(row.part, row.color)
        if mass and mass > 0:
            geom.set("mass", str(float(mass)))
        else:
            geom.set("density", "250")  # approximate bulk density of hollow bricks, kg/m³
    if not np.isfinite(floor):
        raise ValueError("Expected a nonempty model")
    body.set("pos", f"0 0 {floor}")
    return ET.tostring(root, encoding="unicode")


def simulate(xml):
    import mujoco

    start = perf_counter()
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    initial = data.qpos[3:7].copy()
    mujoco.mj_step(model, data, nstep=round(5 / model.opt.timestep))
    angle = 2 * np.arccos(np.clip(abs(initial @ data.qpos[3:7]), 0, 1))
    return {"simulated_seconds": round(data.time, 3), "rotation_degrees": round(float(np.degrees(angle)), 2),
            "compile_and_run_ms": round((perf_counter() - start) * 1000, 2)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    args = parser.parse_args()
    rows = read_source_build(args.model.read_text(encoding="utf-8"), 5000).placements
    library = LDrawLibrary()
    shapes, palette = ShapeLibrary(library), load_palette(library)
    balance = estimate_balance(rows, shapes, palette)
    print(json.dumps({"parts": len(rows), "static": balance.to_dict() if balance else None,
                      "rigid_body": simulate(rigid_model(rows, shapes, palette))}, indent=2))


if __name__ == "__main__":
    main()
