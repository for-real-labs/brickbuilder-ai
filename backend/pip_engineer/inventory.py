"""Import a parts list without any assembly, coordinates, text prompts or URLs."""

import csv
import io
import re
from collections import Counter, defaultdict
from pathlib import Path


def parse(text):
    if len(text) > 65536:
        raise ValueError("Parts list exceeds 64 KiB.")
    stock = Counter()
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    try:
        if next(reader, None) != ["part", "color", "quantity"]:
            raise ValueError("Expected the CSV header part,color,quantity.")
        for row in reader:
            if (
                len(row) != 3
                or not re.fullmatch(r"[0-9]{1,8}[a-z0-9]{0,10}", row[0])
                or any(not re.fullmatch(r"[0-9]{1,5}", v) for v in row[1:])
                or not int(row[2])
            ):
                raise ValueError(
                    f"Invalid part, LDraw color or quantity on row {reader.line_num}."
                )
            stock[row[0], int(row[1])] += int(row[2])
    except csv.Error as e:
        raise ValueError("Invalid parts CSV.") from e
    if not stock or len(stock) > 500 or sum(stock.values()) > 30000:
        raise ValueError(
            "Use 1 to 500 part and color combinations and at most 30,000 pieces."
        )
    return stock


def read(path: Path):
    if path.stat().st_size > 65536:
        raise ValueError("Parts list exceeds 64 KiB.")
    return parse(path.read_text(encoding="utf-8-sig"))


def describe(stock):
    from pip_premium_chatgpt.engine.paths import LIB

    if not stock:
        return ""
    groups = defaultdict(list)
    for (pid, color), n in stock.items():
        groups[pid].append(f"{color}x{n}")
    rows = [
        (
            f"Supplied parts list ({sum(stock.values())} pieces). ONLY these LDraw IDs are legal, including hidden supports and repairs. "
            "Each row lists part ID, color x quantity and catalog name. Colors and quantities are flexible. "
            "Use the photo for shape, pose, location, palette, scale and connections. Select all parts from this list. "
            "Infer hidden structure independently. Favor the distinctive molds and repeated shapes."
        )
    ]
    for pid, colors in groups.items():
        path = LIB / "parts" / (pid + ".dat")
        title = "unavailable"
        if path.is_file():
            with path.open(errors="replace") as stream:
                title = stream.readline()[2:].strip()[:90]
        rows.append(f"{pid} {','.join(colors)} {title}")
    return "\n" + "\n".join(rows) + "\n"


def usage(stock, placed):
    used = Counter((p.part, p.color) for p in placed)

    def rows(counts):
        return [[pid, color, n] for (pid, color), n in sorted(counts.items())]

    return {
        "available": sum(stock.values()),
        "listed_ids": len({pid for pid, _ in stock}),
        "used_ids": len({pid for pid, _ in used}),
        "unlisted_ids": sorted({pid for pid, _ in used} - {pid for pid, _ in stock}),
        "placed": sum(used.values()),
        "matched": sum((used & stock).values()),
        "unused": rows(stock - used),
        "extra": rows(used - stock),
    }


def allowed_brief(brief, stock):
    if not stock:
        return brief
    ids = {p for p, _ in stock}
    return re.sub(
        r"#[0-9][a-z0-9]*\b", lambda m: m[0] if m[0][1:] in ids else "(unlisted)", brief
    )


def check(allowed, parts):
    if allowed:
        return Counter(p.part for p in parts if p.part not in allowed)
    return Counter()
