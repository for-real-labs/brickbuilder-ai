"""Export published LDraw faces to a fixed Blender scene for a studio photograph."""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from .ldraw import LDrawLibrary, normalize_part_id


def geometry(folder: Path, library: LDrawLibrary) -> dict:
    from src.utils.pip_source_model import flat_view

    meshes, parts, colors = {}, [], {}
    palette = library.colors()
    for line in flat_view((folder / "model.ldr").read_text(encoding="utf-8")).splitlines():
        fields = line.split(maxsplit=14)
        if not fields or fields[0] != "1":
            continue
        part, color = normalize_part_id(fields[14]), int(fields[1], 0)
        if part not in meshes:
            triangles, _ = library.colored_surface(part)
            vertices, indices = np.unique(np.round(triangles.reshape(-1, 3), 4), axis=0, return_inverse=True)
            meshes[part] = (vertices / 20).tolist(), indices.reshape(-1, 3).tolist()
        if color not in colors:
            rgb = palette[color].hex.lstrip("#") if color in palette else f"{color & 0xffffff:06x}"
            colors[color] = [(int(rgb[i:i + 2], 16) / 255) ** 2.2 for i in (0, 2, 4)]
        parts.append([part, color, list(map(float, fields[2:14]))])
    bounds = json.loads((folder / "report.json").read_text(encoding="utf-8"))["bounds"]
    transparent = [c for c in colors if c in palette and palette[c].transparent]
    silver = [c for c in colors if c in palette and "silver" in palette[c].name.casefold()]
    return {"bounds": bounds, "mesh": meshes, "parts": parts, "rgb": colors, "transparent": transparent, "silver": silver}


def studio_preview(folder: Path, *, refined: bool = False) -> Path | None:
    """Leave the checked preview intact if rendering is unavailable."""
    try:
        blender = shutil.which("blender") or "/Applications/Blender.app/Contents/MacOS/Blender"
        with tempfile.TemporaryDirectory(prefix="pip-studio-") as tmp:
            scene = Path(tmp)
            data = geometry(folder, LDrawLibrary())
            if refined:
                data["refined"] = True
            (scene / "geometry.json").write_text(json.dumps(data, allow_nan=False))
            # Blender receives only mesh data and our fixed scene script, never the generated Python.
            subprocess.run([blender, "--background", "--factory-startup", "--disable-autoexec",
                            "--python-exit-code", "1", "--python", str(Path(__file__).with_name("_studio_scene.py")),
                            "--", tmp], cwd=scene, env={"HOME": tmp, "PATH": os.defpath, "LANG": "C.UTF-8"},
                           check=True, timeout=600, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
            png = scene / "Studio.png"
            with Image.open(png) as image:
                image.verify()
            return Path(shutil.copyfile(png, folder / "studio.png"))
    except Exception:
        logging.getLogger(__name__).exception("Studio render failed. Using the verified software preview.")
        return None
