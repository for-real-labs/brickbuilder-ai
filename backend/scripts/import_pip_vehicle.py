"""Vendor an OMR vehicle for exact-geometry editing. Run with PYTHONPATH=backend."""
import argparse
import re
from pathlib import Path

from fable_agent.examples.importer import REUSABLE

DEST = Path(__file__).resolve().parents[1] / "fable_agent/examples/vehicles"


def import_vehicle(source: Path, set_id: str, dest: Path = DEST):
    if not re.fullmatch(r"[a-z0-9-]{1,30}", set_id):
        raise ValueError("Expected a set ID")
    sections = {}
    for line in source.read_text(encoding="utf-8-sig").splitlines():
        if line.lower().startswith("0 file "):
            name = line[7:].strip()
            sections[name] = []
        elif sections:
            sections[name].append(line)
    if not sections:
        raise ValueError("Expected an MPD with named sections")
    licenses = [line for lines in sections.values() for line in lines if line.startswith("0 !LICENSE")]
    if not licenses or not all(REUSABLE.search(line) for line in licenses):
        raise ValueError("Expected a redistributable OMR file")

    def key(name):
        return re.sub(r"[/\\]+", "/", name.strip().lower())

    # Give embedded geometry a private, portable part ID. Keep its faces, authors and licences.
    embedded = {key(name): f"bbv-{set_id}-{i}.dat" for i, name in enumerate(sections) if name.lower().endswith(".dat")}
    model = []
    (dest / "parts").mkdir(parents=True, exist_ok=True)
    for name, lines in sections.items():
        normalized = []
        for line in lines:
            fields = line.split(maxsplit=14)
            if len(fields) == 15 and fields[0] == "1" and key(fields[14]) in embedded:
                line = " ".join([*fields[:14], embedded[key(fields[14])]])
            normalized.append(line.rstrip())
        if key(name) in embedded:
            (dest / "parts" / embedded[key(name)]).write_text("\n".join(normalized).rstrip() + "\n", encoding="utf-8")
        else:
            model.extend([f"0 FILE {name}", *normalized])
    (dest / f"{set_id}.mpd").write_text("\n".join(model).rstrip() + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("set_id")
    args = parser.parse_args()
    import_vehicle(args.source, args.set_id)
