"""Portable IDs for the licensed part definitions shipped with full vehicle examples."""
import re
from pathlib import Path

PARTS = Path(__file__).parent / "vehicles" / "parts"
EMBEDDED = re.compile(r"bbv-[a-z0-9-]{1,70}\.dat")


def definition(name: str) -> Path | None:
    if EMBEDDED.fullmatch(name):
        path = PARTS / name
        if path.is_file():
            return path
    return None


def pack_vehicle_parts(flat: str) -> str:
    """Make a flat Pip export portable by including just its referenced custom definitions."""
    if "bbv-" not in flat or flat.startswith("0 FILE "):
        return flat
    blocks = {}
    def include(text):
        for line in text.splitlines():
            fields = line.split(maxsplit=14)
            if len(fields) != 15 or fields[0] != "1":
                continue
            name = fields[-1]
            if name not in blocks and (path := definition(name)):
                blocks[name] = path.read_text(encoding="utf-8")
                include(blocks[name])
    include(flat)
    return ("0 FILE model.ldr\n" + flat.rstrip() + "\n" +
            "".join(f"0 FILE {name}\n{body}" for name, body in blocks.items())) if blocks else flat
