"""Sample a nested, reproducible subset of the pinned LegoBricks Parquet release."""
import argparse
import io
import json
import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pyarrow.parquet as pq
from PIL import Image

from .imaging import fit_crop

REVISION = "6da13b4388120c17bd0a9358949270e560958296"
PILOT = Path(__file__).with_name("pilot.txt")


def render_ids(part, count):
    indices = list(range(400))
    random.Random(f"photoscan-v1/{part}").shuffle(indices)
    return indices[:count]


def save_render(item):
    path, data = item
    with Image.open(io.BytesIO(data)) as im:
        fitted = fit_crop(im)
    temporary = path.with_suffix(".tmp")
    fitted.save(temporary, format="PNG", compress_level=1)
    temporary.replace(path)


def prepare_shard(shard, output, names, selected, pool):
    parquet = pq.ParquetFile(shard)
    for group in range(parquet.num_row_groups):
        labels = parquet.read_row_group(group, columns=["label"]).column(0).to_pylist()
        if not any(names[str(idx)] in selected for idx in labels):
            continue
        for batch in parquet.iter_batches(row_groups=[group], batch_size=24):
            jobs = []
            for row in batch.to_pylist():
                part = names[str(row["label"])]
                if part not in selected:
                    continue
                index = int(Path(row["image"]["path"]).stem)
                target = output / part / f"{index}.png"
                if index in selected[part] and not target.exists():
                    jobs.append((target, row["image"]["bytes"]))
            list(pool.map(save_render, jobs))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--per-part", type=int, default=100, choices=range(1, 401), metavar="1..400")
    parser.add_argument("--shard", type=Path, help="Process one completed download incrementally")
    args = parser.parse_args()
    metadata = json.loads((args.source / "dataset.json").read_text())
    if metadata["sha"] != REVISION:
        raise ValueError("Unexpected dataset revision")
    names = metadata["cardData"]["dataset_info"]["features"][1]["dtype"]["class_label"]["names"]
    parts = sorted(names.values()) if args.all else PILOT.read_text().split()
    if len(set(parts)) != (1000 if args.all else 100) or set(parts) - set(names.values()):
        raise ValueError("Unexpected catalog")
    selected = {part: set(render_ids(part, args.per_part)) for part in parts}
    for part in parts:
        (args.output / part).mkdir(parents=True, exist_ok=True)
    shards = [args.shard] if args.shard else [
        args.source / Path(x["rfilename"]).name for x in metadata["siblings"]
        if x["rfilename"].endswith(".parquet")]
    with ThreadPoolExecutor(4) as pool:
        for shard in shards:
            prepare_shard(shard, args.output, names, selected, pool)
            print(shard.name, flush=True)
    if not args.shard:
        for part, indices in selected.items():
            if any(not (args.output / part / f"{i}.png").is_file() for i in indices):
                raise ValueError(f"Incomplete render set for {part}")


if __name__ == "__main__":
    main()
