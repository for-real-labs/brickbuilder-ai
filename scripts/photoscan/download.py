"""Fetch pinned weights, run an MPS training step, then download LegoBricks shards."""
import argparse
import json
import shutil
from pathlib import Path

import requests
from huggingface_hub import snapshot_download

from .prepare import REVISION
from .smoke import run

BACKBONE_REVISION = "ed25f3a31f01632728cabb09d1542f84ab7b0056"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    backbone = args.root / "dinov2-small"
    snapshot_download("facebook/dinov2-small", revision=BACKBONE_REVISION,
                      allow_patterns=["config.json", "preprocessor_config.json", "model.safetensors"],
                      local_dir=backbone)
    run(backbone, 8)
    source = args.root / "parquet"
    source.mkdir(exist_ok=True)
    resp = requests.get(f"https://huggingface.co/api/datasets/pvrancx/legobricks/revision/{REVISION}", timeout=30)
    resp.raise_for_status()
    metadata = resp.json()
    if metadata["sha"] != REVISION:
        raise ValueError("Unexpected dataset revision")
    (source / "dataset.json").write_text(json.dumps(metadata))
    if not list(source.glob("*.parquet")) and shutil.disk_usage(source).free < 35 * 10**9:
        raise RuntimeError("Budget at least 35 GB free for the full download and training artifacts")
    # Store directly at the layout read by prepare.py, without a second Arrow copy.
    for entry in metadata["siblings"]:
        name = entry["rfilename"]
        if not name.endswith(".parquet"):
            continue
        path = source / Path(name).name
        if path.exists():
            continue
        url = f"https://huggingface.co/datasets/pvrancx/legobricks/resolve/{REVISION}/{name}"
        with requests.get(url, timeout=(15, 120), stream=True) as response:
            response.raise_for_status()
            temp = path.with_suffix(".tmp")
            with temp.open("wb") as f:
                for block in response.iter_content(2**20):
                    f.write(block)
            temp.replace(path)
        print(path.name, flush=True)


if __name__ == "__main__":
    main()
