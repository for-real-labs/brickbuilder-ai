"""Build Pip Premium's set search index from Rebrickable's public CSV exports."""

import argparse
import gzip
import json
import re
from collections import Counter, defaultdict
from math import log1p
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from scripts.import_lego_sets import FILES as INVENTORY_FILES
from scripts.import_lego_sets import SOURCE, build_catalog, download, read_rows

ROOT = Path(__file__).resolve().parents[1]
FILES = (*INVENTORY_FILES, "themes", "colors")
INDEX = ROOT / "pip_premium" / "set_index.json.gz"


def build(files, excluded):
    themes = {row["id"]: row["name"] for row in read_rows(files["themes"])}
    colors = {r["id"]: r["name"] for r in read_rows(files["colors"]) if r["is_trans"].lower() == "false"}
    sets = {}
    for row in read_rows(files["sets"]):
        number = row["set_num"]
        if re.fullmatch(r"[0-9]+-[0-9]+", number) and number.split("-")[0] not in excluded and int(row["num_parts"]) > 0:
            sets[number] = row

    latest = {}
    for row in read_rows(files["inventories"]):
        number = row["set_num"]
        if number in sets:
            latest[number] = max(latest.get(number, (0, "")), (int(row["version"]), row["id"]))
    numbers = {key: number for number, (_, key) in latest.items()}
    parts, palettes = defaultdict(Counter), defaultdict(Counter)
    for row in read_rows(files["inventory_parts"]):
        number = numbers.get(row["inventory_id"])
        if not number or row["is_spare"].lower() != "false":
            continue
        quantity = int(row["quantity"])
        if color := colors.get(row["color_id"]):
            palettes[number][color] += quantity
        # Omit print variants, stickers, and custom decorations from shape recommendations.
        if re.fullmatch(r"[0-9]{3,6}[a-z]?", row["part_num"]):
            parts[number][row["part_num"]] += quantity

    frequency = Counter(part for inventory in parts.values() for part in inventory)
    def weight(part, inventory):
        return log1p(inventory[part]) * log1p(len(parts) / frequency[part])

    rows = []
    for number, inventory in sorted(parts.items()):
        row = sets[number]
        # Repeated distinctive shapes are more informative than generic plates and one-off accessories.
        sample = sorted(inventory, key=lambda p: (-weight(p, inventory), p))[:18]
        photo = re.fullmatch(rf"https://cdn\.rebrickable\.com/media/sets/{number}/([0-9]+)\.jpg", row["img_url"])
        rows.append({
            "number": number, "name": row["name"], "theme": themes[row["theme_id"]],
            "year": int(row["year"]), "pieces": int(row["num_parts"]),
            "photo": photo[1] if photo else None, "palette": dict(palettes[number].most_common(6)),
            "parts": {p: inventory[p] for p in sample},
        })
    return {"source": SOURCE, "sets": rows}


def write_parts(files, numbers, destination):
    """Keep the large inventories independently readable without inflating the search index."""
    colors = {row["id"]: row["name"] for row in read_rows(files["colors"])}
    with ZipFile(destination, "w") as archive:
        def write(key, data):
            # ZipInfo's fixed timestamp makes a refresh with identical inputs reproducible.
            archive.writestr(ZipInfo(key + ".json"), json.dumps(data, separators=(",", ":")), ZIP_DEFLATED)

        write("colors", colors)
        count = 0
        for row in build_catalog(files, imported_at=""):
            if row["set_num"] in numbers:
                write(row["set_num"], row["inventory"])
                count += 1
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path, help="Use a fresh directory to refresh the downloads")
    parser.add_argument("--output", type=Path, default=INDEX)
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    files = {name: download(name, args.cache) for name in FILES}
    exclusions = Path(__file__).with_name("omr-excluded-examples.txt").read_text().splitlines()
    data = build(files, {line.split("-")[0] for line in exclusions if line})
    args.output.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))
    print(f"Indexed {len(data['sets'])} sets in {args.output}")
    path = args.output.with_name("set_parts.zip")
    count = write_parts(files, {r["number"] for r in data["sets"]}, path)
    print(f"Stored {count} expanded inventories in {path}")


if __name__ == "__main__":
    main()
