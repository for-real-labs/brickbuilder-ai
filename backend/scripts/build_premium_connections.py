"""Build a shortlist of measured connectors for the packaged reference shelf.

This offline pass stores only lookup keys. At generation time we measure
the actual reference again with the customer's inventory and geometry.
"""

import csv
import hashlib
import json
from functools import cache
from zipfile import ZipFile

from pip_agent.examples.premium_library import ARCHIVE, SetShelf
from pip_premium import generation, refinement, research
from pip_premium.assembly.fit import contacts, key
from pip_premium.assembly.wheels import WheelFits
from pip_premium.candidate.studies import _coupling, _isolated, _mount
from pip_premium.geometry import expand, sections
from pip_premium.tools import Studio


def measure(studio, stock, parts, memo):
    """Check each distinct local pose once. Prefer mountable instances."""
    kinds = {}
    links = contacts(parts, studio.profiles, joint_kinds=kinds)
    found = {}
    for (i, j), fits in kinds.items():
        if not links[i][j] or not fits.intersection(("pin", "axle", "bar-clip", "rim-tyre")):
            continue
        a, b = parts[i], parts[j]
        pose = (a.name, b.name, key(a.rotation.T @ (b.xyz - a.xyz)), key(a.rotation.T @ b.rotation))
        if pose not in memo:
            rows, _ = research._measure(studio, [a, b], {"feature": "", "parts": ""}, stock, indexed=True)
            joint = _coupling(studio, [a, b], rows)
            memo[pose] = bool(_mount(studio, _isolated(joint), 0)) if joint else None
        if memo[pose] is not None:
            for kind in sorted(fits & {"pin", "axle", "bar-clip", "rim-tyre"}):
                label = kind, *sorted((a.name[:-4], b.name[:-4]))
                found[label] = max(found.get(label, 0), int(memo[pose]))
    return found


def entries(studio, stock, shelf, archive):
    cache_by_pose = {}

    @cache
    def hardware(name):
        if name[:-4] not in stock:
            return False
        if name in studio.profiles.wheels.names:
            return True
        return any(p.kind in {"pin", "hole", "bar", "clip"} for p in studio.profiles.get(name).ports)

    for path, record in shelf.paths.items():
        data = sections(archive.read(path).decode())
        for ordinal, section in enumerate(record["sections"]):
            if not ordinal or section not in data:
                continue
            try:
                parts = list(studio.profiles.wheels.resolve(expand(data, section)))
                if not 2 <= len(parts) <= 160 or any(p.name not in studio.lib.titles for p in parts):
                    continue
                candidates = [p for p in parts if hardware(p.name)]
                if len(candidates) < 2:
                    continue
                results = measure(studio, stock, candidates, cache_by_pose)
            except (KeyError, ValueError):
                continue
            for label, mount in sorted(results.items()):
                yield path, ordinal, *label, mount, len(parts)


def main():
    studio = Studio(generation._library(), {}, {}, validate_parts=generation._editable)
    studio.profiles.wheels = WheelFits(studio.lib, gears=True)
    studio.profiles.pair_tests = {}
    studio.dual_resolution = True
    refinement.prepare(studio, {})
    stock = json.loads(studio.ws.read("refs/stock.json"))
    with ZipFile(ARCHIVE) as archive:
        rows = list(entries(studio, stock, SetShelf(None), archive))
    with ARCHIVE.with_name("connections.csv").open("w", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["sha256", hashlib.sha256(ARCHIVE.read_bytes()).hexdigest()])
        writer.writerow(["source", "section", "fit", "a", "b", "mount", "pieces"])
        writer.writerows(rows)
    print(f"Indexed {len(rows)} connection hints.")


if __name__ == "__main__":
    main()
