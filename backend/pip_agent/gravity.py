"""Simulate a published assembly as one rigid body on a level surface."""

import logging
import re
from time import perf_counter
from xml.etree import ElementTree as ET

import numpy as np

WARNING = "0 !BRICKBUILDER TIPPING_RISK"
# Ignore small contact settling and compare the final orientation with the start.
ROTATION_LIMIT = 5.0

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


def check_publication(model, rows, shapes, palette, report):
    """Annotate only the final revision. A physics result never gates delivery."""
    model = re.sub(r"(?m)^0 !BRICKBUILDER TIPPING_RISK[ \t]*\r?\n", "", model)
    risk = any(issue["kind"] == "tipping" for issue in report["warnings"])
    try:
        result = simulate(rigid_model(rows, shapes, palette))
        report["gravity"] = result
        risk = risk or result["rotation_degrees"] >= ROTATION_LIMIT
    except Exception as exc:
        logging.getLogger(__name__).warning("Gravity test unavailable: %s", type(exc).__name__)
        report["gravity"] = {"status": "unavailable"}
    if not risk:
        return model
    report["may_not_freestand"] = True
    # Keep the MPD FILE header first and preserve the model's newline convention.
    first, _, rest = model.partition("\n")
    return first + "\n" + WARNING + ("\r\n" if first.endswith("\r") else "\n") + rest
