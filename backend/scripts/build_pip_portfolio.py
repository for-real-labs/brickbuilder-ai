"""Write measured examples for the reviewed Premium portfolio."""

import json
import re
from collections import Counter
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np

from pip_premium_chatgpt.engine import ldraw, render
from pip_premium_chatgpt.engine.catalog import db
from pip_premium_chatgpt.engine.parts import APPROVED
from pip_premium_chatgpt.engine.paths import REF


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def inventory(parts):
    return dict(Counter(p.part for p in parts).most_common())


def excerpt(parts):
    # A dispersed sample of a large assembly often contains no connection at
    # all. Prefer the neighborhood of a distinctive part, keeping original IDs.
    geometry = parts
    sizes = np.ptp(ldraw.bounds(geometry), axis=0)
    center = ldraw.bounds(geometry).sum(axis=0) * 0.5
    ranks = sorted(
        range(len(parts)),
        key=lambda i: (
            parts[i].part not in APPROVED,
            parts[i].part
            in {"3001", "3002", "3003", "3004", "3005", "3020", "3021", "3022", "3023b", "3024"},
            np.linalg.norm(parts[i].xyz - center),
        ),
    )
    pivot = parts[ranks[0]].xyz
    order = sorted(range(len(parts)), key=lambda i: np.linalg.norm(parts[i].xyz - pivot))[:14]
    sites = []
    for i in order:
        p = geometry[i]
        studs = ldraw.geometry(p.part).studs
        for stud in studs[:2]:
            xyz = p.xyz + p.matrix @ stud[:3]
            sites.append([i, *np.round(np.r_[xyz, p.matrix @ stud[3:]], 3).tolist()])
        if len(sites) >= 6:
            break
    return {
        "dimensions_ldu": np.round(sizes, 2).tolist(),
        "placements": [p.line() for p in parts],
        "sample": sorted(order),
        "studs_index_xyz_normal": sites[:6],
    }, geometry


class Book:
    """Self-contained reference bundle with stable entries and no user file paths."""

    def __init__(self, name):
        self.name = name
        self.records = {}
        self.files = {}

    def add(
        self,
        key,
        kind,
        domains,
        feature,
        shape,
        how,
        benefit,
        *,
        source,
        parts=(),
        author="BrickBuilder",
        license="MIT",
        **attributes,
    ):
        if key in self.records or slug(key) != key:
            raise ValueError(f"Duplicate or invalid study {key}")
        row = dict(
            id=key,
            kind=kind,
            domains=domains.split(),
            feature=feature,
            shape=shape,
            how=how,
            benefit=benefit,
            source=source,
            author=author,
            license=license,
            **attributes,
        )
        stock = db("available")
        visual = row.get("visual_only")
        stocked = [p for p in parts if str(p.color) in stock.get(p.part, {})]
        if not visual and len(stocked) != len(parts):
            raise ValueError(f"Unstocked part or finish in {key}")
        if set(row.get("parts_list", [])) - stock.keys():
            raise ValueError(f"Unknown part in {key}")
        if parts:
            picture = render.render(parts, "angle", 360 if kind == "model" else 256, threads=1)
            buffer = BytesIO()
            picture.save(buffer, "WEBP", quality=84)
            self.files[key + ".webp"] = buffer.getvalue()
            if visual:
                # Only images and stocked search IDs reach the designer. The LDR stays separate.
                row.update(parts=list(inventory(stocked)), source_count=len(parts))
                self.records[key] = row
                return
            info, _ = excerpt(parts)
            self.files[key + ".json"] = json.dumps(info, separators=(",", ":")).encode()
            row.update(
                count=len(parts),
                parts=list(inventory(parts)),
                dimensions_ldu=info["dimensions_ldu"],
            )
        self.records[key] = row

    def save(self, directory=None):
        path = (directory or REF / "portfolio") / f"{self.name}.zip"
        path.parent.mkdir(exist_ok=True)
        self.files["index.json"] = json.dumps(self.records, ensure_ascii=False).encode()
        with ZipFile(path.with_suffix(".tmp"), "w") as archive:
            for name, data in sorted(self.files.items()):
                archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
        path.with_suffix(".tmp").replace(path)
        print(self.name, Counter(r["kind"] for r in self.records.values()), path.stat().st_size)
