"""brickforge: an independent engine that turns a prompt (and optional photos) into a buildable LDraw model.

Geometry comes from the LDraw parts library, connection points from the LDCad shadow library.

Where the engine finds its files is read once, at import, from the environment, so a host application can
place them (``pip_premium_claude_v1.runtime`` does that for the web service) and the sandboxed child that runs
construction scripts sees the same places. Unset, each falls back to the layout of a standalone checkout.
"""
import os

_HERE = os.path.dirname(os.path.abspath(__file__))


def _place(name: str, default: str) -> str:
    return os.environ.get(name) or default


ROOT = _place("BRICKFORGE_ROOT", os.path.dirname(_HERE))            # holds this package and render/
DATA = _place("BRICKFORGE_DATA", os.path.join(ROOT, "data"))
LDRAW_DIR = _place("BRICKFORGE_LDRAW", os.path.join(DATA, "ldraw", "ldraw"))
SHADOW_DIR = _place("BRICKFORGE_SHADOW", os.path.join(DATA, "shadow", "LDCadShadowLibrary-main"))
CACHE_DIR = _place("BRICKFORGE_CACHE", os.path.join(DATA, "cache"))
RUNS_DIR = _place("BRICKFORGE_RUNS", os.path.join(ROOT, "runs"))
PLACES = ("BRICKFORGE_ROOT", "BRICKFORGE_DATA", "BRICKFORGE_LDRAW", "BRICKFORGE_SHADOW", "BRICKFORGE_CACHE",
          "BRICKFORGE_RUNS")

STUD = 20.0   # LDU per stud pitch
PLATE = 8.0   # LDU per plate height
BRICK = 24.0  # LDU per brick height
