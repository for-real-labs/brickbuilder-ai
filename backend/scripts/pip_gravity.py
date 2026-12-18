"""Run the five-second Pip gravity check for a local LDraw model.

Run from backend with uv run python -m scripts.pip_gravity model.ldr.
The pieces are rigidly joined and approximated by their body bounds. This cannot
measure connection strength, independent part motion, or working mechanisms.
"""

import argparse
import json
from pathlib import Path

from pip_agent.balance import estimate_balance
from pip_agent.gravity import rigid_model, simulate
from pip_agent.ldraw import LDrawLibrary
from pip_agent.palette import load_palette
from pip_agent.shape import ShapeLibrary
from src.utils.pip_source_model import read_source_build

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
