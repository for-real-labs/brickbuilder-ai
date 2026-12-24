"""Pack licensed OMR sets as placement-only MPDs for the Premium design workspace."""

import json
import re
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from pip_agent.examples.importer import REUSABLE, read_file
from pip_premium.geometry import expand, sections
from pip_premium.references import placement_text


def pack(folder: Path, target: Path, links: Path):
    excluded = {
        s.split("-")[0]
        for s in Path(__file__).with_name("omr-excluded-examples.txt").read_text().splitlines()
    }
    index = {}
    with ZipFile(target, "w") as archive:
        for source in sorted(folder.glob("*.mpd")):
            if source.stem.split("-")[0] in excluded or source.stat().st_size > 3_000_000:
                continue
            raw = source.read_text(encoding="utf-8-sig", errors="replace")
            if any(
                not REUSABLE.search(s)
                for s in re.findall(r"^0 !LICENSE (.*)$", raw, re.MULTILINE | re.IGNORECASE)
            ):
                continue
            text = placement_text(raw)
            model = read_file(text)
            if not model or not all(REUSABLE.search(s.licence) for s in model.sections.values()):
                continue
            root = model.sections[model.first]
            if not root.author or not root.title:
                continue
            try:
                parts = expand(sections(text))
            except (ValueError, KeyError):
                continue
            if any(not p.name.endswith(".dat") for p in parts):
                continue
            key = f"refs/library/{len(index) + 1}.mpd"
            index[key] = {
                "file": source.name,
                "title": f"{source.stem} {root.title}"[:220],
                "sections": {k: s.title[:170] for k, s in model.sections.items() if s.lines},
            }
            archive.writestr(ZipInfo(key), text, ZIP_DEFLATED, compresslevel=9)
        archive.writestr(ZipInfo("omr-links.json"), links.read_bytes(), ZIP_DEFLATED)
        archive.writestr(ZipInfo("index.json"), json.dumps(index), ZIP_DEFLATED)
    print(len(index), "sets", sum(len(x["sections"]) for x in index.values()), "sections")


if __name__ == "__main__":
    pack(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
