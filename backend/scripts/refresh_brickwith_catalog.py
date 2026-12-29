"""Refresh public storefront data, verifying completeness before atomic replacement.

Run: python backend/scripts/refresh_brickwith_catalog.py
No account, API key, cart, upload or purchase is involved. The storefront's
read endpoints use POST and are undocumented; schema drift fails closed.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.utils.supplier_colors import color_reference
from src.utils.parts_catalog import PartsCatalog, nonnegative_decimal, normalize_part_id

BASE = "https://server.brickwith.com/medusa_api/store_v2/part_main/"
PRODUCT = "https://www.brickwith.com/en/parts/Brick/3001?color_id=010"
PALETTE_HELP = "https://www.brickwith.com/en/about/help/article/how-do-i-reference-your-part-library-in-a-design-application-like-studio"
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "src/data/brickwith_parts.csv"
HEADERS = {"Content-Type": "application/json", "Accept-Language": "en",
           "User-Agent": "BrickBuilderAI-Catalog/1.0 (public parts and prices)"}


class BrickwithStorefront:
    def read(self, url: str, body: dict | None = None) -> str:
        request = Request(url, data=json.dumps(body).encode() if body is not None else None, headers=HEADERS)
        # Bound downloads and retry only transient network failures.
        for attempt in range(3):
            try:
                with urlopen(request, timeout=60) as response:
                    data = response.read(16 * 1024 * 1024 + 1)
                if len(data) > 16 * 1024 * 1024:
                    raise ValueError("Brickwith response exceeds its size limit")
                return data.decode("utf-8")
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)
        raise RuntimeError("Brickwith request failed")

    def query(self, endpoint: str, body: dict) -> dict:
        result = json.loads(self.read(BASE + endpoint, body))
        if result.get("code") != 1:
            raise ValueError("Brickwith rejected a catalog read; review its storefront schema")
        return result

    def products(self) -> list[dict]:
        total = int(self.query("find_list", {"sql_category": "getTotal"})["total"])
        rows = self.query("find_list", {"sql_category": "getList", "pageCurrent": 1,
                                       "pageSize": 10000})["rows"]
        if total <= 0 or len(rows) != total or len({row["spu_code"] for row in rows}) != total:
            raise ValueError("Incomplete Brickwith product list; existing catalog retained")
        details = []
        for start in range(0, len(rows), 50):
            codes = [row["spu_code"] for row in rows[start:start + 50]]
            batch = self.query("find_map_array", {"spu_code_array": codes, "part_sub_len": 1000})["rows"]
            if {row["spu_code"] for row in batch} != set(codes):
                raise ValueError("Incomplete Brickwith product details")
            details.extend(batch)
            print(f"Read {len(details)}/{total} products", flush=True)
            time.sleep(0.2)
        return details

    def colors(self) -> list[dict]:
        # The public product page embeds the same supplier color references
        # used by the storefront. Read JSON data, never execute page scripts.
        html = self.read(PRODUCT)
        for chunk in flight_chunks(html):
            match = re.search(r'"colors":(\[)', chunk)
            if match:
                colors, _ = json.JSONDecoder().raw_decode(chunk[match.start(1):])
                if colors and all("ldraw_color_id" in row for row in colors):
                    return colors
        raise ValueError("Brickwith color references are unavailable")

    def palette_reference(self) -> tuple[dict, set[tuple[str, int]]]:
        html = self.read(PALETTE_HELP)
        urls = set(re.findall(r"https://file\.brickwith\.com/open/brickwith-parts-[0-9]+", html))
        if len(urls) != 1:
            raise ValueError("Brickwith palette download could not be identified")
        url = urls.pop()
        palette = self.read(url)
        pairs = studio_pairs(palette)
        return {"url": url, "sha256": hashlib.sha256(palette.encode()).hexdigest(),
                "placements": len(pairs)}, pairs


def studio_pairs(content: str) -> set[tuple[str, int]]:
    lines = content.splitlines()
    if lines[1:3] != ["13", "-1"] or not lines[3:] or len(lines[3:]) % 3:
        raise ValueError("Incomplete Brickwith Studio palette")
    pairs = set()
    for part, name, color in zip(lines[3::3], lines[4::3], lines[5::3]):
        if not part.startswith("0 ") or not name.startswith("1 ") or not color.startswith("2 "):
            raise ValueError("Invalid Brickwith Studio placement")
        pairs.add((normalize_part_id(part[2:]), int(color[2:])))
    return pairs


# Brickwith's import result identifies these Studio DAT numbers for the same supplier products.
STUDIO_IDS = {"GDS-615": "6141", "GDS-618": "60481"}


# The earlier GDS palette lists 2780 for the short-ridge pin. Brickwith
# splits the notched axle and 3L bar into non-overlapping finish groups.
# The Studio catalog and mapped groups GDS-580 and GDS-884 agree on the molds.
LOCAL_PART_IDS = {
    # Provisional local meshes retain the existing Premium design search IDs.
    "GDS-2153": "design118d0f92ceab",
    "GDS-90160": "design211768561906",
    "GDS-1544": "design37cfe5fe2499",
    "GDS-F0375": "design3cb8babdcc89",
    "GDS-F0089": "design43ff3605d864",
    "GDS-F0392": "design49e3fd488354",
    "GDS-B2207": "design4dfefbf8294d",
    "WCN-SZ563": "design5900d9b72e75",
    "GDS-F0373": "design62f6a71010b1",
    "GDS-2167": "design64853f3538c0",
    "GDS-90502": "design6e9817f6e489",
    "GDS-F0396C": "design7199fc120c13",
    "GDS-1553": "design77433c5c7b74",
    "GDS-2149": "design788e643534d4",
    "GDS-2257": "design8b7ead9c74e9",
    "GDS-B2208": "design8c27ac56bdeb",
    "GDS-F0409": "designc641489bb78a",
    "GDS-2163": "designc894b64d1ea6",
    "GDS-2152": "designca45a87ad8a7",
    "GDS-90468": "designccd9ef5e9bd1",
    "GDS-1543": "designcf9bba95f047",
    "GDS-F0029": "designd8b42f8ac058",
    "GDS-2134": "designe6991600e372",
    "GDS-F0374": "designf234cddf4be4",
    "GDS-F0370": "designf36f4c6f294b",
    "GDS-2058": "designf7f8ab9f1ed4",
    "GDS-889": "2780",
    "GDS-1314": "3829a",
    "GDS-1315": "3828",
    "GDS-90569": "32062",
    "GDS-90571": "87994",
    # Local supplier shapes preserve independent prices for overlapping finishes.
    "GDS-1013": "gds-1013",
    "GDS-1581": "gds-1581",
    "GDS-1589": "gds-1589",
    "GDS-1591": "gds-1591",
    "GDS-2057": "gds-2057",
    "GDS-2079": "gds-2079",
    "GDS-2080": "gds-2080",
    "GDS-2082": "gds-2082",
    "GDS-2095": "gds-2095",
    "GDS-2098": "gds-2098",
    "GDS-21061": "gds-21061",
    "GDS-21062": "gds-21062",
    "GDS-21071": "gds-21071",
    "GDS-21081": "gds-21081",
    "GDS-21082": "gds-21082",
    "GDS-21091": "gds-21091",
    "GDS-21092": "gds-21092",
    "GDS-21101": "gds-21101",
    "GDS-21102": "gds-21102",
    "GDS-21111": "gds-21111",
    "GDS-2121": "gds-2121",
    "GDS-2132": "gds-2132",
    "GDS-2145": "gds-2145",
    "GDS-2159": "gds-2159",
    "GDS-2177": "gds-2177",
    "GDS-2201": "gds-2201",
    "GDS-2231": "gds-2231",
    "GDS-2232": "gds-2232",
    "GDS-2233": "gds-2233",
    "GDS-2236": "gds-2236",
    "GDS-2237": "gds-2237",
    "GDS-2238": "gds-2238",
    "GDS-90029": "gds-90029",
    "GDS-90030": "gds-90030",
    "GDS-90073": "gds-90073",
    "GDS-90100": "gds-90100",
    "GDS-90136": "gds-90136",
    "GDS-90140": "gds-90140",
    "GDS-90145": "gds-90145",
    "GDS-90190": "gds-90190",
    "GDS-90192": "gds-90192",
    "GDS-90193": "gds-90193",
    "GDS-90194": "gds-90194",
    "GDS-90196": "gds-90196",
    "GDS-90198": "gds-90198",
    "GDS-90245": "gds-90245",
    "GDS-90248": "gds-90248",
    "GDS-90254": "gds-90254",
    "GDS-90264": "gds-90264",
    "GDS-90267": "gds-90267",
    "GDS-90292": "gds-90292",
    "GDS-90293": "gds-90293",
    "GDS-90294": "gds-90294",
    "GDS-90295": "gds-90295",
    "GDS-90296": "gds-90296",
    "GDS-90498": "gds-90498",
    "GDS-90508": "gds-90508",
    "GDS-90526": "gds-90526",
    "GDS-90549": "gds-90549",
    "GDS-90561": "gds-90561",
    "GDS-90596": "gds-90596",
    "GDS-F0057": "gds-f0057",
    "GDS-F0092": "gds-f0092",
    "GDS-M1262": "gds-m1262",
    "GDS-M182": "gds-m182",
    "GDS-M235": "gds-m235",
    "GDS-M356": "gds-m356",
    "GDS-M540": "gds-m540",
    "GDS-M541": "gds-m541",
}


def flight_chunks(html: str):
    for raw in re.findall(r"self\.__next_f\.push\((.*?)\)</script>", html):
        value = json.loads(raw)
        if len(value) > 1 and isinstance(value[1], str):
            yield value[1]


def catalog_csv(products: list[dict], colors: list[dict], palette: set[tuple[str, int]]) -> tuple[str, dict]:
    color_map = {row["color_id"]: color_reference(row) for row in colors}
    if len(color_map) != len(colors):
        raise ValueError("Duplicate Brickwith color references")
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["part_id", "color_id", "name", "sku", "unit_price", "weight_kg", "supplier_color_id", "studio_part_id"])
    variants, unmapped = 0, 0
    seen_skus = set()
    for product in sorted(products, key=lambda row: row["spu_code"]):
        metadata = product["metadata"]
        rows = metadata["showVariants"]
        if len(rows) != int(metadata["variantCount"]):
            raise ValueError("Brickwith truncated a product's color variants")
        part_id = normalize_part_id(product["main_ldraw_id"]) if product.get("main_ldraw_id") else LOCAL_PART_IDS.get(product["spu_code"], "")
        for row in sorted(rows, key=lambda row: row["color_id"]):
            sku = row["sku_code"]
            if sku in seen_skus or row["spu_code"] != product["spu_code"]:
                raise ValueError("Duplicate or mismatched Brickwith variant")
            seen_skus.add(sku)
            raw_color = color_map.get(row["color_id"])
            if raw_color is None and part_id:
                raise ValueError("Unknown supplier color; refresh the color reference parser")
            color = int(raw_color) if raw_color and raw_color.isdigit() else ""
            price = nonnegative_decimal(row["price"])
            if price <= 0:
                raise ValueError("Brickwith variant has no purchasable price")
            weight = nonnegative_decimal(row["weight"]) / 1000  # storefront grams -> kg
            variants += 1
            unmapped += not part_id or color == ""
            studio_id = STUDIO_IDS.get(product["spu_code"], part_id)
            if (studio_id, color) not in palette:
                studio_id = ""
            writer.writerow([part_id, color, product["part_name"], sku, str(price), str(weight), row["color_id"], studio_id])
    content = output.getvalue()
    catalog = PartsCatalog.from_csv(content, name="Brickwith")
    return content, {"products": len(products), "variants": variants,
                     "mapped_part_color_pairs": len(catalog.parts),
                     "studio_pairs": len(PartsCatalog.from_csv(content, id_column="studio_part_id").parts),
                     "unmapped_variants": unmapped}


def refresh(output: Path, source: BrickwithStorefront | None = None) -> dict:
    source = source or BrickwithStorefront()
    palette, pairs = source.palette_reference()
    content, counts = catalog_csv(source.products(), source.colors(), pairs)
    metadata = {"supplier": "Brickwith", "currency": "USD", "fetched_at": datetime.now(timezone.utc).isoformat(),
                "list_endpoint": BASE + "find_list", "detail_endpoint": BASE + "find_map_array",
                "color_reference": PRODUCT, "palette": palette, **counts,
                "sha256": hashlib.sha256(content.encode()).hexdigest()}
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".csv.tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(output)
    output.with_suffix(".metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    return metadata


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    print(json.dumps(refresh(parser.parse_args().output), indent=2))
